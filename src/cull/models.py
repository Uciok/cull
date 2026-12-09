"""Domain types shared across the pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path


class Label(StrEnum):
    KEEP = "keep"
    MAYBE = "maybe"
    REJECT = "reject"


@dataclass(frozen=True)
class Metrics:
    sharpness: float
    highlights: float  # fraction of near-white pixels, 0..1
    shadows: float  # fraction of near-black pixels, 0..1
    faces: int
    eyes_closed: int
    # Laplacian variance on the largest face. Reported only: skin is naturally smooth, so it
    # needs its own thresholds, which must be calibrated on a real culled event first.
    face_sharpness: float | None = None


@dataclass(frozen=True)
class Decision:
    label: Label
    reasons: tuple[str, ...]


@dataclass
class PhotoResult:
    path: Path
    captured_at: datetime | None
    metrics: Metrics | None
    phash: str | None
    series_id: int | None
    best_in_series: bool
    decision: Decision
    error: str | None = None
