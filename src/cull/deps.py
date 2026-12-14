"""Runtime dependencies shared by the api and the worker, injected so tests can swap them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy.orm import Session, sessionmaker

from cull.faces import FaceDetector
from cull.settings import Settings
from cull.storage import Storage


@dataclass
class Deps:
    settings: Settings
    sessions: sessionmaker[Session]
    storage: Storage
    detector: Callable[[], FaceDetector | None]  # lazy: models load once per worker process
    redis_ping: Callable[[], bool]
    # Messages waiting per Dramatiq queue (Redis LLEN); raises when Redis is unreachable.
    queue_lengths: Callable[[], dict[str, int]] = field(default=lambda: {})
    # Raises VisionUnavailable when the local model cannot be used right now.
    vision_check: Callable[[], None] = field(default=lambda: None)
