"""/metrics: HTTP metrics and application gauges computed from Postgres and Redis."""

import io
import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from cull.api.app import create_app
from cull.api.metrics import stuck_jobs
from cull.config import Config
from cull.db import Job, Override
from cull.deps import Deps
from cull.jobs import PhotoOutcome, create_job, finalize_job_rows, record_photo, register_photos
from cull.logs import configure_logging
from cull.models import Metrics
from cull.settings import load_settings
from cull.storage import MemoryStorage

# The api only answers local host names (DNS rebinding); TestClient says "testserver".
LocalClient = partial(TestClient, base_url="http://127.0.0.1")

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _deps(sessions: object, root: Path, queues: Callable[[], dict[str, int]]) -> Deps:
    settings = load_settings({"CULL_DATABASE_URL": "x", "CULL_PHOTOS_ROOT": str(root)})
    return Deps(settings, sessions, MemoryStorage(), lambda: None, lambda: True, queues)  # type: ignore[arg-type]


@pytest.fixture
def client(sessions: sessionmaker[Session], tmp_path: Path) -> Iterator[TestClient]:
    deps = _deps(sessions, tmp_path, lambda: {"default": 4, "default.DQ": 1})
    with LocalClient(create_app(deps, Config())) as c:
        yield c


def _job(
    sessions: sessionmaker[Session], root: Path, folder: str, sharp: list[float]
) -> list[UUID]:
    (root / folder).mkdir(exist_ok=True)
    files = [root / folder / f"p{i}.jpg" for i in range(len(sharp))]
    with sessions() as s:
        job_id = create_job(s, folder, Config())
        ids = register_photos(s, job_id, root / folder, files, {})
        for pid, value in zip(ids, sharp, strict=True):
            record_photo(s, pid, PhotoOutcome(Metrics(value, 0, 0, 0, 0), None, None, None, None))
        finalize_job_rows(s, job_id)
    return ids


def _value(text: str, name: str, **labels: str) -> float | None:
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z_:]+)(\{(.*)\})? (\S+)$", line)
        if not m or m.group(1) != name:
            continue
        got = dict(re.findall(r'(\w+)="([^"]*)"', m.group(3) or ""))
        if got == labels:
            return float(m.group(4))
    return None


@pytest.mark.parametrize(
    ("active", "minutes_ago", "expected"),
    [(2, 11, 2), (2, 9, 0), (0, 60, 0), (1, None, 1)],
)
def test_stuck_jobs(active: int, minutes_ago: int | None, expected: int) -> None:
    last = None if minutes_ago is None else NOW - timedelta(minutes=minutes_ago)
    assert stuck_jobs(active, last, NOW, timedelta(minutes=10)) == expected


