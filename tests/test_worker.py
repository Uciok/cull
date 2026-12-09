"""Actors end to end on Dramatiq's in-memory StubBroker, a real Postgres and memory storage."""

import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import cv2
import dramatiq
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from cull.config import Config
from cull.db import Job, Photo
from cull.deps import Deps
from cull.exif import ExifInfo
from cull.jobs import create_job
from cull.pipeline import run
from cull.settings import load_settings
from cull.storage import MemoryStorage
from cull.worker import actors

FOLDER = "Wesele Łukasz"
T0 = datetime(2026, 5, 1, 12)


class BrokenStorage(MemoryStorage):
    def put(self, key: str, data: bytes) -> None:
        raise ConnectionError("seaweedfs unreachable")


@pytest.fixture
def worker() -> Iterator[dramatiq.Worker]:
    broker = actors.broker
    broker.flush_all()
    w = dramatiq.Worker(broker, worker_threads=1, worker_timeout=50)
    w.start()
    yield w
    w.stop()
    broker.flush_all()


def _setup(
    sessions: sessionmaker[Session], root: Path, monkeypatch: pytest.MonkeyPatch, storage: Any
) -> None:
    settings = load_settings({"CULL_DATABASE_URL": "unused", "CULL_PHOTOS_ROOT": str(root)})
    actors.configure(Deps(settings, sessions, storage, lambda: None, lambda: True))

    def fake_exif(paths: list[Path]) -> dict[Path, ExifInfo]:
        return {p: ExifInfo(T0 + timedelta(seconds=i), 1) for i, p in enumerate(sorted(paths))}

    monkeypatch.setattr(actors, "read_exif", fake_exif)


def _run_job(sessions: sessionmaker[Session]) -> Job:
    with sessions() as s:
        job_id = create_job(s, FOLDER, Config())
    actors.prepare_job.send(str(job_id))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        with sessions() as s:
            job = s.get(Job, job_id)
            assert job is not None
            if job.status in {"done", "failed"}:
                return job
        time.sleep(0.1)
    raise AssertionError(f"job stuck in {job.status}")


def _photos(sessions: sessionmaker[Session], job: Job) -> dict[str, Photo]:
    with sessions() as s:
        return {p.rel_path: p for p in s.scalars(select(Photo).where(Photo.job_id == job.id))}


def test_job_runs_to_done_like_cli(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray, blurry_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "DSC 1.jpg"), scene_img)
    cv2.imwrite(str(folder / "DSC 2.jpg"), cv2.GaussianBlur(scene_img, (0, 0), 1.0))
    cv2.imwrite(str(folder / "DSC 3.jpg"), blurry_img)
    storage = MemoryStorage()
    _setup(sessions, tmp_path, monkeypatch, storage)

    job = _run_job(sessions)

    files = sorted(folder.iterdir())
    exif = actors.read_exif(files)
    expected = {r.path.name: r.decision for r in run(folder, files, exif, Config(), None)}
    photos = _photos(sessions, job)
    assert job.status == "done" and job.done == job.total == 3
    assert {k: (p.label, tuple(p.reasons)) for k, p in photos.items()} == {
        k: (d.label.value, d.reasons) for k, d in expected.items()
    }
    for p in photos.values():
        assert p.thumb_key in storage.objects and p.preview_key in storage.objects


def test_corrupt_file_is_maybe_with_error(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "good.jpg"), scene_img)
    (folder / "bad.jpg").write_bytes(b"garbage")
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())

    job = _run_job(sessions)

    bad = _photos(sessions, job)["bad.jpg"]
    assert job.status == "done"
    assert (bad.status, bad.label) == ("error", "maybe")
    assert bad.reasons[0].startswith("error: ")


def test_all_files_corrupt_job_still_done(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    for i in range(3):
        (folder / f"bad{i}.jpg").write_bytes(b"garbage")
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())

    job = _run_job(sessions)

    assert job.status == "done" and job.done == 3
    assert {p.label for p in _photos(sessions, job).values()} == {"maybe"}


def test_storage_down_exhausts_retries_then_counts(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), scene_img)
    _setup(sessions, tmp_path, monkeypatch, BrokenStorage())

    job = _run_job(sessions)

    photo = _photos(sessions, job)["a.jpg"]
    assert job.status == "done"
    assert (photo.status, photo.label) == ("error", "maybe")
    assert "seaweedfs unreachable" in (photo.error or "")


def test_missing_folder_fails_job(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker,
) -> None:  # fmt: skip
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())  # FOLDER never created

    job = _run_job(sessions)

    assert job.status == "failed" and job.error
