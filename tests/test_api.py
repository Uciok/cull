from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from cull.api.app import create_app
from cull.config import Config
from cull.deps import Deps
from cull.jobs import PhotoOutcome, create_job, finalize_job_rows, record_photo, register_photos
from cull.models import Metrics
from cull.settings import load_settings
from cull.storage import MemoryStorage
from cull.worker import actors

# The api only answers local host names (DNS rebinding); TestClient says "testserver".
LocalClient = partial(TestClient, base_url="http://127.0.0.1")

FOLDER = "Wesele Ania i Łukasz"


class Env:
    def __init__(self, client: TestClient, sessions: sessionmaker[Session], root: Path,
                 storage: MemoryStorage, deps: Deps) -> None:  # fmt: skip
        self.client, self.sessions, self.root, self.storage, self.deps = (
            client, sessions, root, storage, deps,
        )  # fmt: skip

    def job(self, names: list[str], sharpness: list[float] | None = None, finalize: bool = True,
            folder: str = FOLDER) -> tuple[UUID, list[UUID]]:  # fmt: skip
        """A job with photos already analysed (sharpness per photo), optionally finalized."""
        (self.root / folder).mkdir(exist_ok=True)
        files = [self.root / folder / n for n in names]
        with self.sessions() as s:
            job_id = create_job(s, folder, Config())
            ids = register_photos(s, job_id, self.root / folder, files, {})
            for pid, sharp in zip(ids, sharpness or [80.0] * len(ids), strict=True):
                metrics = Metrics(sharp, 0.0, 0.0, 0, 0)
                record_photo(s, pid, PhotoOutcome(metrics, None, None, f"t/{pid}", None))
            if finalize:
                finalize_job_rows(s, job_id)
        return job_id, ids


@pytest.fixture
def env(sessions: sessionmaker[Session], tmp_path: Path) -> Iterator[Env]:
    actors.broker.flush_all()
    storage = MemoryStorage()
    settings = load_settings(
        {
            "CULL_DATABASE_URL": "unused",
            "CULL_PHOTOS_ROOT": str(tmp_path),
            "CULL_EXPORT_ROOT": str(tmp_path),
        }
    )
    deps = Deps(settings, sessions, storage, lambda: None, lambda: True)
    with LocalClient(create_app(deps, Config())) as client:
        yield Env(client, sessions, tmp_path, storage, deps)
    actors.broker.flush_all()


@pytest.mark.parametrize("path", ["../x", "/etc", ""])
def test_post_job_rejects_escape(env: Env, path: str) -> None:
    assert env.client.post("/jobs", json={"path": path}).status_code == 400


def test_post_job_missing_folder(env: Env) -> None:
    assert env.client.post("/jobs", json={"path": "nope"}).status_code == 404


def test_post_job_accepts_unicode_folder(env: Env) -> None:
    (env.root / FOLDER).mkdir()
    r = env.client.post("/jobs", json={"path": FOLDER})
    assert r.status_code == 202
    job = env.client.get(f"/jobs/{r.json()['id']}").json()
    assert (job["status"], job["path"]) == ("queued", FOLDER)
    assert actors.broker.queues["default"].qsize() == 1  # prepare_job enqueued


def test_list_jobs_newest_first(env: Env) -> None:
    first, _ = env.job(["a.jpg"])
    second, _ = env.job(["b.jpg"])
    assert [j["id"] for j in env.client.get("/jobs").json()] == [str(second), str(first)]


def test_get_job_counts_effective_labels(env: Env) -> None:
    job_id, ids = env.job(["a.jpg", "b.jpg", "c.jpg"], [80.0, 80.0, 5.0])
    env.client.patch(f"/photos/{ids[0]}", json={"manual_label": "maybe"})
    counts = env.client.get(f"/jobs/{job_id}").json()["counts"]
    assert counts == {"keep": 1, "maybe": 1, "reject": 1}


def test_photos_filter_by_effective_label_and_paginate(env: Env) -> None:
    job_id, ids = env.job(["a.jpg", "b.jpg", "c.jpg"])
    env.client.patch(f"/photos/{ids[1]}", json={"manual_label": "reject"})
    keep = env.client.get("/photos", params={"job_id": str(job_id), "label": "keep"}).json()
    assert [p["rel_path"] for p in keep] == ["a.jpg", "c.jpg"]
    page = env.client.get("/photos", params={"job_id": str(job_id), "limit": 1, "offset": 1})
    assert [p["rel_path"] for p in page.json()] == ["b.jpg"]
    assert env.client.get("/photos", params={"limit": 501}).status_code == 422


