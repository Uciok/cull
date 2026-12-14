from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from cull import descriptions as ds
from cull.config import Config
from cull.db import DescriptionRow, Job, Override, Photo
from cull.jobs import create_job, register_photos
from cull.vision import Description

CAR = Description("Porsche", "911", "high", "Porsche o zmierzchu.")
A = "W/a.ARW"


def _job(
    sessions: sessionmaker[Session], tmp_path: Path, photos: dict[str, str | None]
) -> tuple[UUID, dict[str, UUID]]:
    root = tmp_path / "W"
    with sessions() as s:
        job_id = create_job(s, "W", Config())
        register_photos(s, job_id, root, [root / n for n in photos], {})
        rows = s.execute(select(Photo.rel_path, Photo.id).where(Photo.job_id == job_id))
        ids = {name: photo_id for name, photo_id in rows}
        for name, label in photos.items():
            s.execute(
                update(Photo)
                .where(Photo.id == ids[name])
                .values(status="done" if label else "error", label=label, preview_key="k")
            )
        s.execute(update(Job).where(Job.id == job_id).values(status="done"))
        s.commit()
    return job_id, ids


def _override(s: Session, name: str, label: str) -> None:
    s.add(Override(photo_path=f"W/{name}", label=label))
    s.commit()


def test_request_then_complete(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        rid = ds.request(s, A)
        row = ds.get(s, A)
        assert row is not None and (row.status, row.caption) == ("pending", None)
        assert ds.complete(s, A, rid, CAR, "eye:4b") is True
    with sessions() as s:
        row = ds.get(s, A)
        assert row is not None
        assert (row.status, row.make, row.model, row.confidence) == (
            "done",
            "Porsche",
            "911",
            "high",
        )
        assert (row.caption, row.vision_model, row.edited) == (CAR.caption, "eye:4b", False)


@pytest.mark.parametrize("event", ["edit", "stop", "newer"])
def test_late_result_is_dropped(
    sessions: sessionmaker[Session], tmp_path: Path, event: str
) -> None:
    job_id, _ = _job(sessions, tmp_path, {"a.ARW": "keep"})
    with sessions() as s:
        old = ds.request(s, A)
        if event == "edit":
            ds.edit(s, A, "Fiat", "126p", "Mój tekst")
        elif event == "stop":
            assert ds.stop(s, job_id) == 1
        else:
            ds.request(s, A)
        assert ds.is_current(s, A, old) is False
        assert ds.complete(s, A, old, CAR, "eye:4b") is False
        assert ds.fail(s, A, old, "boom") is False
        row = ds.get(s, A)
    if event == "edit":
        assert row is not None and (row.make, row.caption, row.edited) == (
            "Fiat",
            "Mój tekst",
            True,
        )
    elif event == "stop":
        assert row is None
    else:
        assert row is not None and (row.status, row.caption) == ("pending", None)


def test_regeneration_keeps_the_old_text_until_it_succeeds(
    sessions: sessionmaker[Session],
) -> None:
    with sessions() as s:
        ds.complete(s, A, ds.request(s, A), CAR, "eye:4b")
        rid = ds.request(s, A)
        row = ds.get(s, A)
        assert row is not None and (row.status, row.caption) == ("pending", CAR.caption)
        assert ds.fail(s, A, rid, "Ollama is not running") is True
        row = ds.get(s, A)
        assert row is not None
        assert (row.status, row.caption, row.error) == (
            "done",
            CAR.caption,
            "Ollama is not running",
        )


def test_first_failure_is_an_error(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        ds.fail(s, A, ds.request(s, A), "Ollama is not running")
        row = ds.get(s, A)
        assert row is not None and (row.status, row.error) == ("error", "Ollama is not running")
        ds.complete(s, A, ds.request(s, A), CAR, "eye:4b")
        row = ds.get(s, A)
        assert row is not None and (row.status, row.error) == ("done", None)


def test_new_result_after_an_edit_is_not_marked_edited(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        ds.edit(s, A, None, None, "Mój tekst")
        ds.complete(s, A, ds.request(s, A), CAR, "eye:4b")
        row = ds.get(s, A)
        assert row is not None and (row.edited, row.caption) == (False, CAR.caption)


def test_request_keeps_chooses_effective_keeps_without_a_description(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    names: dict[str, str | None] = {
        "auto.ARW": "keep", "rescued.ARW": "reject", "dropped.ARW": "keep", "done.ARW": "keep",
        "busy.ARW": "keep", "failed.ARW": "keep", "maybe.ARW": "maybe",
    }  # fmt: skip
    job_id, ids = _job(sessions, tmp_path, names)
    with sessions() as s:
        _override(s, "rescued.ARW", "keep")
        _override(s, "dropped.ARW", "reject")
        ds.complete(s, "W/done.ARW", ds.request(s, "W/done.ARW"), CAR, "eye:4b")
        ds.request(s, "W/busy.ARW")
        ds.fail(s, "W/failed.ARW", ds.request(s, "W/failed.ARW"), "x")
        queued = ds.request_keeps(s, job_id)
    assert {pid for pid, _ in queued} == {ids["auto.ARW"], ids["rescued.ARW"], ids["failed.ARW"]}
    with sessions() as s:
        for pid, rid in queued:
            path = next(f"W/{n}" for n, i in ids.items() if i == pid)
            assert ds.is_current(s, path, rid)


def test_request_keeps_skips_photos_without_a_preview(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, ids = _job(sessions, tmp_path, {"a.ARW": "keep"})
    with sessions() as s:
        s.execute(update(Photo).where(Photo.id == ids["a.ARW"]).values(preview_key=None))
        s.commit()
        assert ds.request_keeps(s, job_id) == []


def test_stop_only_touches_this_job_and_keeps_old_text(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, _ = _job(sessions, tmp_path, {"a.ARW": "keep", "b.ARW": "keep"})
    with sessions() as s:
        ds.complete(s, A, ds.request(s, A), CAR, "eye:4b")
        ds.request(s, A)
        ds.request(s, "W/b.ARW")
        ds.request(s, "Other/c.ARW")
        assert ds.stop(s, job_id) == 2
        a, b, c = ds.get(s, A), ds.get(s, "W/b.ARW"), ds.get(s, "Other/c.ARW")
    assert a is not None and (a.status, a.caption) == ("done", CAR.caption)
    assert b is None
    assert c is not None and c.status == "pending"


def test_survives_a_new_job_of_the_same_folder(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _job(sessions, tmp_path, {"a.ARW": "keep"})
    with sessions() as s:
        ds.complete(s, A, ds.request(s, A), CAR, "eye:4b")
    second, ids = _job(sessions, tmp_path, {"a.ARW": "keep", "b.ARW": "keep"})
    with sessions() as s:
        ((pid, row),) = ds.for_job(s, second)
    assert pid == ids["a.ARW"] and row.caption == CAR.caption


def test_unknown_request_is_not_current(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        assert ds.is_current(s, "nope", uuid4()) is False


def test_stop_never_deletes_a_text_that_became_pending_meanwhile(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A regenerate that commits between stop's two statements must not cost the text."""
    with sessions() as s:
        ds.edit(s, A, None, None, "MÓJ TEKST")
    with sessions() as s, sessions() as other:
        execute = s.execute
        calls = 0

        def interleaved(*args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            result = execute(*args, **kwargs)
            calls += 1
            if calls == 1:
                ds.request(other, A)
            return result

        monkeypatch.setattr(s, "execute", interleaved)
        ds.cancel(s, [A])
    with sessions() as s:
        row = ds.get(s, A)
    assert row is not None and row.caption == "MÓJ TEKST"


def test_lost_requests_expire(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, {"a.ARW": "keep", "b.ARW": "keep"})
    with sessions() as s:
        ds.request(s, A)
        ds.request(s, "W/b.ARW")
        s.execute(
            update(DescriptionRow)
            .where(DescriptionRow.photo_path == A)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )
        s.commit()
        assert ds.expire(s, job_id, timedelta(minutes=30)) == 1
        a, b = ds.get(s, A), ds.get(s, "W/b.ARW")
    assert a is not None and a.status == "error" and "lost" in (a.error or "")
    assert b is not None and b.status == "pending"
