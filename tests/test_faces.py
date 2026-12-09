from pathlib import Path

import numpy as np
import pytest

from cull.faces import Face, FaceDetector, face_crop

MODELS = Path(__file__).resolve().parents[1] / "models"
HAVE_MODELS = (MODELS / "face_landmarker.task").exists() and (
    MODELS / "face_detection_yunet_2023mar.onnx"
).exists()

BBOX = (10, 10, 50, 60)


def test_closed_when_both_eyes_blink() -> None:
    assert Face(BBOX, 0.9, 0.8, 0.7).closed(0.6)


def test_open_when_one_eye_open() -> None:
    assert not Face(BBOX, 0.9, 0.8, 0.3).closed(0.6)


def test_unknown_blink_is_not_closed() -> None:
    """A face too small for landmarks must never count as closed-eyed."""
    assert not Face(BBOX, 0.9, None, None).closed(0.6)


def test_face_crop_is_square_with_margin_and_clamped() -> None:
    img = np.zeros((100, 200, 3), np.uint8)
    crop = face_crop(img, (0, 0, 40, 40), margin=1.6)
    # 64 px square centred on (20, 20) is clamped at the top-left corner
    assert crop.shape == (52, 52, 3)


@pytest.mark.skipif(not HAVE_MODELS, reason="run `make models` first")
def test_detector_no_faces_on_texture(sharp_img: np.ndarray) -> None:
    with FaceDetector(MODELS) as detector:
        assert detector.detect(sharp_img) == []