def test_patch_sets_and_clears_override(env: Env) -> None:
    _, ids = env.job(["a.jpg"])
    r = env.client.patch(f"/photos/{ids[0]}", json={"manual_label": "reject"})
    assert (r.json()["label"], r.json()["auto_label"], r.json()["manual_label"]) == (
        "reject", "keep", "reject",
    )  # fmt: skip
    r = env.client.patch(f"/photos/{ids[0]}", json={"manual_label": None})
    assert (r.json()["label"], r.json()["manual_label"]) == ("keep", None)


def test_patch_during_analysis(env: Env) -> None:
    _, ids = env.job(["a.jpg"], finalize=False)
    assert env.client.get(f"/photos/{ids[0]}").json()["label"] is None
    r = env.client.patch(f"/photos/{ids[0]}", json={"manual_label": "keep"})
    assert (r.json()["label"], r.json()["auto_label"]) == ("keep", None)


def test_override_visible_in_second_job_of_same_folder(env: Env) -> None:
    _, first = env.job(["DSC 1.ARW"])
    env.client.patch(f"/photos/{first[0]}", json={"manual_label": "reject"})
    _, second = env.job(["DSC 1.ARW"])
    assert env.client.get(f"/photos/{second[0]}").json()["label"] == "reject"


def test_patch_rejects_unknown_label(env: Env) -> None:
    _, ids = env.job(["a.jpg"])
    assert env.client.patch(f"/photos/{ids[0]}", json={"manual_label": "great"}).status_code == 422


def test_unknown_photo_is_404(env: Env) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    assert env.client.get(f"/photos/{missing}").status_code == 404
    assert env.client.patch(f"/photos/{missing}", json={"manual_label": None}).status_code == 404


def test_thumbnail_bytes_and_404(env: Env) -> None:
    _, ids = env.job(["a.jpg"])
    env.storage.put(f"t/{ids[0]}", b"\xff\xd8jpeg")
    r = env.client.get(f"/photos/{ids[0]}/thumbnail")
    assert (r.status_code, r.headers["content-type"], r.content) == (
        200,
        "image/jpeg",
        b"\xff\xd8jpeg",
    )
    assert env.client.get(f"/photos/{ids[0]}/preview").status_code == 404  # never generated


def test_healthz(env: Env) -> None:
    assert env.client.get("/healthz").status_code == 200
    env.deps.redis_ping = lambda: False
    assert env.client.get("/healthz").status_code == 503


def test_override_survives_nfd_vs_nfc_folder_names(env: Env) -> None:
    import unicodedata

    nfc = "Łódź ślub"
    _, first = env.job(["ó.ARW"], folder=unicodedata.normalize("NFD", nfc))
    env.client.patch(f"/photos/{first[0]}", json={"manual_label": "reject"})
    _, second = env.job(["ó.ARW"], folder=nfc)
    assert env.client.get(f"/photos/{second[0]}").json()["label"] == "reject"


