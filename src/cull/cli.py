"""`cull PATH` — analyze a folder of photos and write reports + XMP sidecars."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from cull.config import XmpStyle, load_config
from cull.exif import ExifToolMissing, read_exif
from cull.faces import LANDMARKER_FILE, YUNET_FILE, FaceDetector
from cull.models import Label, PhotoResult
from cull.pipeline import discover, run
from cull.report import summary, write_csv, write_json
from cull.xmp import WriteStatus, render_xmp, sidecar_path, write_xmp

DEFAULT_MODELS = Path("models")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cull", description=__doc__)
    p.add_argument("path", type=Path, help="folder with ARW/JPG files (never modified)")
    p.add_argument("--out", type=Path, help="output folder (default: <path>-cull next to it)")
    p.add_argument("--config", type=Path, help="TOML config (see config.example.toml)")
    p.add_argument(
        "--models",
        type=Path,
        default=DEFAULT_MODELS,
        help="folder with the face models (make models)",
    )
    p.add_argument(
        "--sidecars",
        action="store_true",
        help="write .xmp next to the photos for Lightroom (existing .xmp are never overwritten)",
    )
    p.add_argument("--no-faces", action="store_true", help="skip face / closed-eye detection")
    return p


def _write_sidecars(
    results: list[PhotoResult], root: Path, out: Path | None, styles: dict[Label, XmpStyle]
) -> Counter[WriteStatus]:
    statuses: Counter[WriteStatus] = Counter()
    for r in results:
        if r.error is not None:
            continue
        content = render_xmp(styles[r.decision.label], r.decision)
        # Inside our own output folder every file is ours, so re-runs refresh it.
        # Next to the photos (out is None) an existing .xmp is never touched (ADR 0001).
        target = sidecar_path(r.path, root, out)
        statuses[write_xmp(target, content, overwrite=out is not None)] += 1
    return statuses


def _progress(done: int, total: int) -> None:
    end = "\n" if done == total else ""
    print(f"\ranalyzed {done}/{total}", end=end, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    root: Path = args.path.resolve()
    if not root.is_dir():
        print(f"error: not a folder: {root}", file=sys.stderr)
        return 2
    out: Path = (args.out or root.parent / f"{root.name}-cull").resolve()
    cfg = load_config(args.config)

    if not args.no_faces:
        missing = [n for n in (YUNET_FILE, LANDMARKER_FILE) if not (args.models / n).exists()]
        if missing:
            print(f"error: missing {', '.join(missing)} in {args.models}; run: make models",
                  file=sys.stderr)  # fmt: skip
            return 2

    # Fail before a long analysis, not after it.
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"error: cannot create output folder {out}: {e}", file=sys.stderr)
        return 2

    files = discover(root, exclude=out)
    try:
        exif = read_exif(files)
    except ExifToolMissing as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    detector_ctx = nullcontext(None) if args.no_faces else FaceDetector(args.models)
    with detector_ctx as detector:
        results = run(root, files, exif, cfg, detector, progress=_progress)

    write_json(results, out / "report.json")
    write_csv(results, out / "report.csv")
    statuses = _write_sidecars(results, root, None if args.sidecars else out, cfg.xmp)

    counts = summary(results)
    print(
        f"keep {counts['keep']} · maybe {counts['maybe']} · reject {counts['reject']} · "
        f"xmp written {statuses[WriteStatus.WRITTEN]}, "
        f"skipped {statuses[WriteStatus.SKIPPED_EXISTS]}"
    )
    print(f"report: {out / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
