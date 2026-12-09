"""Burst / near-duplicate grouping by capture time and perceptual hash."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import cv2
import imagehash
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Shot:
    key: str
    captured_at: datetime | None
    phash: str
    score: tuple[float, ...]  # higher is better, compared lexicographically


def phash(bgr: np.ndarray) -> str:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return str(imagehash.phash(Image.fromarray(rgb)))


def _distance(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def group(shots: list[Shot], max_gap_s: float, max_dist: int) -> list[list[str]]:
    """Consecutive shots join a series when both close in time and visually similar.

    Shots without a timestamp are never grouped. Only series of 2+ shots are returned.
    """
    timed = sorted(
        ((s.captured_at, s) for s in shots if s.captured_at is not None), key=lambda p: p[0]
    )
    series: list[list[Shot]] = []
    prev_at: datetime | None = None
    for at, s in timed:
        if series and prev_at is not None:
            gap = (at - prev_at).total_seconds()
            if gap <= max_gap_s and _distance(series[-1][-1].phash, s.phash) <= max_dist:
                series[-1].append(s)
                prev_at = at
                continue
        series.append([s])
        prev_at = at
    return [[s.key for s in members] for members in series if len(members) >= 2]


def best(shots: list[Shot]) -> str:
    """Key of the highest-scoring shot; ties go to the alphabetically earlier key."""
    return min(shots, key=lambda s: (tuple(-x for x in s.score), s.key)).key
