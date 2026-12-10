"""Job bookkeeping in Postgres: registration, per-photo results, completion, finalize."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from cull.config import Config, config_from_dict, config_to_dict
from cull.db import Job, Override, Photo
from cull.exif import ExifInfo
from cull.models import Decision, Label, Metrics, PhotoResult
from cull.paths import photo_key
from cull.pipeline import finalize


@dataclass(frozen=True)
class PhotoOutcome:
    """What analyzing one photo produced: metrics, or an error message."""

    metrics: Metrics | None
    phash: str | None
    error: str | None
    thumb_key: str | None
    preview_key: str | None


def create_job(s: Session, rel_path: str, cfg: Config) -> UUID:
    job = Job(path=rel_path, status="queued", config=config_to_dict(cfg))
    s.add(job)
    s.commit()
    return job.id


def _get_job(s: Session, job_id: UUID) -> Job:
    job = s.get(Job, job_id)
    if job is None:
        raise LookupError(f"job {job_id} not found")
    return job


def register_photos(
    s: Session, job_id: UUID, root: Path, files: list[Path], exif: dict[Path, ExifInfo]
) -> list[UUID]:
    """Insert one pending row per file (idempotent); return ids of rows still pending."""
    job = _get_job(s, job_id)
    rows = []
    for f in files:
        rel = f.relative_to(root).as_posix()
        info = exif.get(f, ExifInfo(None, 1))
        rows.append(
            {
                "id": uuid.uuid4(),
                "job_id": job_id,
                "rel_path": rel,
                "photo_path": photo_key(job.path, rel),
                "captured_at": info.captured_at,
                "orientation": info.orientation,
                "status": "pending",
                "best_in_series": False,
                "reasons": [],
            }
        )
    if rows:
        s.execute(
            insert(Photo).values(rows).on_conflict_do_nothing(index_elements=["job_id", "rel_path"])
        )
    job.total = s.scalar(select(func.count()).where(Photo.job_id == job_id)) or 0
    if job.total == 0:
        job.status, job.finished_at = "done", func.now()
    else:
        job.status = "analyzing"
    s.commit()
    pending = select(Photo.id).where(Photo.job_id == job_id, Photo.status == "pending")
    return list(s.scalars(pending.order_by(Photo.rel_path)))


def record_photo(s: Session, photo_id: UUID, outcome: PhotoOutcome) -> bool:
    """Store one photo's outcome and count it once; True only for the call completing the job.

    The `status = 'pending'` guard makes redelivered messages a no-op, and the job row update
    is atomic, so exactly one caller sees done == total even with concurrent workers.
    """
    if outcome.error is not None:
        values: dict[str, object] = {
            "status": "error",
            "error": outcome.error,
            "label": Label.MAYBE.value,
            "reasons": [f"error: {outcome.error}"],
        }
    else:
        m = outcome.metrics
        assert m is not None, "an outcome without error must carry metrics"
        values = {
            "status": "done",
            "sharpness": m.sharpness,
            "highlights": m.highlights,
            "shadows": m.shadows,
            "faces": m.faces,
            "eyes_closed": m.eyes_closed,
            "face_sharpness": m.face_sharpness,
            "phash": outcome.phash,
            "thumb_key": outcome.thumb_key,
            "preview_key": outcome.preview_key,
        }
    job_id = s.execute(
        update(Photo)
        .where(Photo.id == photo_id, Photo.status == "pending")
        .values(**values)
        .returning(Photo.job_id)
    ).scalar_one_or_none()
    if job_id is None:  # already recorded (duplicate delivery) or unknown id
        s.rollback()
        return False
    done, total = s.execute(
        update(Job)
        .where(Job.id == job_id)
        .values(done=Job.done + 1, updated_at=func.now())
        .returning(Job.done, Job.total)
    ).one()
    s.commit()
    return bool(done == total)


def finalize_job_rows(s: Session, job_id: UUID) -> None:
    """Series + decisions for all analysed photos of a job, with the job's config snapshot."""
    job = _get_job(s, job_id)
    job.status = "finalizing"
    s.commit()
    photos = list(s.scalars(select(Photo).where(Photo.job_id == job_id, Photo.status == "done")))
    results = {
        p.id: PhotoResult(
            Path(p.rel_path),
            p.captured_at,
            Metrics(
                p.sharpness or 0.0,
                p.highlights or 0.0,
                p.shadows or 0.0,
                p.faces or 0,
                p.eyes_closed or 0,
                p.face_sharpness,
            ),
            p.phash,
            None,
            False,
            Decision(Label.KEEP, ()),
        )  # fmt: skip
        for p in photos
    }
    finalize(list(results.values()), config_from_dict(job.config))
    for p in photos:
        r = results[p.id]
        p.series_id, p.best_in_series = r.series_id, r.best_in_series
        p.label, p.reasons = r.decision.label.value, list(r.decision.reasons)
    job.status, job.finished_at = "done", func.now()
    s.commit()


def touch_job(s: Session, job_id: UUID) -> None:
    """Mark progress that is not a photo result yet (scanning a large folder), see stuck alert."""
    s.execute(update(Job).where(Job.id == job_id).values(updated_at=func.now()))
    s.commit()


def fail_job(s: Session, job_id: UUID, error: str) -> None:
    job = _get_job(s, job_id)
    job.status, job.error, job.finished_at = "failed", error, func.now()
    s.commit()


def effective_label(photo: Photo, override: Override | None) -> str | None:
    return override.label if override is not None else photo.label
