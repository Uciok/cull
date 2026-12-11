"""Evaluation pairs from reviewed folders in Postgres (thin adapter over the schema)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from cull.db import Job, Override, Photo
from cull.evaluation.report import Pair
from cull.models import Label


def reviewed_pairs(s: Session) -> tuple[list[Pair], int, int]:
    """(pairs sorted by path, photos left out for having no automatic label, folders counted).

    One row per file, from its latest reviewed job; truth is the override, else the auto label.
    """
    latest_reviewed = (
        select(Photo.id)
        .join(Job, Job.id == Photo.job_id)
        .where(Job.reviewed_at.is_not(None))
        .ext(distinct_on(Photo.photo_path))
        .order_by(Photo.photo_path, Job.created_at.desc())
    )
    rows = s.execute(
        select(Photo.photo_path, Photo.job_id, Photo.label, Photo.reasons, Override.label)
        .outerjoin(Override, Override.photo_path == Photo.photo_path)
        .where(Photo.id.in_(latest_reviewed))
        .order_by(Photo.photo_path)
    ).all()
    pairs: list[Pair] = []
    errors = 0
    folders = set()
    for path, job_id, auto, reasons, manual in rows:
        folders.add(job_id)
        if auto is None:
            errors += 1
            continue
        truth = Label(manual) if manual is not None else Label(auto)
        pairs.append(Pair(path, Label(auto), truth, tuple(reasons)))
    return pairs, errors, len(folders)