def _touch(p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")


def test_folders_lists_subfolders_with_recursive_counts(env: Env) -> None:
    _touch(env.root / "A" / "x.ARW")
    _touch(env.root / "A" / "x.JPG")  # RAW+JPG pair counts once
    _touch(env.root / "A" / "sub" / "y.jpg")
    _touch(env.root / ".hidden" / "z.jpg")
    (env.root / "B").mkdir()
    r = env.client.get("/folders").json()
    assert r == {
        "path": "",
        "folders": [
            {"name": "A", "path": "A", "photos": 2, "complete": True, "analysable": True},
            {"name": "B", "path": "B", "photos": 0, "complete": True, "analysable": True},
        ],
        "analysable": False,
    }


def test_folders_nested_and_validation(env: Env) -> None:
    _touch(env.root / "A" / "sub" / "y.jpg")
    r = env.client.get("/folders", params={"path": "A"}).json()
    assert r == {
        "path": "A",
        "folders": [
            {"name": "sub", "path": "A/sub", "photos": 1, "complete": True, "analysable": True}
        ],
        "analysable": True,
    }
    assert env.client.get("/folders", params={"path": "../x"}).status_code == 400
    assert env.client.get("/folders", params={"path": "nope"}).status_code == 404


def test_folder_list_has_a_time_budget(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """A home folder with a huge Library must not hold the list for seconds."""
    from cull.api import app as api_app

    monkeypatch.setattr(api_app, "FOLDER_LIST_BUDGET_S", 0.0)
    _touch(env.root / "A" / "a.jpg")
    (folder,) = env.client.get("/folders").json()["folders"]
    assert (folder["name"], folder["complete"]) == ("A", False)


def test_symlinked_folders_are_not_listed(env: Env) -> None:
    """/Volumes/Macintosh HD points at the whole disk: it must not appear (or be walked)."""
    _touch(env.root / "Real" / "a.jpg")
    (env.root / "Whole disk").symlink_to("/")
    (env.root / "Inside").symlink_to(env.root / "Real")
    names = [f["name"] for f in env.client.get("/folders").json()["folders"]]
    assert names == ["Real"]


def test_folder_count_stops_at_the_limit(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """A code folder with 180k files must not hold up the list (FOLDER_SCAN_LIMIT)."""
    from cull.api import app as api_app

    monkeypatch.setattr(api_app, "FOLDER_SCAN_LIMIT", 5)
    for i in range(3):
        _touch(env.root / "Shoot" / f"{i}.jpg")
    for i in range(20):
        _touch(env.root / "Code" / "deps" / f"{i:02}.js")
    _touch(env.root / "Code" / "zz" / "logo.jpg")
    folders = {f["name"]: f for f in env.client.get("/folders").json()["folders"]}
    assert folders["Shoot"]["photos"] == 3 and folders["Shoot"]["complete"] is True
    assert folders["Code"]["complete"] is False


def test_photos_order_captured(env: Env) -> None:
    from datetime import datetime

    from cull.exif import ExifInfo

    folder = env.root / FOLDER
    folder.mkdir()
    files = [folder / n for n in ("a.jpg", "b.jpg", "c.jpg")]
    exif = {
        files[0]: ExifInfo(datetime(2026, 5, 1, 12, 0, 2), 1),
        files[1]: ExifInfo(datetime(2026, 5, 1, 12, 0, 1), 1),
        files[2]: ExifInfo(None, 1),
    }
    with env.sessions() as s:
        job_id = create_job(s, FOLDER, Config())
        register_photos(s, job_id, folder, files, exif)
    r = env.client.get("/photos", params={"job_id": str(job_id), "order": "captured"}).json()
    assert [p["rel_path"] for p in r] == ["b.jpg", "a.jpg", "c.jpg"]


def test_batch_applies_all(env: Env) -> None:
    _, ids = env.job(["a.jpg", "b.jpg", "c.jpg"])
    changes = [
        {"photo_id": str(ids[1]), "label": "keep"},
        {"photo_id": str(ids[0]), "label": "maybe"},
        {"photo_id": str(ids[2]), "label": "maybe"},
    ]
    r = env.client.post("/overrides", json={"changes": changes})
    assert r.status_code == 200
    assert [(p["rel_path"], p["label"]) for p in r.json()] == [
        ("b.jpg", "keep"), ("a.jpg", "maybe"), ("c.jpg", "maybe"),
    ]  # fmt: skip


def test_batch_is_atomic(env: Env) -> None:
    _, ids = env.job(["a.jpg"])
    missing = "00000000-0000-0000-0000-000000000000"
    changes = [{"photo_id": str(ids[0]), "label": "reject"}, {"photo_id": missing, "label": "keep"}]
    assert env.client.post("/overrides", json={"changes": changes}).status_code == 404
    assert env.client.get(f"/photos/{ids[0]}").json()["label"] == "keep"  # nothing stored


def test_batch_clear_with_null(env: Env) -> None:
    _, ids = env.job(["a.jpg"])
    env.client.post("/overrides", json={"changes": [{"photo_id": str(ids[0]), "label": "reject"}]})
    r = env.client.post("/overrides", json={"changes": [{"photo_id": str(ids[0]), "label": None}]})
    assert (r.json()[0]["label"], r.json()[0]["manual_label"]) == ("keep", None)


def test_batch_rejects_empty_list(env: Env) -> None:
    assert env.client.post("/overrides", json={"changes": []}).status_code == 422


def test_export_endpoint_409_and_counts(env: Env) -> None:
    running, _ = env.job(["a.jpg"], finalize=False)
    assert env.client.post(f"/jobs/{running}/export").status_code == 409
    missing = "00000000-0000-0000-0000-000000000000"
    assert env.client.post(f"/jobs/{missing}/export").status_code == 404
    done, _ = env.job(["b.jpg", "c.jpg"], folder="Other")
    (env.root / "Other" / "c.xmp").write_text("lr")
    r = env.client.post(f"/jobs/{done}/export").json()
    assert r == {
        "written": 1, "skipped_exists": 1, "skipped_error": 0, "failed": 0,
        "files": {
            "written": ["b.jpg"], "skipped_exists": ["c.jpg"], "skipped_error": [], "failed": [],
        },
    }  # fmt: skip


def test_export_logs_counts(env: Env) -> None:
    import io
    import json

    from cull.logs import configure_logging

    buf = io.StringIO()
    configure_logging("api", stream=buf)
    job_id, _ = env.job(["a.jpg"], folder="Logged")
    env.client.post(f"/jobs/{job_id}/export")
    events = [json.loads(x) for x in buf.getvalue().splitlines()]
    exported = [e for e in events if e.get("event") == "xmp_exported"]
    assert exported and exported[-1]["written"] == 1 and exported[-1]["job_id"] == str(job_id)


def test_export_disabled_writes_nothing(env: Env, tmp_path: Path) -> None:
    from dataclasses import replace

    from cull.db import Job

    job_id, _ = env.job(["a.jpg"], folder="Off")
    settings = replace(env.deps.settings, export_enabled=False)
    deps = replace(env.deps, settings=settings)
    with LocalClient(create_app(deps, Config())) as client:
        r = client.post(f"/jobs/{job_id}/export")
    assert r.status_code == 403
    assert r.json()["detail"] == "export is disabled in this environment"
    assert list(env.root.rglob("*.xmp")) == []
    with env.sessions() as s:
        job = s.get(Job, job_id)
        assert job is not None and job.reviewed_at is None


def test_pasted_path_opens_the_folder(env: Env, tmp_path: Path) -> None:
    from dataclasses import replace

    _touch(env.root / "Mac" / "Desktop" / "Sesja" / "a.jpg")
    settings = replace(env.deps.settings, host_roots={"Mac": Path("/Users/me")})
    with LocalClient(create_app(replace(env.deps, settings=settings), Config())) as client:

        def resolve(pasted: str) -> tuple[int, Any]:
            r = client.get("/folders/resolve", params={"host_path": pasted})
            return r.status_code, r.json()

        assert resolve("'/Users/me/Desktop/Sesja'") == (200, {"path": "Mac/Desktop/Sesja"})
        code, body = resolve("/Users/me/Desktop/Nope")
        assert code == 404 and "nie ma takiego folderu" in body["detail"]
        code, body = resolve("/etc/passwd")
        assert code == 400 and "Mac" in body["detail"]
    assert env.client.get("/folders/resolve", params={"host_path": "/x"}).status_code == 409


def _with_home(env: Env) -> TestClient:
    from dataclasses import replace

    settings = replace(env.deps.settings, host_roots={"Mac": Path("/Users/me")})
    return LocalClient(create_app(replace(env.deps, settings=settings), Config()))


def test_the_whole_home_folder_cannot_be_analysed(env: Env) -> None:
    _touch(env.root / "Mac" / "Desktop" / "Sesja" / "a.jpg")
    with _with_home(env) as client:
        r = client.post("/jobs", json={"path": "Mac"})
        assert r.status_code == 400 and "cały folder" in r.json()["detail"]
        top = client.get("/folders").json()
        assert top["analysable"] is False and top["folders"][0]["analysable"] is False
        inside = client.get("/folders", params={"path": "Mac"}).json()
        assert inside["analysable"] is False and inside["folders"][0]["analysable"] is True
        assert client.post("/jobs", json={"path": "Mac/Desktop/Sesja"}).status_code == 202


def test_finder_hidden_library_is_not_listed(env: Env) -> None:
    _touch(env.root / "Mac" / "Library" / "x.jpg")
    _touch(env.root / "Mac" / "Pictures" / "a.jpg")
    _touch(env.root / "Mac" / "Pictures" / "Photos Library.photoslibrary" / "b.jpg")
    with _with_home(env) as client:
        names = [
            f["name"] for f in client.get("/folders", params={"path": "Mac"}).json()["folders"]
        ]
        assert names == ["Pictures"]
        pics = client.get("/folders", params={"path": "Mac/Pictures"}).json()["folders"]
        assert pics == []


def test_unreadable_folder_is_a_clear_403(env: Env) -> None:
    locked = env.root / "Locked"
    locked.mkdir()
    locked.chmod(0o000)
    try:
        r = env.client.get("/folders", params={"path": "Locked"})
    finally:
        locked.chmod(0o755)
    assert r.status_code == 403 and "dostępu" in r.json()["detail"]


@pytest.mark.parametrize("pasted", ["/Users/me/a\x00b", "/Users/me/" + "x" * 5000])
def test_odd_pasted_input_is_a_400(env: Env, pasted: str) -> None:
    with _with_home(env) as client:
        r = client.get("/folders/resolve", params={"host_path": pasted})
    assert r.status_code == 400


def test_odd_job_paths_are_400_not_500(env: Env) -> None:
    for path in ["a\x00b", "x" * 5000]:
        assert env.client.post("/jobs", json={"path": path}).status_code == 400
        assert env.client.get("/folders", params={"path": path}).status_code == 400


@pytest.mark.parametrize(
    ("host", "allowed"),
    [("127.0.0.1:8000", True), ("localhost", True), ("api:8000", True), ("10.42.0.7:8000", True),
     ("[::1]:8000", True), ("evil.example", False), ("127.0.0.1.nip.io", False)],
)  # fmt: skip
def test_only_local_host_names_reach_the_api(env: Env, host: str, allowed: bool) -> None:
    """DNS rebinding: a foreign page may resolve its own name to 127.0.0.1, never to "api"."""
    r = env.client.get("/folders", headers={"host": host})
    assert (r.status_code != 400) is allowed
    assert env.client.get("/healthz", headers={"host": "evil.example"}).status_code == 400
