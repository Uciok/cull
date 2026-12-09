"""Technical quality metrics on a normalized grayscale preview."""

from __future__ import annotations

import cv2
import numpy as np

NDArray = np.ndarray


def normalize(img: NDArray, long_edge: int = 1600) -> NDArray:
    """BGR (or gray) -> uint8 gray with the long edge resized to `long_edge`."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape[:2]
    scale = long_edge / max(h, w)
    size = (round(w * scale), round(h * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    return np.asarray(cv2.resize(gray, size, interpolation=interp), dtype=np.uint8)


def laplacian_var(gray: NDArray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def sharpness(gray: NDArray, roi: tuple[int, int, int, int] | None = None) -> float:
    """Laplacian variance inside `roi` (x, y, w, h), else the sharpest tile of a 3x3 grid.

    Taking the max tile rewards a sharp subject against an intentionally blurred background.
    """
    if roi is not None:
        x, y, w, h = roi
        return laplacian_var(gray[y : y + h, x : x + w])
    h, w = gray.shape[:2]
    ys = np.linspace(0, h, 4, dtype=int)
    xs = np.linspace(0, w, 4, dtype=int)
    tiles = (gray[ys[i] : ys[i + 1], xs[j] : xs[j + 1]] for i in range(3) for j in range(3))
    return max(laplacian_var(tile) for tile in tiles)


def exposure(gray: NDArray) -> tuple[float, float]:
    """(fraction of pixels >= 250, fraction of pixels <= 5)."""
    total = gray.size
    return float(np.count_nonzero(gray >= 250)) / total, float(np.count_nonzero(gray <= 5)) / total
