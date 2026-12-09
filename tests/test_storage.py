import uuid

import cv2
import numpy as np
import pytest

from cull.storage import (
    PREVIEW_EDGE,
    THUMB_EDGE,
    MemoryStorage,
    photo_storage_keys,
    render_jpeg,
)


def _decode(data: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def test_render_jpeg_downscales_to_long_edge() -> None:
    img = np.zeros((2000, 3000, 3), np.uint8)
    assert _decode(render_jpeg(img, THUMB_EDGE)).shape[:2] == (267, 400)
    assert _decode(render_jpeg(img, PREVIEW_EDGE)).shape[:2] == (1067, 1600)


def test_render_jpeg_never_upscales() -> None:
    img = np.zeros((200, 300, 3), np.uint8)
    assert _decode(render_jpeg(img, PREVIEW_EDGE)).shape[:2] == (200, 300)


def test_memory_storage_round_trip_and_missing_key() -> None:
    s = MemoryStorage()
    s.put("a/b.jpg", b"x")
    assert s.get("a/b.jpg") == b"x"
    with pytest.raises(KeyError):
        s.get("nope")


def test_photo_storage_keys() -> None:
    job, photo = uuid.uuid4(), uuid.uuid4()
    assert photo_storage_keys(job, photo) == (
        f"jobs/{job}/{photo}/thumb.jpg",
        f"jobs/{job}/{photo}/preview.jpg",
    )
