from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from cull.config import Config
from cull.db import Job, Override, Photo
from cull.evaluation.report import Pair
from cull.evaluation.source import reviewed_pairs
from cull.jobs import create_job, register_photos
from cull.models import Label


def _job(
    sessions: sessionmaker[Session], tmp_path: Path, folder: str,
    photos: dict[str, str | None], *, reviewed: bool = True, created: int = 1,
) -> UUID:  # fmt: skip
    """A done job whose photos have the given auto labels (None = analysis error)."""
    root = tmp_path / folder
    files = [root / n for n in photos]
    with sessions() as s:
        job_id = create_job(s, folder, Config())
        register_photos(s, job_id, root, files, {})
        for name, label in photos.items():
            s.execute(
                update(Photo)
                .where(Photo.job_id == job_id, Photo.rel_path == name)
                .values(
                    status="error" if label is None else "done",
                    label=label,
                    reasons=[] if label is None else [f"{label} reason"],
                )
            )
        s.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status="done",
                created_at=datetime(2026, 1, created, tzinfo=UTC),
                reviewed_at=datetime(2026, 2, 1, tzinfo=UTC) if reviewed else None,
            )
        )
        s.commit()
    return job_id


def _override(sessions: sessionmaker[Session], photo_path: str, label: str) -> None:
    with sessions() as s:
        s.add(Override(photo_path=photo_path, label=label))
        s.commit()


def test_only_reviewed_jobs(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    _job(sessions, tmp_path, "W", {"a.ARW": "keep"}, reviewed=False)
    with sessions() as s:
        assert reviewed_pairs(s) == ([], 0, 0)


def test_truth_is_override_else_auto(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    _job(sessions, tmp_path, "W", {"a.ARW": "keep", "b.ARW": "reject", "c.ARW": "maybe"})
    _override(sessions, "W/b.ARW", "keep")
    _override(sessions, "W/c.ARW", "maybe")
    with sessions() as s:
        pairs, errors, folders = reviewed_pairs(s)
    assert pairs == [
        Pair("W/a.ARW", Label.KEEP, Label.KEEP, ("keep reason",)),
        Pair("W/b.ARW", Label.REJECT, Label.KEEP, ("reject reason",)),
        Pair("W/c.ARW", Label.MAYBE, Label.MAYBE, ("maybe reason",)),
    ]
    assert (errors, folders) == (0, 1)


def test_error_photo_counted_not_paired(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    _job(sessions, tmp_path, "W", {"a.ARW": "keep", "bad.ARW": None})
    _override(sessions, "W/bad.ARW", "keep")
    with sessions() as s:
        pairs, errors, _ = reviewed_pairs(s)
    assert [p.path for p in pairs] == ["W/a.ARW"]
    assert errors == 1


def test_latest_reviewed_job_wins(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    _job(sessions, tmp_path, "W", {"a.ARW": "keep"}, created=1)
    _job(sessions, tmp_path, "W", {"a.ARW": "reject"}, created=2)
    with sessions() as s:
        pairs, _, folders = reviewed_pairs(s)
    assert [(p.path, p.auto) for p in pairs] == [("W/a.ARW", Label.REJECT)]
    assert folders == 1
    _job(sessions, tmp_path, "W", {"a.ARW": "maybe"}, created=3, reviewed=False)
    with sessions() as s:
        pairs, _, _ = reviewed_pairs(s)
    assert [p.auto for p in pairs] == [Label.REJECT]


def test_folders_counts_reviewed_jobs_with_pairs(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _job(sessions, tmp_path, "W", {"a.ARW": "keep"})
    _job(sessions, tmp_path, "X", {"b.ARW": "keep"})
    with sessions() as s:
        _, _, folders = reviewed_pairs(s)
    assert folders == 2
