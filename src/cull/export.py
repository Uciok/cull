"""Lightroom sidecars next to the photos, from the effective (manual or automatic) decisions.

Create-only: an existing .xmp is never touched, not even one an earlier export wrote
(ADR 0001, ADR 0008). Writes go only through `export_root`, the api's writable mount.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cull.config import config_from_dict
from cull.db import Job, Override, Photo
from cull.models import Decision, Label
from cull.xmp import WriteStatus, render_xmp, write_xmp


class JobNotDone(RuntimeError):
    pass


@dataclass
class ExportResult:
    written: list[str] = field(default_factory=list)
    skipped_exists: list[str] = field(default_factory=list)
    skipped_error: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (photo, OS error message)


def export_job(s: Session, job_id: UUID, export_root: Path) -> ExportResult:
    job = s.get(Job, job_id)
    if job is None:
        raise LookupError(f"job {job_id} not found")
    if job.status != "done":
        raise JobNotDone(f"job is {job.status}, export needs a finished job")
    styles = config_from_dict(job.config).xmp
    rows = s.execute(
        select(Photo, Override)
        .outerjoin(Override, Override.photo_path == Photo.photo_path)
        .where(Photo.job_id == job_id)
        .order_by(Photo.rel_path)
    )
    result = ExportResult()
    job_folder = (export_root / job.path).resolve()
    for photo, override in rows:
        if override is None and (photo.status == "error" or photo.label is None):
            result.skipped_error.append(photo.rel_path)
            continue
        if override is not None:
            label = Label(override.label)
            auto = [] if photo.status == "error" else list(photo.reasons)
            reasons = (*auto, f"manual: {label.value}")
        else:
            label = Label(photo.label)
            reasons = tuple(photo.reasons)
        content = render_xmp(styles[label], Decision(label, reasons))
        target = export_root / job.path / PurePosixPath(photo.rel_path).with_suffix(".xmp")
        # Only next to the photo, in its existing folder: never create folders (a renamed
        # session would reappear holding only sidecars) and never follow a folder that became a
        # link elsewhere. With the whole home folder writable, this is the guard (ADR 0008).
        if not target.parent.is_dir():
            result.failed.append((photo.rel_path, "the folder no longer exists"))
            continue
        if not target.parent.resolve().is_relative_to(job_folder):
            result.failed.append((photo.rel_path, "the folder is now a link to elsewhere"))
            continue
        try:
            status = write_xmp(target, content, create_dirs=False)
        except OSError as e:  # one unwritable folder must not abort the rest
            result.failed.append((photo.rel_path, f"{e.strerror or e}"))
            continue
        if status is WriteStatus.WRITTEN:
            result.written.append(photo.rel_path)
        else:
            result.skipped_exists.append(photo.rel_path)
    job.reviewed_at = func.now()  # exporting means the review is finished (ADR 0011)
    s.commit()
    return result
