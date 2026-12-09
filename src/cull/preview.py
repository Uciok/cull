"""Preview extraction: the camera-embedded JPEG from RAW (no full RAW decode), or the JPG itself."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import rawpy

RAW_EXT = {".arw"}
JPG_EXT = {".jpg", ".jpeg"}


class PreviewError(Exception):
    pass


def apply_orientation(img: np.ndarray, orientation: int) -> np.ndarray:
    """Rotate per EXIF Orientation: 3 = 180, 6 = 90 CW, 8 = 90 CCW; anything else unchanged."""
    if orientation == 3:
        return np.rot90(img, 2)
    if orientation == 6:
        return np.rot90(img, -1)
    if orientation == 8:
        return np.rot90(img, 1)
    return img


def _decode(data: bytes, path: Path) -> np.ndarray:
    # OpenCV would apply the JPEG's own EXIF orientation; we rotate exactly once, from exiftool.
    flags = cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), flags)
    if img is None:
        raise PreviewError(f"cannot decode image: {path.name}")
    return np.asarray(img)


def load_preview(path: Path, orientation: int = 1) -> np.ndarray:
    """BGR preview, upright. The source file is only ever opened for reading."""
    ext = path.suffix.lower()
    if ext in RAW_EXT:
        try:
            with rawpy.imread(str(path)) as raw:
                thumb = raw.extract_thumb()
        except rawpy.LibRawError as e:
            raise PreviewError(f"cannot read RAW {path.name}: {e}") from e
        if thumb.format != rawpy.ThumbFormat.JPEG:
            raise PreviewError(f"no embedded JPEG in {path.name}")
        img = _decode(bytes(thumb.data), path)
    elif ext in JPG_EXT:
        img = _decode(path.read_bytes(), path)
    else:
        raise PreviewError(f"unsupported file type: {path.name}")
    return np.ascontiguousarray(apply_orientation(img, orientation))
