"""Faces and closed-eye detection: MediaPipe Face Landmarker + Eye Aspect Ratio (EAR)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

import cv2
import numpy as np

# MediaPipe 478-landmark indices, ordered p1..p6 (outer corner, top, top, inner corner,
# bottom, bottom) so that ear() pairs p2-p6 and p3-p5 as vertical distances.
LEFT_EYE = (362, 385, 387, 263, 373, 380)
RIGHT_EYE = (33, 160, 158, 133, 153, 144)


def ear(pts: np.ndarray) -> float:
    """Eye Aspect Ratio: (|p2-p6| + |p3-p5|) / (2 * |p1-p4|). Open ~0.3, closed < 0.2."""
    p1, p2, p3, p4, p5, p6 = pts
    vertical = np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)
    horizontal = np.linalg.norm(p1 - p4)
    return float(vertical / (2.0 * horizontal)) if horizontal > 0 else 0.0


@dataclass(frozen=True)
class Face:
    bbox: tuple[int, int, int, int]  # x, y, w, h in pixels of the analyzed image
    ear_left: float
    ear_right: float

    def closed(self, threshold: float) -> bool:
        return self.ear_left < threshold and self.ear_right < threshold


class FaceDetector:
    """Thin wrapper around MediaPipe Face Landmarker (IMAGE mode, up to 10 faces)."""

    def __init__(self, model_path: Path, max_faces: int = 10) -> None:
        from mediapipe.tasks.python import BaseOptions, vision

        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=max_faces,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)

    def detect(self, bgr: np.ndarray) -> list[Face]:
        import mediapipe as mp

        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._landmarker.detect(image)

        faces: list[Face] = []
        for landmarks in result.face_landmarks:
            pts = np.array([(lm.x * w, lm.y * h) for lm in landmarks], dtype=float)
            x0, y0 = pts.min(axis=0).clip(0)
            x1, y1 = pts.max(axis=0)
            bbox = (int(x0), int(y0), int(min(x1, w) - x0), int(min(y1, h) - y0))
            faces.append(Face(bbox, ear(pts[list(LEFT_EYE)]), ear(pts[list(RIGHT_EYE)])))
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
