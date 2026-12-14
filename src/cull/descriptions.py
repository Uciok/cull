"""Stored photo descriptions: request, result, edit, stop (ADR 0013).

Every request gets an id and only the awaited id may write a result, in one UPDATE. So a result
that arrives after an edit, a stop or a newer request changes nothing.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import CursorResult, case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from cull.db import DescriptionRow, Override, Photo
from cull.models import Label
from cull.vision import Description

D = DescriptionRow


def get(s: Session, photo_path: str) -> DescriptionRow | None:
    return s.scalar(
        select(D).where(D.photo_path == photo_path).execution_options(populate_existing=True)
    )


def _request(s: Session, photo_path: str) -> UUID:
    rid = uuid4()
    values = {"status": "pending", "request_id": rid, "error": None}
    stmt = insert(D).values(photo_path=photo_path, **values)
    s.execute(
        stmt.on_conflict_do_update(
            index_elements=[D.photo_path], set_={**values, "updated_at": func.now()}
        )
    )
    return rid


def request(s: Session, photo_path: str) -> UUID:
    """Await a new result. An older text stays until the new one arrives."""
    rid = _request(s, photo_path)
    s.commit()
    return rid


def request_keeps(s: Session, job_id: UUID) -> list[tuple[UUID, UUID]]:
    """Request every kept photo of the job that has no description; (photo id, request id)."""
    rows = s.execute(
        select(Photo.id, Photo.photo_path)
        .outerjoin(Override, Override.photo_path == Photo.photo_path)
        .outerjoin(D, D.photo_path == Photo.photo_path)
        .where(
            Photo.job_id == job_id,
            Photo.preview_key.is_not(None),
            func.coalesce(Override.label, Photo.label) == Label.KEEP.value,
            or_(D.status.is_(None), D.status == "error"),
        )
        .order_by(Photo.captured_at.asc().nulls_last(), Photo.rel_path)
    ).all()
    queued = [(photo_id, _request(s, path)) for photo_id, path in rows]
    s.commit()
    return queued


def is_current(s: Session, photo_path: str, request_id: UUID) -> bool:
    return (
        s.scalar(select(D.photo_path).where(D.photo_path == photo_path, D.request_id == request_id))
        is not None
    )


def _finish(s: Session, photo_path: str, request_id: UUID, **values: Any) -> bool:
    result = s.execute(
        update(D)
        .where(D.photo_path == photo_path, D.request_id == request_id)
        .values(request_id=None, **values)
    )
    s.commit()
    return cast(CursorResult[Any], result).rowcount == 1


def complete(
    s: Session, photo_path: str, request_id: UUID, d: Description, vision_model: str
) -> bool:
    """Store the awaited result; False when it is no longer awaited."""
    return _finish(
        s, photo_path, request_id, status="done", make=d.make, model=d.model,
        confidence=d.confidence, caption=d.caption, vision_model=vision_model, edited=False,
        error=None,
    )  # fmt: skip


def fail(s: Session, photo_path: str, request_id: UUID, error: str) -> bool:
    """Record why the awaited result will not come; an older text stays usable."""
    status = case((D.caption.is_not(None), "done"), else_="error")
    return _finish(s, photo_path, request_id, status=status, error=error)


def edit(
    s: Session, photo_path: str, make: str | None, model: str | None, caption: str
) -> DescriptionRow:
    """The user's own text. It cancels any result still on its way."""
    values = {
        "status": "done", "request_id": None, "make": make, "model": model, "caption": caption,
        "edited": True, "error": None,
    }  # fmt: skip
    stmt = insert(D).values(photo_path=photo_path, **values)
    s.execute(
        stmt.on_conflict_do_update(
            index_elements=[D.photo_path], set_={**values, "updated_at": func.now()}
        )
    )
    s.commit()
    row = get(s, photo_path)
    assert row is not None
    return row


def cancel(s: Session, photo_paths: list[str]) -> int:
    """Stop awaiting results: rows with an older text go back to it, the others disappear."""
    waiting = (D.photo_path.in_(photo_paths), D.status == "pending")
    kept = s.execute(
        update(D).where(*waiting, D.caption.is_not(None)).values(status="done", request_id=None)
    )
    # Never a row with a text: it may have become pending since the statement above.
    gone = s.execute(delete(D).where(*waiting, D.caption.is_(None)))
    s.commit()
    return cast(CursorResult[Any], kept).rowcount + cast(CursorResult[Any], gone).rowcount


def stop(s: Session, job_id: UUID) -> int:
    paths = s.scalars(select(Photo.photo_path).where(Photo.job_id == job_id)).all()
    return cancel(s, list(paths))


def expire(s: Session, job_id: UUID, older_than: timedelta) -> int:
    """End requests whose message is gone (a flushed queue, a crash between commit and send)."""
    paths = select(Photo.photo_path).where(Photo.job_id == job_id)
    result = s.execute(
        update(D)
        .where(
            D.photo_path.in_(paths),
            D.status == "pending",
            D.updated_at < func.now() - older_than,
        )
        .values(
            status=case((D.caption.is_not(None), "done"), else_="error"),
            request_id=None,
            error="the request was lost, try again",
        )
        .execution_options(synchronize_session=False)
    )
    s.commit()
    return cast(CursorResult[Any], result).rowcount


def for_job(s: Session, job_id: UUID) -> list[tuple[UUID, DescriptionRow]]:
    rows = s.execute(
        select(Photo.id, D)
        .join(D, D.photo_path == Photo.photo_path)
        .where(Photo.job_id == job_id)
        .order_by(Photo.rel_path)
    )
    return [(photo_id, row) for photo_id, row in rows]
