from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from cull import descriptions as ds
from cull.api.app import create_app
from cull.config import Config
from cull.db import DescriptionRow, Job, Override, Photo
from cull.deps import Deps
from cull.jobs import create_job, register_photos
from cull.settings import load_settings
from cull.storage import MemoryStorage
from cull.vision import Description, VisionUnavailable
from cull.worker import vision

# The api only answers local host names (DNS rebinding); TestClient says "testserver".
LocalClient = partial(TestClient, base_url="http://127.0.0.1")

CAR = Description("Porsche", "911", "high", "Porsche o zmierzchu.")


class Ollama:
    def __init__(self) -> None:
        self.problem: str | None = None
        self.checks = 0

    def check(self) -> None:
        self.checks += 1
        if self.problem:
            raise VisionUnavailable(self.problem)


@dataclass
class Env:
    client: TestClient
    sessions: sessionmaker[Session]
    ollama: Ollama
    deps: Deps
    job: UUID
    photos: dict[str, UUID]


def _queued() -> list[tuple[Any, ...]]:
    import dramatiq

    q = vision.broker.queues["vision"]  # type: ignore[attr-defined]
    return [dramatiq.Message.decode(m).args for m in list(q.queue)]


@pytest.fixture
def env(sessions: sessionmaker[Session], tmp_path: Path) -> Iterator[Env]:
    vision.broker.flush_all()
    ollama = Ollama()
    settings = load_settings({"CULL_DATABASE_URL": "x", "CULL_VISION_MODEL": "eye:4b"})
    deps = Deps(
        settings, sessions, MemoryStorage(), lambda: None, lambda: True, vision_check=ollama.check
    )
    root = tmp_path / "W"
    with sessions() as s:
        job = create_job(s, "W", Config())
        register_photos(s, job, root, [root / n for n in ("a.ARW", "b.ARW", "c.ARW")], {})
        s.execute(update(Photo).values(status="done", label="keep", preview_key="p"))
        s.execute(update(Photo).where(Photo.rel_path == "c.ARW").values(label="reject"))
        s.execute(update(Job).values(status="done"))
        s.commit()
        photos = {name: pid for name, pid in s.execute(select(Photo.rel_path, Photo.id))}
    with LocalClient(create_app(deps, Config())) as client:
        yield Env(client, sessions, ollama, deps, job, photos)
    vision.broker.flush_all()


def _finish(env: Env, name: str) -> None:
    with env.sessions() as s:
        row = ds.get(s, f"W/{name}")
        assert row is not None and row.request_id is not None
        ds.complete(s, f"W/{name}", row.request_id, CAR, "eye:4b")


def test_status(env: Env) -> None:
    assert env.client.get("/vision").json() == {
        "available": True, "model": "eye:4b", "reason": None,
    }  # fmt: skip
    env.client.get("/vision")
    assert env.ollama.checks == 1  # remembered for a few seconds


def test_status_when_off(env: Env) -> None:
    deps = replace(env.deps, settings=replace(env.deps.settings, vision_model=None))
    with LocalClient(create_app(deps, Config())) as client:
        body = client.get("/vision").json()
        assert body["available"] is False and "turned off" in body["reason"]
        assert client.post(f"/photos/{env.photos['a.ARW']}/description").status_code == 409
    assert env.ollama.checks == 0 and _queued() == []


def test_describe_one(env: Env) -> None:
    pid = env.photos["c.ARW"]  # any photo, not only a kept one
    r = env.client.post(f"/photos/{pid}/description")
    assert r.status_code == 202 and r.json()["status"] == "pending"
    ((photo_id, request_id),) = _queued()
    assert photo_id == str(pid)
    with env.sessions() as s:
        assert ds.is_current(s, "W/c.ARW", UUID(request_id))


def test_describe_one_errors(env: Env) -> None:
    assert env.client.post(f"/photos/{uuid4()}/description").status_code == 404
    with env.sessions() as s:
        s.execute(update(Photo).where(Photo.rel_path == "a.ARW").values(preview_key=None))
        s.commit()
    assert env.client.post(f"/photos/{env.photos['a.ARW']}/description").status_code == 409
    assert _queued() == []


