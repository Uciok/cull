from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from cull.config import Config
from cull.db import Job, Override, Photo
from cull.exif import ExifInfo
from cull.jobs import (
    PhotoOutcome,
    create_job,
    effective_label,
    finalize_job_rows,
    record_photo,
    register_photos,
)
from cull.models import Metrics

T0 = datetime(2026, 5, 1, 12)
OK = PhotoOutcome(Metrics(80.0, 0.0, 0.0, 0, 0), "ff00" * 4, None, "t", "p")


def _job_with_photos(
    sessions: sessionmaker[Session], tmp_path: Path, names: list[str]
) -> tuple[UUID, list[UUID]]:
    files = [tmp_path / n for n in names]
    exif = {f: ExifInfo(T0 + timedelta(seconds=i), 1) for i, f in enumerate(files)}
    with sessions() as s:
        job_id = create_job(s, "Wesele", Config())
        ids = register_photos(s, job_id, tmp_path, files, exif)
    return job_id, ids


def _job(sessions: sessionmaker[Session], job_id: UUID) -> Job:
    with sessions() as s:
        job = s.get(Job, job_id)
        assert job is not None
        return job


def test_create_job_snapshots_config(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        job_id = create_job(s, "Wesele", Config())
    job = _job(sessions, job_id)
    assert job.status == "queued"
    assert job.config["thresholds"]["sharpness_reject"] == 10.0


def test_register_sets_total_and_photo_paths(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, ids = _job_with_photos(sessions, tmp_path, ["a/DSC 1.ARW", "b.jpg"])
    job = _job(sessions, job_id)
    assert (job.status, job.total, len(ids)) == ("analyzing", 2, 2)
    with sessions() as s:
        paths = sorted(s.scalars(select(Photo.photo_path)))
    assert paths == ["Wesele/a/DSC 1.ARW", "Wesele/b.jpg"]


def test_register_is_idempotent(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, ids = _job_with_photos(sessions, tmp_path, ["a.jpg", "b.jpg"])
    files = [tmp_path / "a.jpg", tmp_path / "b.jpg"]
    with sessions() as s:
        record_photo(s, ids[0], OK)
        again = register_photos(s, job_id, tmp_path, files, {})
    assert again == [ids[1]]  # only rows still pending are re-enqueued
    assert _job(sessions, job_id).total == 2


def test_empty_folder_job_is_done(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, ids = _job_with_photos(sessions, tmp_path, [])
    job = _job(sessions, job_id)
    assert ids == [] and job.status == "done" and job.finished_at is not None


def test_last_record_triggers_finalize(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    _, ids = _job_with_photos(sessions, tmp_path, ["a.jpg", "b.jpg", "c.jpg"])
    with sessions() as s:
        assert [record_photo(s, i, OK) for i in ids] == [False, False, True]


def test_duplicate_record_counts_once(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, ids = _job_with_photos(sessions, tmp_path, ["a.jpg", "b.jpg"])
    with sessions() as s:
        assert record_photo(s, ids[0], OK) is False
        assert record_photo(s, ids[0], OK) is False
    assert _job(sessions, job_id).done == 1


def test_error_outcome_is_maybe_with_reason(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _, ids = _job_with_photos(sessions, tmp_path, ["a.jpg"])
    with sessions() as s:
        assert record_photo(s, ids[0], PhotoOutcome(None, None, "boom", None, None)) is True
        photo = s.get(Photo, ids[0])
    assert photo is not None
    assert (photo.status, photo.label, photo.reasons) == ("error", "maybe", ["error: boom"])


def test_finalize_matches_pipeline(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, ids = _job_with_photos(sessions, tmp_path, ["A1.jpg", "A2.jpg", "bad.jpg"])
    soft = PhotoOutcome(Metrics(60.0, 0.0, 0.0, 0, 0), "ff00" * 4, None, "t", "p")
    with sessions() as s:
        record_photo(s, ids[0], OK)
        record_photo(s, ids[1], soft)
        record_photo(s, ids[2], PhotoOutcome(None, None, "boom", None, None))
        finalize_job_rows(s, job_id)
        rows = {p.rel_path: p for p in s.scalars(select(Photo).where(Photo.job_id == job_id))}
    assert (rows["A1.jpg"].label, rows["A1.jpg"].reasons, rows["A1.jpg"].best_in_series) == (
        "keep", ["ok"], True,
    )  # fmt: skip
    assert rows["A2.jpg"].reasons == ["series: best is A1"]
    assert rows["A1.jpg"].series_id == rows["A2.jpg"].series_id == 1
    assert rows["bad.jpg"].reasons == ["error: boom"]
    job = _job(sessions, job_id)
    assert job.status == "done" and job.finished_at is not None


def test_effective_label_prefers_override() -> None:
    auto = Photo(label="keep", photo_path="a/x.jpg")
    pending = Photo(label=None, photo_path="a/x.jpg")
    o = Override(photo_path="a/x.jpg", label="reject")
    assert effective_label(auto, o) == "reject"
    assert effective_label(auto, None) == "keep"
    assert effective_label(pending, o) == "reject"
    assert effective_label(pending, None) is None


def test_touch_job_moves_updated_at(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from cull.db import Job as JobRow
    from cull.jobs import touch_job

    job_id, _ = _job_with_photos(sessions, tmp_path, ["a.jpg"])
    with sessions() as s:
        s.execute(
            update(JobRow)
            .where(JobRow.id == job_id)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )
        s.commit()
        touch_job(s, job_id)
    assert _job(sessions, job_id).updated_at > datetime.now(UTC) - timedelta(minutes=1)
