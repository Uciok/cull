"""Worker metrics: time per analysis stage and photos processed.

The metrics are created on first use, not at import: in a worker, Dramatiq's Prometheus
middleware sets PROMETHEUS_MULTIPROC_DIR after process boot, and prometheus_client decides
at creation time whether a metric is shared across processes. Labels never carry photo ids or
paths (unbounded cardinality); per-photo detail belongs in the logs.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from typing import TYPE_CHECKING, Literal

import numpy as np

from cull.faces import Face, FaceDetector

if TYPE_CHECKING:
    from prometheus_client import Counter, Histogram

STAGES = ("preview", "analysis", "faces", "thumbnails", "storage", "record")
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)


# prometheus_client is imported inside these functions on purpose: see the module docstring.
@cache
def _stage_seconds() -> Histogram:
    from prometheus_client import Histogram

    return Histogram(
        "cull_stage_seconds", "Time spent in each analysis stage.", ["stage"], buckets=BUCKETS
    )


@cache
def _photos_processed() -> Counter:
    from prometheus_client import Counter

    return Counter("cull_photos_processed", "Photos analysed, by outcome.", ["outcome"])


@contextmanager
def stage(name: str) -> Iterator[None]:
    """Time the block as `name`, also when it raises (a slow failing S3 put still counts)."""
    if name not in STAGES:
        raise ValueError(f"unknown stage: {name}")
    start = time.perf_counter()
    try:
        yield
    finally:
        _stage_seconds().labels(stage=name).observe(time.perf_counter() - start)


def photo_processed(outcome: Literal["done", "error"]) -> None:
    _photos_processed().labels(outcome=outcome).inc()


class TimedDetector:
    """Times face detection without putting metrics code into the pure pipeline."""

    def __init__(self, inner: FaceDetector) -> None:
        self.inner = inner

    def detect(self, bgr: np.ndarray) -> list[Face]:
        with stage("faces"):
            return self.inner.detect(bgr)


VISION_BUCKETS = (1, 2.5, 5, 10, 15, 20, 30, 45, 60, 120, 300)


@cache
def _vision_seconds() -> Histogram:
    from prometheus_client import Histogram

    return Histogram(
        "cull_vision_seconds", "Time to describe one photo with the local model.",
        buckets=VISION_BUCKETS,
    )  # fmt: skip


@cache
def _vision_photos() -> Counter:
    from prometheus_client import Counter

    return Counter("cull_vision_photos", "Photos sent to be described, by outcome.", ["outcome"])


def photo_described(outcome: Literal["done", "error"], seconds: float | None) -> None:
    _vision_photos().labels(outcome=outcome).inc()
    if seconds is not None:
        _vision_seconds().observe(seconds)
