"""Job tasks. Photo-level failures become `maybe` with a reason; infrastructure failures are
retried and, once retries run out, still counted so a job can never hang (spec: Errors)."""

from __future__ import annotations

import os
from typing import Any
from uuid import UUID

import dramatiq
from sqlalchemy import update

from cull.config import config_from_dict
from cull.db import Job, Photo
from cull.deps import Deps
from cull.exif import read_exif
from cull.jobs import PhotoOutcome, fail_job, finalize_job_rows, record_photo, register_photos
from cull.paths import resolve_job_path
from cull.pipeline import analyze, discover
from cull.preview import load_preview
from cull.storage import PREVIEW_EDGE, THUMB_EDGE, photo_storage_keys, render_jpeg
from cull.worker.broker import setup_broker

broker = setup_broker(os.environ.get("CULL_REDIS_URL"))

MAX_RETRIES, MIN_BACKOFF_MS, MAX_BACKOFF_MS = 2, 100, 1000
# A normal photo is delivered at most 1 + MAX_RETRIES times. More means earlier deliveries died
# without raising (segfault in a decoder, OOM kill) and the broker redelivered: stop the loop.
MAX_DELIVERIES = 1 + MAX_RETRIES

_deps: Deps | None = None


def configure(deps: Deps) -> None:
    global _deps
    _deps = deps


def _d() -> Deps:
    if _deps is None:
        raise RuntimeError("worker not configured: call cull.worker.actors.configure()")
    return _deps


@dramatiq.actor(
    on_retry_exhausted="prepare_job_failed",
    max_retries=MAX_RETRIES,
    min_backoff=MIN_BACKOFF_MS,
    max_backoff=MAX_BACKOFF_MS,
)
def prepare_job(job_id: str) -> None:
    d, jid = _d(), UUID(job_id)
    with d.sessions() as s:
        job = s.get(Job, jid)
        if job is None:
            return
        job.status = "scanning"
        s.commit()
        folder = resolve_job_path(d.settings.photos_root, job.path)
        files = discover(folder, exclude=None)
        exif = read_exif(files) if files else {}
        pending = register_photos(s, jid, folder, files, exif)
        complete = job.total > 0 and job.done == job.total
    for photo_id in pending:
        analyze_photo.send(str(photo_id))
    if not pending and complete:  # redelivered after every photo was already analysed
        finalize_job.send(job_id)


@dramatiq.actor(
    on_retry_exhausted="analyze_photo_failed",
    max_retries=MAX_RETRIES,
    min_backoff=MIN_BACKOFF_MS,
    max_backoff=MAX_BACKOFF_MS,
)
def analyze_photo(photo_id: str) -> None:
    d, pid = _d(), UUID(photo_id)
    with d.sessions() as s:
        attempts = s.execute(
            update(Photo)
            .where(Photo.id == pid, Photo.status == "pending")
            .values(attempts=Photo.attempts + 1)
            .returning(Photo.attempts)
        ).scalar_one_or_none()
        s.commit()  # counted before analysing, so a crash mid-analysis still counts
        photo = s.get(Photo, pid)
        if attempts is None or photo is None:  # unknown or already recorded
            return
        job = s.get(Job, photo.job_id)
        assert job is not None
        job_id, cfg = job.id, config_from_dict(job.config)
        path = d.settings.photos_root / job.path / photo.rel_path
        orientation = photo.orientation

    if attempts > MAX_DELIVERIES:
        crashed = f"worker crashed while analysing this file ({attempts - 1} times)"
        _record(pid, job_id, PhotoOutcome(None, None, crashed, None, None))
        return

    try:  # anything wrong with the file itself is the photo's result, not a retry
        img = load_preview(path, orientation)
        metrics, phash = analyze(img, cfg, d.detector())
    except Exception as e:
        outcome = PhotoOutcome(None, None, str(e) or type(e).__name__, None, None)
    else:
        thumb_key, preview_key = photo_storage_keys(job_id, pid)
        d.storage.put(thumb_key, render_jpeg(img, THUMB_EDGE))  # infra errors propagate: retried
        d.storage.put(preview_key, render_jpeg(img, PREVIEW_EDGE))
        outcome = PhotoOutcome(metrics, phash, None, thumb_key, preview_key)
    _record(pid, job_id, outcome)


def _record(photo_id: UUID, job_id: UUID, outcome: PhotoOutcome) -> None:
    with _d().sessions() as s:
        if record_photo(s, photo_id, outcome):
            finalize_job.send(str(job_id))


def _last_error(message_data: dict[str, Any]) -> str:
    """The final exception line of the last attempt (Retries middleware stores the traceback)."""
    tb = (message_data.get("options") or {}).get("traceback") or ""
    lines = [line for line in tb.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "failed after retries"


# Callbacks fire via `on_retry_exhausted`, i.e. only once every retry has failed.
# (`on_failure` would fire after *each* failed attempt and record a transient error as final.)
@dramatiq.actor(max_retries=MAX_RETRIES, min_backoff=MIN_BACKOFF_MS, max_backoff=MAX_BACKOFF_MS)
def analyze_photo_failed(message_data: dict[str, Any], retry_info: dict[str, Any]) -> None:
    pid = UUID(message_data["args"][0])
    with _d().sessions() as s:
        photo = s.get(Photo, pid)
        if photo is None:
            return
        job_id = photo.job_id
    _record(pid, job_id, PhotoOutcome(None, None, _last_error(message_data), None, None))


@dramatiq.actor(
    on_retry_exhausted="finalize_job_failed",
    max_retries=MAX_RETRIES,
    min_backoff=MIN_BACKOFF_MS,
    max_backoff=MAX_BACKOFF_MS,
)
def finalize_job(job_id: str) -> None:
    with _d().sessions() as s:
        finalize_job_rows(s, UUID(job_id))


def _fail(message_data: dict[str, Any], retry_info: dict[str, Any]) -> None:
    with _d().sessions() as s:
        fail_job(s, UUID(message_data["args"][0]), _last_error(message_data))


prepare_job_failed = dramatiq.actor(actor_name="prepare_job_failed", max_retries=MAX_RETRIES)(_fail)
finalize_job_failed = dramatiq.actor(actor_name="finalize_job_failed", max_retries=MAX_RETRIES)(
    _fail
)
