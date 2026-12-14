"""Photo description routes (M7). They never touch labels, overrides or `reviewed_at`."""

from __future__ import annotations

import time
from datetime import timedelta
from uuid import UUID

from fastapi import FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from cull import descriptions as ds
from cull.api.schemas import (
    DescriptionEdit,
    DescriptionOut,
    DescriptionsQueued,
    DescriptionsStopped,
    VisionStatus,
)
from cull.db import DescriptionRow, Job, Photo
from cull.deps import Deps
from cull.logs import get_logger
from cull.vision import VisionUnavailable
from cull.worker.vision import describe_photo

STATUS_TTL_S = 10.0
# Longer than the worker can hold its few prefetched messages after the queue looks empty.
LOST_AFTER = timedelta(minutes=45)

log = get_logger("cull.api")


def _out(photo_id: UUID, row: DescriptionRow) -> DescriptionOut:
    fields = {k: getattr(row, k) for k in DescriptionOut.model_fields if k != "photo_id"}
    return DescriptionOut(photo_id=photo_id, **fields)


def _photo(s: Session, photo_id: UUID) -> Photo:
    photo = s.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "photo not found")
    return photo


def _job(s: Session, job_id: UUID) -> None:
    if s.get(Job, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")


def install(app: FastAPI, deps: Deps) -> None:
    cached: tuple[float, VisionStatus] | None = None

    def current() -> VisionStatus:
        nonlocal cached
        now = time.monotonic()
        if cached is not None and now - cached[0] < STATUS_TTL_S:
            return cached[1]
        model, reason = deps.settings.vision_model, None
        if model is None:
            reason = "descriptions are turned off (CULL_VISION_MODEL is not set)"
        else:
            try:
                deps.vision_check()
            except VisionUnavailable as e:
                reason = str(e)
        result = VisionStatus(available=reason is None, model=model, reason=reason)
        cached = (now, result)
        return result

    def require_vision() -> None:
        now = current()
        if not now.available:
            raise HTTPException(status.HTTP_409_CONFLICT, now.reason)

    def send(s: Session, requests: list[tuple[UUID, UUID]], paths: list[str]) -> None:
        try:
            for photo_id, request_id in requests:
                describe_photo.send(str(photo_id), str(request_id))
        except Exception as e:  # Redis down: nothing may stay pending without a message
            ds.cancel(s, paths)
            log.error("descriptions_not_queued", error=str(e))
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "the task queue is not available"
            ) from e

    def queue_is_empty() -> bool:
        try:
            lengths = deps.queue_lengths()
        except Exception:
            return False  # unknown, so assume the requests are still there
        return "vision" in lengths and lengths["vision"] + lengths.get("vision.DQ", 0) == 0

    @app.get("/vision")
    def vision_status() -> VisionStatus:
        """Can photos be described right now, and if not, why."""
        return current()

    @app.post("/photos/{photo_id}/description", status_code=status.HTTP_202_ACCEPTED)
    def describe(photo_id: UUID) -> DescriptionOut:
        with deps.sessions() as s:
            photo = _photo(s, photo_id)
            path = photo.photo_path
            if photo.preview_key is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "the photo has no preview")
            require_vision()
            request_id = ds.request(s, path)
            send(s, [(photo_id, request_id)], [path])
            row = ds.get(s, path)
            if row is None:  # stopped in the meantime
                raise HTTPException(status.HTTP_409_CONFLICT, "stopped")
            return _out(photo_id, row)

    @app.patch("/photos/{photo_id}/description")
    def edit(photo_id: UUID, body: DescriptionEdit) -> DescriptionOut:
        with deps.sessions() as s:
            path = _photo(s, photo_id).photo_path
            row = ds.edit(s, path, body.make or None, body.model or None, body.caption)
            return _out(photo_id, row)

    @app.get("/jobs/{job_id}/descriptions")
    def list_descriptions(job_id: UUID) -> list[DescriptionOut]:
        with deps.sessions() as s:
            _job(s, job_id)
            if queue_is_empty():
                ds.expire(s, job_id, LOST_AFTER)
            return [_out(photo_id, row) for photo_id, row in ds.for_job(s, job_id)]

    @app.post("/jobs/{job_id}/descriptions", status_code=status.HTTP_202_ACCEPTED)
    def describe_keeps(job_id: UUID) -> DescriptionsQueued:
        """Every kept photo of the job that has no description yet."""
        with deps.sessions() as s:
            _job(s, job_id)
            require_vision()
            requests = ds.request_keeps(s, job_id)
            ids = [photo_id for photo_id, _ in requests]
            paths = [p for p in (s.get(Photo, i) for i in ids) if p is not None]
            send(s, requests, [p.photo_path for p in paths])
        log.info("descriptions_queued", job_id=str(job_id), photos=len(requests))
        return DescriptionsQueued(queued=len(requests))

    @app.delete("/jobs/{job_id}/descriptions")
    def stop(job_id: UUID) -> DescriptionsStopped:
        """Stop waiting photos. Finished descriptions stay."""
        with deps.sessions() as s:
            _job(s, job_id)
            return DescriptionsStopped(stopped=ds.stop(s, job_id))
