"""Faces and closed eyes.

Two stages, both local:
1. OpenCV YuNet finds faces, including small ones in wide event frames.
2. MediaPipe Face Landmarker runs on each face crop and returns eyeBlink blendshape scores
   (0 = open, 1 = closed). Unlike EAR, these don't mistake a smile or a squint for a blink.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

import cv2
import numpy as np

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
LANDMARKER_FILE = "face_landmarker.task"

CROP_SIZE = 256  # landmarker input; it expects a face filling most of the frame
CROP_MARGIN = 1.6  # square crop side relative to the larger face-box side


@dataclass(frozen=True)
class Face:
    bbox: tuple[int, int, int, int]  # x, y, w, h in pixels of the image passed to detect()
    score: float
    blink_left: float | None  # None: face too small for reliable landmarks
    blink_right: float | None

    def closed(self, threshold: float) -> bool:
        if self.blink_left is None or self.blink_right is None:
            return False
        return self.blink_left > threshold and self.blink_right > threshold


def face_crop(
    img: np.ndarray, bbox: tuple[int, int, int, int], margin: float = CROP_MARGIN
) -> np.ndarray:
    """Square crop centred on the face box, `margin` times its larger side, clamped to the image."""
    x, y, w, h = bbox
    side = max(w, h) * margin
    cx, cy = x + w / 2, y + h / 2
    x0, y0 = max(0, round(cx - side / 2)), max(0, round(cy - side / 2))
    x1, y1 = min(img.shape[1], round(cx + side / 2)), min(img.shape[0], round(cy + side / 2))
    return img[y0:y1, x0:x1]


class FaceDetector:
    """YuNet detection + MediaPipe blendshapes. Reuse one instance for a whole run."""

    def __init__(
        self,
        models_dir: Path,
        min_score: float = 0.85,
        max_long_edge: int = 2400,
        min_landmark_px: int = 40,
    ) -> None:
        from mediapipe.tasks.python import BaseOptions, vision

        self._yunet = cv2.FaceDetectorYN.create(
            str(models_dir / YUNET_FILE), "", (320, 320), min_score, 0.3, 5000
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(models_dir / LANDMARKER_FILE)),
                running_mode=vision.RunningMode.IMAGE,
                num_faces=1,
                output_face_blendshapes=True,
            )
        )
        self._max_long_edge = max_long_edge
        self._min_landmark_px = min_landmark_px

    def _blinks(self, crop: np.ndarray) -> tuple[float | None, float | None]:
        import mediapipe as mp

        interp = cv2.INTER_AREA if crop.shape[0] > CROP_SIZE else cv2.INTER_CUBIC
        rgb = cv2.cvtColor(cv2.resize(crop, (CROP_SIZE, CROP_SIZE), interpolation=interp),
                           cv2.COLOR_BGR2RGB)  # fmt: skip
        result = self._landmarker.detect(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        )
        if not result.face_blendshapes:
            return None, None
        scores = {b.category_name: float(b.score) for b in result.face_blendshapes[0]}
        return scores.get("eyeBlinkLeft"), scores.get("eyeBlinkRight")

    def detect(self, bgr: np.ndarray) -> list[Face]:
        h, w = bgr.shape[:2]
        scale = min(1.0, self._max_long_edge / max(h, w))
        small = (
            cv2.resize(bgr, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
            if scale < 1
            else bgr
        )
        self._yunet.setInputSize((small.shape[1], small.shape[0]))
        _, found = self._yunet.detect(small)
        if found is None:
            return []

        faces: list[Face] = []
        for row in found:
            x, y, fw, fh = (float(v) / scale for v in row[:4])
            bbox = (max(0, round(x)), max(0, round(y)), round(fw), round(fh))
            left = right = None
            if min(fw, fh) >= self._min_landmark_px:
                left, right = self._blinks(face_crop(bgr, bbox))
            faces.append(Face(bbox, float(row[14]), left, right))
        return faces

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
