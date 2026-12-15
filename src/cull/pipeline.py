"""Compose preview -> metrics -> series -> decision for a folder of photos."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from cull.config import Config
from cull.decide import decide
from cull.exif import ExifInfo
from cull.faces import Face, FaceDetector
from cull.models import Decision, Label, Metrics, PhotoResult
from cull.preview import JPG_EXT, RAW_EXT, load_preview
from cull.quality import exposure, normalize, sharpness
from cull.series import Shot, best, group, phash

MIN_ROI = 16  # px; smaller faces are too tiny to judge sharpness on, use the tile grid instead


# macOS packages look like folders but belong to an app (the Photos library holds thousands of
# its own JPEG derivatives); Lightroom's preview caches likewise.
PACKAGE_SUFFIXES = (".photoslibrary", ".photolibrary", ".lrdata", ".lrlibrary", ".app", ".bundle")


def skipped_folder(name: str) -> bool:
    """Hidden folders and app packages are never walked, listed or analysed."""
    return name.startswith(".") or name.lower().endswith(PACKAGE_SUFFIXES)


def discover(root: Path, exclude: Path | None) -> list[Path]:
    """All supported photos under root (case-insensitive), skipping hidden files, packages and
    `exclude`. Symlinked folders are not followed."""
    exts = RAW_EXT | JPG_EXT
    excluded = exclude.resolve() if exclude else None
    found = []
    for folder, dirs, files in os.walk(root):
        here = Path(folder)
        dirs[:] = [
            d for d in dirs
            if not skipped_folder(d) and not (excluded and (here / d).resolve() == excluded)
        ]  # fmt: skip
        found += [
            here / f for f in files if not f.startswith(".") and Path(f).suffix.lower() in exts
        ]
    # RAW+JPG pairs: the RAW is the photo, the JPG is a duplicate of the same frame.
    raw_stems = {p.with_suffix("") for p in found if p.suffix.lower() in RAW_EXT}
    return sorted(
        p for p in found if p.suffix.lower() in RAW_EXT or p.with_suffix("") not in raw_stems
    )


def count_photos(root: Path, limit: int, deadline: float | None = None) -> tuple[int, bool]:
    """How many photos `discover` would find, looking at no more than `limit` files.

    For the folder list: a folder of code with 180k files must not hold it up. Returns
    (count, complete); an incomplete count is a lower bound. Hidden folders are never entered.
    `deadline` (time.monotonic) also stops it: a listing must stay quick.
    """
    exts = RAW_EXT | JPG_EXT
    seen = count = 0
    for _folder, dirs, files in os.walk(root):
        if deadline is not None and time.monotonic() > deadline:
            return count, False
        dirs[:] = sorted(d for d in dirs if not skipped_folder(d))
        names = [f for f in files if not f.startswith(".")]
        seen += len(names)
        photos = [Path(f) for f in names if Path(f).suffix.lower() in exts]
        raw_stems = {p.stem for p in photos if p.suffix.lower() in RAW_EXT}
        count += sum(1 for p in photos if p.suffix.lower() in RAW_EXT or p.stem not in raw_stems)
        if seen > limit:
            return count, False
    return count, True


def _face_roi(faces: list[Face], scale: float) -> tuple[int, int, int, int] | None:
    if not faces:
        return None
    x, y, w, h = max((f.bbox for f in faces), key=lambda b: b[2] * b[3])
    roi = (round(x * scale), round(y * scale), round(w * scale), round(h * scale))
    return roi if roi[2] >= MIN_ROI and roi[3] >= MIN_ROI else None


def analyze(img: np.ndarray, cfg: Config, detector: FaceDetector | None) -> tuple[Metrics, str]:
    gray = normalize(img)
    scale = gray.shape[1] / img.shape[1]
    faces = detector.detect(img) if detector else []
    highlights, shadows = exposure(gray)
    roi = _face_roi(faces, scale)
    metrics = Metrics(
        sharpness=sharpness(gray),
        highlights=highlights,
        shadows=shadows,
        faces=len(faces),
        eyes_closed=sum(f.closed(cfg.thresholds.blink_closed) for f in faces),
        face_sharpness=sharpness(gray, roi) if roi is not None else None,
    )
    return metrics, phash(img)


def run(
    root: Path,
    files: list[Path],
    exif: dict[Path, ExifInfo],
    cfg: Config,
    detector: FaceDetector | None,
    progress: Callable[[int, int], None] | None = None,
) -> list[PhotoResult]:
    results: dict[Path, PhotoResult] = {}
    for done, path in enumerate(files, start=1):
        info = exif.get(path, ExifInfo(None, 1))
        try:
            metrics, hash_ = analyze(load_preview(path, info.orientation), cfg, detector)
        except Exception as e:  # one bad file must not stop the run
            reason = f"error: {e}"
            results[path] = PhotoResult(
                path, info.captured_at, None, None, None, False,
                Decision(Label.MAYBE, (reason,)), error=str(e),
            )  # fmt: skip
        else:
            results[path] = PhotoResult(
                path, info.captured_at, metrics, hash_, None, False, Decision(Label.KEEP, ())
            )
        if progress is not None:
            progress(done, len(files))

    finalize(list(results.values()), cfg)
    return [results[p] for p in sorted(results)]


def finalize(results: list[PhotoResult], cfg: Config) -> None:
    """Group bursts and decide every analysed result in place; errored results stay as they are.

    Shared by the CLI and the service worker so both produce identical labels.
    """
    by_path = {r.path: r for r in results}
    shots = [
        Shot(str(p), r.captured_at, r.phash, (-r.metrics.eyes_closed, r.metrics.sharpness))
        for p, r in by_path.items()
        if r.metrics is not None and r.phash is not None
    ]
    best_of: dict[Path, Path] = {}
    series = group(shots, cfg.series.max_gap_seconds, cfg.series.phash_max_distance)
    for series_id, keys in enumerate(series, start=1):
        winner = Path(best([s for s in shots if s.key in keys]))
        for key in keys:
            by_path[Path(key)].series_id = series_id
            best_of[Path(key)] = winner

    for path, r in by_path.items():
        if r.metrics is None:
            continue
        top = best_of.get(path)
        r.best_in_series = top == path
        duplicate_of = top.stem if top is not None and top != path else None
        r.decision = decide(r.metrics, cfg.thresholds, duplicate_of)
