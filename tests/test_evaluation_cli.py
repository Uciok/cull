from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from cull.config import Config
from cull.db import Job, Photo
from cull.evaluation.__main__ import main
from cull.jobs import create_job, register_photos


def test_db_mode_prints_markdown(
    sessions: sessionmaker[Session], db_url: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    with sessions() as s:
        job_id = create_job(s, "W", Config())
        register_photos(s, job_id, tmp_path / "W", [tmp_path / "W" / "a.ARW"], {})
        s.execute(update(Photo).values(status="done", label="keep", reasons=["ok"]))
        s.execute(update(Job).values(status="done", reviewed_at=datetime.now(UTC)))
        s.commit()
    monkeypatch.setenv("CULL_DATABASE_URL", db_url)
    assert main(["db"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# cull evaluation")
    assert "1 folders · 1 files" in out


def test_db_mode_empty_is_ok(
    sessions: sessionmaker[Session], db_url: str,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("CULL_DATABASE_URL", db_url)
    assert main(["db"]) == 0
    assert "No reviewed folders" in capsys.readouterr().out
