from pathlib import Path

import numpy as np
import pytest

from cull.faces import Face, FaceDetector, ear

MODEL = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"


def eye(width: float, height: float) -> np.ndarray:
    """Six eye landmarks p1..p6 in MediaPipe order: corner, top, top, corner, bottom, bottom."""
    half = height / 2
    return np.array(
        [
            [0, 0],
            [width / 3, -half],
            [2 * width / 3, -half],
            [width, 0],
            [2 * width / 3, half],
            [width / 3, half],
        ],
        dtype=float,
    )


def test_ear_open_eye() -> None:
    assert ear(eye(30, 12)) == pytest.approx(0.4)


def test_ear_closed_eye() -> None:
    assert ear(eye(30, 2)) < 0.2


def test_face_closed_requires_both_eyes() -> None:
    bbox = (0, 0, 10, 10)
    assert Face(bbox, 0.1, 0.1).closed(0.2)
    assert not Face(bbox, 0.1, 0.3).closed(0.2)


@pytest.mark.skipif(not MODEL.exists(), reason="run `make models` first")
def test_detector_no_faces_on_texture(sharp_img: np.ndarray) -> None:
    with FaceDetector(MODEL) as detector:
        assert detector.detect(sharp_img) == []