def test_decisions_count_latest_finished_job_per_folder(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _job(sessions, tmp_path, "Wesele", [80.0, 80.0, 80.0])  # older run: 3 keep
    latest = _job(sessions, tmp_path, "Wesele", [80.0, 80.0, 2.0])  # 2 keep, 1 reject
    with sessions() as s:
        s.add(Override(photo_path="Wesele/p0.jpg", label="reject"))
        s.commit()
    del latest
    text = client.get("/metrics").text
    assert _value(text, "cull_photo_decisions", label="keep", source="auto") == 2
    assert _value(text, "cull_photo_decisions", label="reject", source="auto") == 1
    assert _value(text, "cull_photo_decisions", label="keep", source="effective") == 1
    assert _value(text, "cull_photo_decisions", label="reject", source="effective") == 2
    assert _value(text, "cull_corrections", from_label="keep", to_label="reject") == 1
    assert _value(text, "cull_overrides", label="reject") == 1


def test_override_matching_auto_is_not_a_correction(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _job(sessions, tmp_path, "A", [80.0])
    with sessions() as s:
        s.add(Override(photo_path="A/p0.jpg", label="keep"))
        s.commit()
    text = client.get("/metrics").text
    assert _value(text, "cull_overrides", label="keep") == 1
    assert "cull_corrections{" not in text


def test_jobs_by_status_and_stuck(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    with sessions() as s:
        job_id = create_job(s, "Q", Config())
        s.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(updated_at=datetime.now(UTC) - timedelta(minutes=11))
        )
        s.commit()
    text = client.get("/metrics").text
    assert _value(text, "cull_jobs", status="queued") == 1
    assert _value(text, "cull_jobs_stuck") == 1
    assert _value(text, "cull_queue_messages", queue="default") == 4
    assert _value(text, "cull_metrics_source_up", source="postgres") == 1


def test_redis_down_keeps_scrape_alive(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    def down() -> dict[str, int]:
        raise ConnectionError("redis down")

    with LocalClient(create_app(_deps(sessions, tmp_path, down), Config())) as c:
        r = c.get("/metrics")
    assert r.status_code == 200
    assert _value(r.text, "cull_metrics_source_up", source="redis") == 0
    assert _value(r.text, "cull_metrics_source_up", source="postgres") == 1


def test_postgres_down_keeps_scrape_alive(tmp_path: Path) -> None:
    def broken() -> Session:
        raise OperationalError("SELECT 1", {}, Exception("db down"))

    with LocalClient(create_app(_deps(broken, tmp_path, lambda: {}), Config())) as c:
        r = c.get("/metrics")
    assert r.status_code == 200
    assert _value(r.text, "cull_metrics_source_up", source="postgres") == 0
    assert _value(r.text, "cull_metrics_source_up", source="redis") == 1


def test_http_metrics_use_route_templates(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    (pid,) = _job(sessions, tmp_path, "B", [80.0])
    client.get(f"/photos/{pid}")
    client.get(f"/photos/{pid}")
    client.get("/metrics")
    text = client.get("/metrics").text
    route = "/photos/{photo_id}"
    assert _value(text, "cull_http_requests_total", method="GET", route=route, status="200") == 2
    assert f'route="/photos/{pid}"' not in text
    assert 'route="/metrics"' not in text


def test_access_log_is_json(client: TestClient) -> None:
    buf = io.StringIO()
    configure_logging("api", stream=buf)
    client.get("/jobs")
    lines = [json.loads(x) for x in buf.getvalue().splitlines()]
    access = [x for x in lines if x.get("event") == "request"]
    assert access and access[-1]["route"] == "/jobs" and access[-1]["status"] == 200
    assert isinstance(access[-1]["ms"], int | float)


def test_unhandled_errors_are_counted_as_500(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    app = create_app(_deps(sessions, tmp_path, lambda: {}), Config())

    @app.get("/boom/{item}")
    def boom(item: str) -> None:
        raise RuntimeError("kaboom")

    with LocalClient(app, raise_server_exceptions=False) as c:
        assert c.get("/boom/1").status_code == 500
        text = c.get("/metrics").text
    assert (
        _value(text, "cull_http_requests_total", method="GET", route="/boom/{item}", status="500")
        == 1
    )


def test_nested_folders_count_each_photo_once(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    (tmp_path / "2024" / "trip").mkdir(parents=True)
    files = [tmp_path / "2024" / "trip" / "a.jpg", tmp_path / "2024" / "b.jpg"]
    with sessions() as s:
        parent = create_job(s, "2024", Config())
        ids = register_photos(s, parent, tmp_path / "2024", files, {})
        for pid in ids:
            record_photo(s, pid, PhotoOutcome(Metrics(80, 0, 0, 0, 0), None, None, None, None))
        finalize_job_rows(s, parent)
    _job(sessions, tmp_path, "2024/trip", [2.0])  # same file as 2024/trip/a.jpg? no: p0.jpg
    text = client.get("/metrics").text
    total = sum(
        _value(text, "cull_photo_decisions", label=lb, source="auto") or 0
        for lb in ("keep", "maybe", "reject")
    )
    assert total == 3  # a.jpg and b.jpg from 2024, p0.jpg from 2024/trip


def test_nested_folder_reanalysis_replaces_the_parent_row(
    client: TestClient, sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    (tmp_path / "2024" / "trip").mkdir(parents=True)
    file = tmp_path / "2024" / "trip" / "p0.jpg"
    with sessions() as s:
        parent = create_job(s, "2024", Config())
        (pid,) = register_photos(s, parent, tmp_path / "2024", [file], {})
        record_photo(s, pid, PhotoOutcome(Metrics(80, 0, 0, 0, 0), None, None, None, None))
        finalize_job_rows(s, parent)
    _job(sessions, tmp_path, "2024/trip", [2.0])  # the same file, analysed again: reject
    text = client.get("/metrics").text
    assert _value(text, "cull_photo_decisions", label="keep", source="auto") == 0
    assert _value(text, "cull_photo_decisions", label="reject", source="auto") == 1