def test_batch_list_and_stop(env: Env) -> None:
    url = f"/jobs/{env.job}/descriptions"
    assert env.client.post(url).json() == {"queued": 2}
    assert env.client.post(url).json() == {"queued": 0}  # already waiting
    assert {a[0] for a in _queued()} == {str(env.photos["a.ARW"]), str(env.photos["b.ARW"])}
    _finish(env, "a.ARW")
    listed = {d["photo_id"]: d for d in env.client.get(url).json()}
    assert listed[str(env.photos["a.ARW"])]["make"] == "Porsche"
    assert listed[str(env.photos["b.ARW"])]["status"] == "pending"
    assert env.client.delete(url).json() == {"stopped": 1}
    assert [d["photo_id"] for d in env.client.get(url).json()] == [str(env.photos["a.ARW"])]


def test_batch_of_an_unknown_job(env: Env) -> None:
    url = f"/jobs/{uuid4()}/descriptions"
    assert [env.client.request(m, url).status_code for m in ("GET", "POST", "DELETE")] == [404] * 3


def test_edit(env: Env) -> None:
    url = f"/photos/{env.photos['a.ARW']}/description"
    body = {"make": " Fiat ", "model": "", "caption": " Mój tekst "}
    r = env.client.patch(url, json=body).json()
    assert (r["make"], r["model"], r["caption"], r["edited"]) == ("Fiat", None, "Mój tekst", True)
    assert env.client.patch(url, json={**body, "caption": "  "}).status_code == 422
    assert env.client.patch(url, json={**body, "caption": "x" * 2201}).status_code == 422


def test_unavailable_vision_queues_nothing(env: Env) -> None:
    env.ollama.problem = "Ollama is not running"
    for url in (f"/photos/{env.photos['a.ARW']}/description", f"/jobs/{env.job}/descriptions"):
        r = env.client.post(url)
        assert (r.status_code, r.json()["detail"]) == (409, "Ollama is not running")
    assert _queued() == [] and env.client.get(f"/jobs/{env.job}/descriptions").json() == []


@pytest.mark.parametrize("batch", [False, True])
def test_queue_failure_leaves_nothing_pending(
    env: Env, monkeypatch: pytest.MonkeyPatch, batch: bool
) -> None:
    def broken(*args: object) -> None:
        raise ConnectionError("redis down")

    monkeypatch.setattr(vision.describe_photo, "send", broken)
    url = f"/jobs/{env.job}/descriptions"
    r = env.client.post(url if batch else f"/photos/{env.photos['a.ARW']}/description")
    assert r.status_code == 503
    assert env.client.get(url).json() == []


def test_descriptions_never_change_decisions(env: Env) -> None:
    def state() -> Any:
        with env.sessions() as s:
            photos = s.execute(select(Photo.rel_path, Photo.label).order_by(Photo.rel_path)).all()
            overrides = s.execute(select(Override.photo_path, Override.label)).all()
            return photos, overrides, s.execute(select(Job.status, Job.reviewed_at)).all()

    before = state()
    env.client.post(f"/jobs/{env.job}/descriptions")
    _finish(env, "a.ARW")
    env.client.patch(
        f"/photos/{env.photos['a.ARW']}/description",
        json={"make": None, "model": None, "caption": "x"},
    )
    env.client.delete(f"/jobs/{env.job}/descriptions")
    assert state() == before


def test_lost_requests_end_as_errors_only_when_the_queue_is_empty(env: Env) -> None:
    lengths = {"vision": 1, "vision.DQ": 0}
    deps = replace(env.deps, queue_lengths=lambda: lengths)
    url = f"/jobs/{env.job}/descriptions"
    with LocalClient(create_app(deps, Config())) as client:
        client.post(f"/photos/{env.photos['a.ARW']}/description")
        with env.sessions() as s:
            s.execute(
                update(DescriptionRow).values(updated_at=datetime.now(UTC) - timedelta(hours=1))
            )
            s.commit()
        assert client.get(url).json()[0]["status"] == "pending"  # still waiting in the queue
        lengths["vision"] = 0
        assert client.get(url).json()[0]["status"] == "error"


def test_redis_down_does_not_break_the_list(env: Env) -> None:
    def down() -> dict[str, int]:
        raise ConnectionError("redis down")

    with LocalClient(create_app(replace(env.deps, queue_lengths=down), Config())) as client:
        assert client.get(f"/jobs/{env.job}/descriptions").status_code == 200
