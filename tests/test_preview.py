from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
import pytest
import rawpy

from cull import preview
from cull.preview import PreviewError, apply_orientation, load_preview


def test_orientation_6_rotates_cw() -> None:
    img = np.array([[1, 2, 3], [4, 5, 6]])
    out = apply_orientation(img, 6)
    assert out.shape == (3, 2)
    assert out[0, 0] == 4 and out[0, 1] == 1


def test_orientation_8_rotates_ccw() -> None:
    img = np.array([[1, 2, 3], [4, 5, 6]])
    assert apply_orientation(img, 8)[0, 0] == 3


def test_orientation_3_and_unknown() -> None:
    img = np.array([[1, 2], [3, 4]])
    assert apply_orientation(img, 3)[0, 0] == 4
    assert apply_orientation(img, 1) is img
    assert apply_orientation(img, 99) is img


def test_load_jpg_preview(tmp_path: Path, sharp_img: np.ndarray) -> None:
    path = tmp_path / "a.JPG"
    cv2.imwrite(str(path), sharp_img[:100, :200])
    img = load_preview(path)
    assert img.shape == (100, 200, 3)


def test_load_jpg_applies_orientation(tmp_path: Path, sharp_img: np.ndarray) -> None:
    path = tmp_path / "a.jpg"
    cv2.imwrite(str(path), sharp_img[:100, :200])
    assert load_preview(path, orientation=6).shape == (200, 100, 3)


def test_unreadable_jpg_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.jpg"
    path.write_bytes(b"not a jpeg")
    with pytest.raises(PreviewError):
        load_preview(path)


def test_arw_without_jpeg_thumb_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeRaw:
        def __enter__(self) -> "FakeRaw":
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def extract_thumb(self) -> Any:
            return SimpleNamespace(format=rawpy.ThumbFormat.BITMAP, data=b"")

    monkeypatch.setattr(preview.rawpy, "imread", lambda _p: FakeRaw())
    path = tmp_path / "x.ARW"
    path.write_bytes(b"")
    with pytest.raises(PreviewError, match="no embedded JPEG"):
        load_preview(path)


def test_jpg_with_exif_orientation_is_rotated_once(tmp_path: Path) -> None:
    from PIL import Image

    pixels = np.zeros((200, 300, 3), np.uint8)
    pixels[:20, :20] = 255  # marker in the stored top-left corner
    exif = Image.Exif()
    exif[0x0112] = 6
    path = tmp_path / "portrait.jpg"
    Image.fromarray(pixels).save(path, exif=exif)

    img = load_preview(path, orientation=6)

    assert img.shape[:2] == (300, 200)
    assert img[5, 195].mean() > 200  # stored top-left lands top-right after 90 CW
