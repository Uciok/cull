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


class FlakyStorage(MemoryStorage):
    """Fails the first put only, like a brief SeaweedFS restart."""

    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    def put(self, key: str, data: bytes) -> None:
        if not self.failed:
            self.failed = True
            raise ConnectionError("seaweedfs restarting")
        super().put(key, data)


def test_transient_storage_error_is_retried_not_recorded(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), scene_img)
    _setup(sessions, tmp_path, monkeypatch, FlakyStorage())

    job = _run_job(sessions)
    time.sleep(0.5)  # let any stray failure callback land before checking

    photo = _photos(sessions, job)["a.jpg"]
    assert (photo.status, photo.label, photo.error) == ("done", "keep", None)


def test_transient_prepare_error_does_not_fail_job(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), scene_img)
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())
    real = actors.read_exif
    calls = {"n": 0}

    def flaky_exif(paths: list[Path]) -> dict[Path, ExifInfo]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("exiftool hiccup")
        return real(paths)

    monkeypatch.setattr(actors, "read_exif", flaky_exif)

    job = _run_job(sessions)
    time.sleep(0.5)

    with sessions() as s:
        final = s.get(Job, job.id)
    assert final is not None
    assert (final.status, final.error) == ("done", None)


def test_photo_that_keeps_killing_the_worker_is_recorded_as_error(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    """A segfault/OOM is not an exception: the broker just redelivers. Count deliveries instead."""
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), scene_img)
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())
    with sessions() as s:
        job_id = create_job(s, FOLDER, Config())
        from cull.jobs import register_photos

        (pid,) = register_photos(s, job_id, folder, [folder / "a.jpg"], {})
        photo = s.get(Photo, pid)
        assert photo is not None
        photo.attempts = actors.MAX_DELIVERIES  # three earlier deliveries died mid-analysis
        s.commit()

    actors.analyze_photo.send(str(pid))
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with sessions() as s:
            job = s.get(Job, job_id)
            assert job is not None
            if job.status == "done":
                break
        time.sleep(0.1)

    p = _photos(sessions, job)["a.jpg"]
    assert (p.status, p.label) == ("error", "maybe")
    assert "crashed" in (p.error or "")


def _stage_count(name: str) -> float:
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value("cull_stage_seconds_count", {"stage": name}) or 0.0


def _outcome_count(outcome: str) -> float:
    from prometheus_client import REGISTRY

    sample = REGISTRY.get_sample_value("cull_photos_processed_total", {"outcome": outcome})
    return sample or 0.0


def test_worker_run_records_stages_and_outcomes(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "good.jpg"), scene_img)
    (folder / "bad.jpg").write_bytes(b"garbage")
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())
    before = {
        s: _stage_count(s) for s in ("preview", "analysis", "thumbnails", "storage", "record")
    }
    done, errors = _outcome_count("done"), _outcome_count("error")

    _run_job(sessions)

    after = {s: _stage_count(s) - before[s] for s in before}
    assert after == {"preview": 2, "analysis": 1, "thumbnails": 1, "storage": 1, "record": 2}
    assert (_outcome_count("done") - done, _outcome_count("error") - errors) == (1, 1)


def test_prepare_touches_job_after_scan_and_exif(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    worker: dramatiq.Worker, scene_img: np.ndarray,
) -> None:  # fmt: skip
    folder = tmp_path / FOLDER
    folder.mkdir()
    cv2.imwrite(str(folder / "a.jpg"), scene_img)
    _setup(sessions, tmp_path, monkeypatch, MemoryStorage())
    calls: list[object] = []
    real = actors.touch_job
    monkeypatch.setattr(actors, "touch_job", lambda s, j: (calls.append(j), real(s, j)))

    _run_job(sessions)

    assert len(calls) == 2
