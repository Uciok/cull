"""Synthetic images with known expected labels: the CI regression gate (no real photos, no people).

The builders are also the test fixtures (tests/conftest.py), so there is one source of truth.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from cull.evaluation.report import EvalReport
from cull.exif import ExifInfo
from cull.models import Label

H, W = 1600, 2400


def texture() -> np.ndarray:
    rng = np.random.default_rng(42)
    noise = rng.integers(40, 216, size=(H, W), dtype=np.uint8)
    yy, xx = np.mgrid[0:H, 0:W]
    checker = (((yy // 40) + (xx // 40)) % 2 * 80).astype(np.uint8)
    gray = cv2.addWeighted(noise, 0.6, checker, 0.6, 0)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def blurry() -> np.ndarray:
    return cv2.GaussianBlur(texture(), (0, 0), 8)


def bokeh() -> np.ndarray:
    sharp = texture()
    img = cv2.GaussianBlur(sharp, (0, 0), 8)
    # Subject spans the central tile of a 3x3 grid, like a car filling the middle of a frame.
    cy, cx, r = H // 2, W // 2, 400
    img[cy - r : cy + r, cx - r : cx + r] = sharp[cy - r : cy + r, cx - r : cx + r]
    return img


def overexposed() -> np.ndarray:
    img = texture()
    img[:, : int(W * 0.6)] = 255
    return img


def scene() -> np.ndarray:
    """Large shapes plus fine grain: stable perceptual hash, like a real frame of a burst.

    Pure noise textures are pathological for pHash (DCT terms sit near the median and flip).
    """
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (90, 120, 150)
    cv2.circle(img, (800, 700), 350, (20, 200, 240), -1)
    cv2.rectangle(img, (1500, 300), (2100, 1300), (200, 60, 30), -1)
    grain = np.random.default_rng(1).integers(-40, 40, (H, W, 1)).astype(np.int16)
    return np.clip(img.astype(np.int16) + grain, 0, 255).astype(np.uint8)


def dark() -> np.ndarray:
    return np.full((H, W, 3), 2, dtype=np.uint8)


def _soft_scene() -> np.ndarray:
    return cv2.GaussianBlur(scene(), (0, 0), 1.0)


# name, builder, expected label, seconds after the start. Singles sit >= 10 s apart so they never
# form a burst; the burst frames are 0.5 s apart: the sharpest is kept, the others are "maybe".
_SET: list[tuple[str, Callable[[], np.ndarray], Label, float]] = [
    ("sharp.jpg", texture, Label.KEEP, 0),
    ("bokeh.jpg", bokeh, Label.KEEP, 20),
    ("blurry.jpg", blurry, Label.REJECT, 40),
    ("blown-out.jpg", overexposed, Label.REJECT, 60),
    ("crushed.jpg", dark, Label.REJECT, 80),
    ("burst-1.jpg", _soft_scene, Label.MAYBE, 100),
    ("burst-2.jpg", scene, Label.KEEP, 100.5),
    ("burst-3.jpg", _soft_scene, Label.MAYBE, 101),
]


def write_synthetic_set(
    folder: Path,
) -> tuple[list[Path], dict[Path, ExifInfo], dict[Path, Label]]:
    """Write the set as JPEGs into `folder`; return (files, exif, expected labels)."""
    start = datetime(2026, 1, 1, 12, 0, 0)
    files: list[Path] = []
    exif: dict[Path, ExifInfo] = {}
    expected: dict[Path, Label] = {}
    for name, build, label, offset in _SET:
        path = folder / name
        if not cv2.imwrite(str(path), build()):
            raise OSError(f"cannot write {path}")
        files.append(path)
        exif[path] = ExifInfo(start + timedelta(seconds=offset), 1)
        expected[path] = label
    return files, exif, expected


def write_demo_set(out: Path) -> list[Path]:
    """The synthetic set as `out/Demo/*.jpg` with real EXIF capture times, for the k3s demo.

    The worker reads capture times with exiftool, so they must be in the files for the burst to
    form. Only these freshly written demo files are ever touched; safe to run again.
    """
    exiftool = shutil.which("exiftool")
    if exiftool is None:
        raise RuntimeError("exiftool not found; install it with `brew install exiftool`")
    folder = out / "Demo"
    folder.mkdir(parents=True, exist_ok=True)
    files, exif, _ = write_synthetic_set(folder)
    for path in files:
        at = exif[path].captured_at
        assert at is not None
        subprocess.run(
            [
                exiftool, "-q", "-overwrite_original",
                f"-DateTimeOriginal={at:%Y:%m:%d %H:%M:%S}",
                f"-SubSecTimeOriginal={at.microsecond // 1000:03d}",
                str(path),
            ],
            check=True,
            capture_output=True,
        )  # fmt: skip
    return files


def check_gate(r: EvalReport, baseline_agreement: float) -> list[str]:
    """Reasons the synthetic run fails the gate; empty when it passes."""
    failures: list[str] = []
    if r.rescued_rejects:
        names = ", ".join(p.path for p in r.rescued_rejects)
        failures.append(f"{len(r.rescued_rejects)} rescued rejects (keepers rejected): {names}")
    if r.agreement is None or r.agreement < baseline_agreement:
        failures.append(f"agreement {r.agreement} is below the baseline {baseline_agreement}")
    return failures
