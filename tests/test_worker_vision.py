"""The describe_photo actor on the StubBroker, with a fake model client and a real Postgres."""

import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import cv2
import dramatiq
import numpy as np
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from cull import descriptions as ds
from cull.config import Config
from cull.db import DescriptionRow, Photo
from cull.jobs import create_job, register_photos
from cull.storage import MemoryStorage, render_jpeg
from cull.vision import Description, VisionBadAnswer, VisionUnavailable
from cull.worker import vision

CAR = Description("Porsche", "911", "high", "Porsche o zmierzchu.")
PATH = "W/a.ARW"


class FakeClient:
    model = "eye:4b"

    def __init__(self, *results: Description | Exception) -> None:
        self.results = list(results)
        self.seen: list[bytes] = []

    def describe(self, jpeg: bytes) -> Description:
        self.seen.append(jpeg)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def worker() -> Iterator[None]:
    vision.broker.flush_all()
    w = dramatiq.Worker(vision.broker, worker_threads=1, worker_timeout=50)
    w.start()
    yield
    w.stop()
    vision.broker.flush_all()


def _photo(sessions: sessionmaker[Session], tmp_path: Path, storage: MemoryStorage) -> UUID:
    storage.put("p", render_jpeg(np.full((1067, 1600, 3), 90, np.uint8), 1600))
    with sessions() as s:
        job_id = create_job(s, "W", Config())
        (pid,) = register_photos(s, job_id, tmp_path / "W", [tmp_path / "W" / "a.ARW"], {})
        s.execute(update(Photo).values(status="done", label="keep", preview_key="p"))
        s.commit()
    return pid


def _run(
    sessions: sessionmaker[Session], tmp_path: Path, client: FakeClient,
    storage: MemoryStorage | None = None, *, stale: bool = False,
) -> DescriptionRow:  # fmt: skip
    store = storage if storage is not None else MemoryStorage()
    pid = _photo(sessions, tmp_path, store)
    vision.configure(vision.VisionDeps(sessions, store, client))
    with sessions() as s:
        rid = ds.request(s, PATH)
    vision.describe_photo.send(str(pid), str(uuid4() if stale else rid))
    deadline = time.monotonic() + (1.5 if stale else 20)
    while time.monotonic() < deadline:
        with sessions() as s:
            row = ds.get(s, PATH)
        assert row is not None
        if row.status != "pending":
            break
        time.sleep(0.05)
    return row


def test_describes_from_the_preview(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    client = FakeClient(CAR)
    row = _run(sessions, tmp_path, client)
    assert (row.status, row.make, row.caption) == ("done", "Porsche", CAR.caption)
    assert row.vision_model == "eye:4b"
    img = cv2.imdecode(np.frombuffer(client.seen[0], np.uint8), cv2.IMREAD_COLOR)
    assert img is not None and max(img.shape[:2]) == 1024


def test_stale_request_never_calls_the_model(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    client = FakeClient(CAR)
    row = _run(sessions, tmp_path, client, stale=True)
    assert client.seen == [] and row.status == "pending"


def test_unavailable_ollama_becomes_an_error(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    client = FakeClient(VisionUnavailable("Ollama is not running"))
    row = _run(sessions, tmp_path, client)
    assert (row.status, row.error) == ("error", "Ollama is not running")
    assert len(client.seen) == 1


def test_bad_answer_is_retried_once(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    assert _run(sessions, tmp_path, FakeClient(VisionBadAnswer("x"), CAR)).status == "done"


def test_second_bad_answer_is_an_error(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    client = FakeClient(VisionBadAnswer("x"), VisionBadAnswer("odd format"))
    row = _run(sessions, tmp_path, client)
    assert (row.status, row.error) == ("error", "odd format") and len(client.seen) == 2


def test_infrastructure_failure_ends_as_an_error(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    class Down(MemoryStorage):
        def get(self, key: str) -> bytes:
            raise ConnectionError("seaweedfs unreachable")

    row = _run(sessions, tmp_path, FakeClient(CAR), Down())
    assert row.status == "error" and "unreachable" in (row.error or "")


def test_labels_are_untouched(
    sessions: sessionmaker[Session], tmp_path: Path, worker: None
) -> None:
    _run(sessions, tmp_path, FakeClient(CAR))
    with sessions() as s:
        photo = s.scalars(select(Photo)).one()
    assert (photo.label, photo.reasons) == ("keep", [])


def _python(code: str) -> str:
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.strip()


def test_analysis_worker_does_not_consume_vision() -> None:
    out = _python(
        "from cull.worker import actors; print(sorted(actors.broker.get_declared_queues()))"
    )
    assert out == "['default', 'default.DQ']"


def test_vision_worker_consumes_only_vision_and_is_light() -> None:
    out = _python(
        "import sys\nfrom cull.worker import vision\n"
        "print(sorted(vision.broker.get_declared_queues()))\n"
        "print([m for m in ('mediapipe', 'prometheus_client', 'rawpy') if m in sys.modules])"
    )
    assert out.splitlines() == ["['vision', 'vision.DQ']", "[]"]
