import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from cull.config import Config
from cull.db import Job, Override
from cull.export import JobNotDone, export_job
from cull.jobs import PhotoOutcome, create_job, finalize_job_rows, record_photo, register_photos
from cull.models import Metrics

FOLDER = "Wesele"


def _job(
    sessions: sessionmaker[Session], root: Path, names: list[str], *,
    errors: tuple[str, ...] = (), finalize: bool = True, folder: str = FOLDER,
) -> tuple[UUID, dict[str, UUID]]:  # fmt: skip
    (root / folder).mkdir(parents=True, exist_ok=True)
    files = [root / folder / n for n in names]
    for f in files:  # the photos exist next to where their sidecars go
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
    with sessions() as s:
        job_id = create_job(s, folder, Config())
        ids = register_photos(s, job_id, root / folder, files, {})
        by_name = dict(zip(names, ids, strict=True))
        for name, pid in by_name.items():
            if name in errors:
                outcome = PhotoOutcome(None, None, "boom", None, None)
            else:
                outcome = PhotoOutcome(Metrics(80.0, 0.0, 0.0, 0, 0), None, None, None, None)
            record_photo(s, pid, outcome)
        if finalize:
            finalize_job_rows(s, job_id)
    return job_id, by_name


def _override(sessions: sessionmaker[Session], photo_path: str, label: str) -> None:
    with sessions() as s:
        s.add(Override(photo_path=photo_path, label=label))
        s.commit()


def test_export_writes_effective_labels(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg", "b.ARW"])
    _override(sessions, f"{FOLDER}/b.ARW", "reject")
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert sorted(result.written) == ["a.jpg", "b.ARW"]
    a = (tmp_path / FOLDER / "a.xmp").read_text()
    b = (tmp_path / FOLDER / "b.xmp").read_text()
    assert 'xmp:Label="Red"' in a and 'xmp:Rating="3"' in a
    assert "xmp:Label" not in b and 'xmp:Rating="1"' in b
    assert "<rdf:li>manual: reject</rdf:li>" in b and "<rdf:li>ok</rdf:li>" in b


def test_export_never_overwrites(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg", "b.jpg"])
    lightroom = tmp_path / FOLDER / "a.xmp"
    lightroom.write_bytes(b"LIGHTROOM")
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert result.skipped_exists == ["a.jpg"] and result.written == ["b.jpg"]
    assert lightroom.read_bytes() == b"LIGHTROOM"


def test_second_export_skips_own_files(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg", "b.jpg"])
    with sessions() as s:
        export_job(s, job_id, tmp_path)
        again = export_job(s, job_id, tmp_path)
    assert again.written == [] and sorted(again.skipped_exists) == ["a.jpg", "b.jpg"]


def test_errored_photo_skipped_unless_overridden(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, _ = _job(sessions, tmp_path, ["bad.jpg", "bad2.jpg"], errors=("bad.jpg", "bad2.jpg"))
    _override(sessions, f"{FOLDER}/bad2.jpg", "keep")
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert result.skipped_error == ["bad.jpg"] and result.written == ["bad2.jpg"]
    text = (tmp_path / FOLDER / "bad2.xmp").read_text()
    assert "<rdf:li>manual: keep</rdf:li>" in text and "error" not in text


def test_export_requires_done_job(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg"], finalize=False)
    with sessions() as s, pytest.raises(JobNotDone):
        export_job(s, job_id, tmp_path)


def test_export_nfd_folder_name(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    nfd = unicodedata.normalize("NFD", "Łódź ślub")
    job_id, _ = _job(sessions, tmp_path, ["ó.jpg"], folder=nfd)
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert result.written == ["ó.jpg"]
    assert (tmp_path / nfd / "ó.xmp").is_file()


def test_export_mirrors_subfolders(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["card1/a.ARW"])
    with sessions() as s:
        export_job(s, job_id, tmp_path)
    assert (tmp_path / FOLDER / "card1" / "a.xmp").is_file()


def test_unwritable_folder_is_reported_not_fatal(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, _ = _job(sessions, tmp_path, ["locked/a.jpg", "b.jpg"])
    locked = tmp_path / FOLDER / "locked"
    locked.mkdir(parents=True, exist_ok=True)
    locked.chmod(0o555)
    try:
        with sessions() as s:
            result = export_job(s, job_id, tmp_path)
    finally:
        locked.chmod(0o755)
    assert result.written == ["b.jpg"]
    assert [path for path, _ in result.failed] == ["locked/a.jpg"]
    assert "Permission denied" in result.failed[0][1]


def _reviewed_at(sessions: sessionmaker[Session], job_id: UUID) -> datetime | None:
    with sessions() as s:
        job = s.get(Job, job_id)
        assert job is not None
        return job.reviewed_at


def test_export_stamps_reviewed(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg"])
    with sessions() as s:
        export_job(s, job_id, tmp_path)
    assert _reviewed_at(sessions, job_id) is not None


def test_reexport_refreshes_reviewed(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg"])
    with sessions() as s:
        export_job(s, job_id, tmp_path)
        s.execute(
            update(Job).where(Job.id == job_id).values(reviewed_at=datetime(2020, 1, 1, tzinfo=UTC))
        )
        s.commit()
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)  # every .xmp exists now: nothing written
    assert result.skipped_exists == ["a.jpg"]
    stamp = _reviewed_at(sessions, job_id)
    assert stamp is not None and stamp.year > 2020


def test_failed_export_does_not_stamp(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    job_id, _ = _job(sessions, tmp_path, ["a.jpg"], finalize=False)
    with sessions() as s, pytest.raises(JobNotDone):
        export_job(s, job_id, tmp_path)
    assert _reviewed_at(sessions, job_id) is None


def test_export_never_creates_folders(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    """The folder was renamed in Finder after the analysis: nothing may appear in its place."""
    job_id, _ = _job(sessions, tmp_path, ["a.jpg", "sub/b.jpg"])
    (tmp_path / FOLDER).rename(tmp_path / "Renamed")
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert result.written == [] and [p for p, _ in result.failed] == ["a.jpg", "sub/b.jpg"]
    assert "no longer exists" in result.failed[0][1]
    assert not (tmp_path / FOLDER).exists()


def test_export_never_follows_a_folder_swapped_for_a_link(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    job_id, _ = _job(sessions, tmp_path, ["sub/b.jpg"])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / FOLDER / "sub" / "b.jpg").unlink()
    (tmp_path / FOLDER / "sub").rmdir()
    (tmp_path / FOLDER / "sub").symlink_to(elsewhere)
    with sessions() as s:
        result = export_job(s, job_id, tmp_path)
    assert result.written == [] and [p for p, _ in result.failed] == ["sub/b.jpg"]
    assert list(elsewhere.iterdir()) == []
