import time

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from cull.db import Job, Photo


def test_migration_creates_tables(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        tables = set(inspect(s.get_bind()).get_table_names())
    assert {"jobs", "photos", "overrides", "alembic_version"} <= tables


def test_rel_path_is_unique_per_job(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        job = Job(path="a", config={})
        s.add(job)
        s.flush()
        s.add_all([Photo(job_id=job.id, rel_path="x.ARW", photo_path="a/x.ARW") for _ in range(2)])
        with pytest.raises(IntegrityError):
            s.commit()


def test_updated_at_changes_on_update(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        job = Job(path="a", config={})
        s.add(job)
        s.commit()
        before = job.updated_at
    time.sleep(0.01)
    with sessions() as s:
        job2 = s.get(Job, job.id)
        assert job2 is not None
        job2.status = "scanning"
        s.commit()
        s.refresh(job2)
        assert job2.updated_at > before
