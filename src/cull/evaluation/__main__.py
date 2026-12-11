"""Evaluation CLI.

python -m cull.evaluation db         reviewed folders in Postgres (`make eval`, local only)
python -m cull.evaluation synthetic  generated set with known answers (CI regression gate)
python -m cull.evaluation demo-set   write the demo photos (with EXIF times) for the k3s demo
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from cull.config import Config
from cull.db import make_sessionmaker
from cull.evaluation.report import Pair, evaluate, to_markdown
from cull.evaluation.source import reviewed_pairs
from cull.evaluation.synthetic import check_gate, write_demo_set, write_synthetic_set
from cull.faces import FaceDetector
from cull.pipeline import run
from cull.settings import load_settings


def _db() -> int:
    sessions = make_sessionmaker(load_settings(os.environ).database_url)
    with sessions() as s:
        pairs, errors, folders = reviewed_pairs(s)
    print(to_markdown(evaluate(pairs, errors, folders), "cull evaluation — reviewed folders"))
    return 0


def _baseline(path: Path) -> float | None:
    try:
        value = json.loads(path.read_text())["agreement"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"error: cannot read baseline {path}: {e!r}", file=sys.stderr)
        return None
    if not isinstance(value, int | float) or not 0 <= value <= 1:
        print(f"error: baseline agreement must be a number in 0..1, got {value!r}", file=sys.stderr)
        return None
    return float(value)


def _synthetic(models: Path, no_faces: bool, baseline_path: Path, summary: Path | None) -> int:
    baseline = _baseline(baseline_path)
    if baseline is None:
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        files, exif, expected = write_synthetic_set(root)
        detector_ctx = nullcontext(None) if no_faces else FaceDetector(models)
        with detector_ctx as detector:
            results = run(root, files, exif, Config(), detector)
    pairs = [
        Pair(r.path.name, r.decision.label, expected[r.path], r.decision.reasons) for r in results
    ]
    report = evaluate(pairs, errors=sum(r.error is not None for r in results), folders=1)
    markdown = to_markdown(report, "cull evaluation — synthetic set")
    print(markdown)
    if summary is not None:
        with summary.open("a", encoding="utf-8") as f:
            f.write(markdown + "\n")
    failures = check_gate(report, baseline)
    for msg in failures:
        print(f"gate: {msg}", file=sys.stderr)
    return 1 if failures else 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m cull.evaluation")
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("db", help="report on reviewed folders (exported from the UI)")
    syn = sub.add_parser("synthetic", help="regression gate on generated images")
    syn.add_argument("--models", type=Path, default=Path("models"))
    syn.add_argument("--no-faces", action="store_true", help="skip face detection")
    syn.add_argument("--baseline", type=Path, required=True, help='JSON {"agreement": 0..1}')
    syn.add_argument("--summary", type=Path, help="append the Markdown report to this file")
    demo = sub.add_parser("demo-set", help="write demo photos into OUT/Demo")
    demo.add_argument("--out", type=Path, required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.mode == "db":
        return _db()
    if args.mode == "demo-set":
        files = write_demo_set(args.out)
        print(f"{len(files)} demo photos in {args.out / 'Demo'}")
        return 0
    return _synthetic(args.models, args.no_faces, args.baseline, args.summary)


if __name__ == "__main__":
    raise SystemExit(main())
