"""Compare vision models on a local folder: `make vision-trial PHOTOS=... MODELS="a b"`.

Writes one HTML page into out/ (gitignored) with the photos embedded. Photos are only read, and
the models pass the same local-only guard as in production (cull.vision).
"""

from __future__ import annotations

import argparse
import base64
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from typing import Protocol

from cull.exif import read_exif
from cull.pipeline import discover
from cull.preview import load_preview
from cull.storage import render_jpeg
from cull.vision import Description, VisionBadAnswer, VisionClient, VisionUnavailable
from cull.worker.vision import MODEL_EDGE

LIMIT = 12
THUMB = 420


class Describer(Protocol):
    def describe(self, jpeg: bytes) -> Description: ...


@dataclass(frozen=True)
class Answer:
    description: Description | None
    error: str | None
    seconds: float


@dataclass
class Row:
    path: Path
    thumb: bytes | None
    answers: dict[str, Answer] = field(default_factory=dict)


def pick(files: list[Path], limit: int) -> list[Path]:
    """Up to `limit` files spread evenly, so one burst does not fill the trial."""
    if len(files) <= limit:
        return list(files)
    return [files[round(i * (len(files) - 1) / (limit - 1))] for i in range(limit)]


def run_trial(files: list[Path], models: dict[str, Describer]) -> list[Row]:
    exif = read_exif(files) if files else {}
    rows: list[Row] = []
    inputs: list[bytes | str] = []  # the JPEG, or why there is none
    for path in files:
        info = exif.get(path)
        try:
            img = load_preview(path, info.orientation if info else 1)
        except Exception as e:
            rows.append(Row(path, None))
            inputs.append(str(e) or type(e).__name__)
            continue
        rows.append(Row(path, render_jpeg(img, THUMB)))
        inputs.append(render_jpeg(img, MODEL_EDGE))
    # Model by model: switching for every photo would reload gigabytes each time.
    for name, model in models.items():
        for n, (row, jpeg) in enumerate(zip(rows, inputs, strict=True), start=1):
            print(f"{name}: {n}/{len(rows)}", file=sys.stderr)
            if isinstance(jpeg, str):
                row.answers[name] = Answer(None, jpeg, 0.0)
                continue
            started = time.perf_counter()
            try:
                result, error = model.describe(jpeg), None
            except (VisionUnavailable, VisionBadAnswer) as e:
                result, error = None, str(e)
            row.answers[name] = Answer(result, error, time.perf_counter() - started)
    return rows


def _cell(a: Answer) -> str:
    if a.description is None:
        return f'<td class="error">{escape(a.error or "")}</td>'
    d = a.description
    car = " ".join(x for x in (d.make, d.model) if x) or (
        "nie wiem" if d.confidence == "low" else "brak auta"
    )
    confidence = f" ({d.confidence})" if d.make else ""
    return (
        f"<td><b>{escape(car)}</b>{confidence}<p>{escape(d.caption)}</p>"
        f"<small>{a.seconds:.1f} s</small></td>"
    )


def to_html(rows: list[Row], models: list[str]) -> str:
    head = "".join(f"<th>{escape(m)}</th>" for m in models)
    body = []
    for row in rows:
        image = (
            f'<img src="data:image/jpeg;base64,{base64.b64encode(row.thumb).decode()}" alt="">'
            if row.thumb
            else ""
        )
        cells = "".join(_cell(row.answers[m]) for m in models)
        body.append(f"<tr><td>{image}<br><small>{escape(row.path.name)}</small></td>{cells}</tr>")
    return f"""<!doctype html>
<html lang="pl"><meta charset="utf-8"><title>cull: porównanie modeli</title>
<style>
body {{ font: 15px/1.5 system-ui; margin: 24px; background: #1e1e1e; color: #e6e6e6 }}
table {{ border-collapse: collapse; width: 100% }}
td, th {{ border: 1px solid #444; padding: 12px; vertical-align: top; text-align: left }}
img {{ width: 300px }} small {{ color: #a0a0a0 }} .error {{ color: #ff8a7a }}
</style>
<h1>Porównanie modeli na tych samych zdjęciach</h1>
<table><tr><th>Zdjęcie</th>{head}</tr>{"".join(body)}</table></html>
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m cull.vision_trial")
    p.add_argument("--photos", type=Path, required=True)
    p.add_argument("--models", nargs="+", required=True)
    p.add_argument("--limit", type=int, default=LIMIT)
    p.add_argument("--url", default="http://127.0.0.1:11434")
    args = p.parse_args(argv)
    if not args.photos.is_dir():
        print(f"error: not a folder: {args.photos}", file=sys.stderr)
        return 2
    clients = {m: VisionClient(args.url, m) for m in args.models}
    for name, client in clients.items():
        try:
            client.check()
        except VisionUnavailable as e:
            print(f"error: {name}: {e}", file=sys.stderr)
            return 2
    files = pick(discover(args.photos, exclude=None), min(max(args.limit, 2), LIMIT))
    if not files:
        print(f"error: no photos in {args.photos}", file=sys.stderr)
        return 2
    rows = run_trial(files, dict(clients))
    out = Path("out") / f"vision-trial-{date.today():%Y-%m-%d}.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(to_html(rows, list(clients)), encoding="utf-8")
    for name in clients:
        ok = [r.answers[name] for r in rows if r.answers[name].description]
        mean = sum(a.seconds for a in ok) / len(ok) if ok else 0.0
        print(f"{name}: {len(ok)}/{len(rows)} described, {mean:.1f} s per photo")
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
