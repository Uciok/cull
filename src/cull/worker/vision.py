"""describe_photo: one photo to the local vision model, on its own queue.

A separate queue and service, so a long batch of descriptions never holds up an analysis. This
module must stay light (no MediaPipe, no RAW decoder): the api imports it too, to send messages.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID

import cv2
import dramatiq
import numpy as np
from sqlalchemy.orm import Session, sessionmaker

from cull import descriptions as ds
from cull.db import Photo
from cull.logs import bind, get_logger, unbind
from cull.metrics import photo_described
from cull.storage import Storage, render_jpeg
from cull.vision import Description, VisionBadAnswer, VisionUnavailable
from cull.worker.broker import last_error, shared_broker

broker = shared_broker()
log = get_logger("cull.vision")

QUEUE = "vision"
MODEL_EDGE = 1024  # enough to read a badge; larger only makes the model slower
# Two answers, each with one possible follow-up, of at most 3 minutes; then some room.
TIME_LIMIT_MS = 15 * 60 * 1000


class Client(Protocol):
    @property
    def model(self) -> str: ...
    def describe(self, jpeg: bytes) -> Description: ...


@dataclass
class VisionDeps:
    sessions: sessionmaker[Session]
    storage: Storage
    client: Client


_deps: VisionDeps | None = None


def configure(deps: VisionDeps) -> None:
    global _deps
    _deps = deps


def _d() -> VisionDeps:
    if _deps is None:
        raise RuntimeError("worker not configured: call cull.worker.vision.configure()")
    return _deps


def _for_model(preview: bytes) -> bytes:
    img = cv2.imdecode(np.frombuffer(preview, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise VisionBadAnswer("the stored preview is unreadable")
    return render_jpeg(img, MODEL_EDGE)


def _describe(client: Client, jpeg: bytes) -> Description:
    try:
        return client.describe(jpeg)
    except VisionBadAnswer:
        return client.describe(jpeg)  # models are not deterministic: one more try


@dramatiq.actor(
    queue_name=QUEUE,
    on_retry_exhausted="describe_photo_failed",
    max_retries=2,
    min_backoff=100,
    max_backoff=1000,
    time_limit=TIME_LIMIT_MS,
)
def describe_photo(photo_id: str, request_id: str) -> None:
    d, rid = _d(), UUID(request_id)
    with d.sessions() as s:
        photo = s.get(Photo, UUID(photo_id))
        if photo is None or not ds.is_current(s, photo.photo_path, rid):
            return  # stopped, edited or asked again since
        path, key = photo.photo_path, photo.preview_key
    bind(photo_id=photo_id)
    started = time.perf_counter()
    try:
        error: str | None = None
        try:
            if key is None:
                raise VisionBadAnswer("the photo has no preview")
            result = _describe(d.client, _for_model(d.storage.get(key)))
        except (VisionUnavailable, VisionBadAnswer) as e:
            error = str(e)
        seconds = time.perf_counter() - started
        with d.sessions() as s:
            if error is None:
                stored = ds.complete(s, path, rid, result, d.client.model)
            else:
                stored = ds.fail(s, path, rid, error)
        outcome: Literal["done", "error"] = "error" if error else "done"
        photo_described(outcome, seconds)
        log.info("photo_described", outcome=outcome, stored=stored, ms=round(seconds * 1000),
                 error=error)  # fmt: skip
    finally:
        unbind("photo_id")


@dramatiq.actor(queue_name=QUEUE, max_retries=5)
def describe_photo_failed(message_data: dict[str, Any], retry_data: dict[str, Any]) -> None:
    """Postgres or storage kept failing: the request must not stay pending forever."""
    photo_id, request_id = message_data["args"]
    with _d().sessions() as s:
        photo = s.get(Photo, UUID(photo_id))
        if photo is not None:
            ds.fail(s, photo.photo_path, UUID(request_id), last_error(message_data))
    photo_described("error", None)
