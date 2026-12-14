"""Synthetic test images. No real photos (and no people) ever live in the repo."""

import numpy as np
import pytest

from cull.evaluation import synthetic


@pytest.fixture
def sharp_img() -> np.ndarray:
    return synthetic.texture()


@pytest.fixture
def blurry_img() -> np.ndarray:
    return synthetic.blurry()


@pytest.fixture
def bokeh_img() -> np.ndarray:
    return synthetic.bokeh()


@pytest.fixture
def overexposed_img() -> np.ndarray:
    return synthetic.overexposed()


@pytest.fixture
def scene_img() -> np.ndarray:
    return synthetic.scene()


@pytest.fixture
def dark_img() -> np.ndarray:
    return synthetic.dark()


# --- Postgres (services) ---------------------------------------------------------------------
# DB tests run against a real Postgres: the job counter relies on its row locking.
# Locally: `make test-db`, then export the URL it prints. CI provides it as a service container.

import os  # noqa: E402
from collections.abc import Iterator  # noqa: E402

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402


@pytest.fixture(scope="session")
def db_url() -> str:
    url = os.environ.get("CULL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("CULL_TEST_DATABASE_URL not set")
    from alembic import command
    from alembic.config import Config as AlembicConfig

    cfg = AlembicConfig("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    with sessionmaker_for(url)() as s:  # start from an empty schema every session
        s.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        s.commit()
    command.upgrade(cfg, "head")
    return url


def sessionmaker_for(url: str) -> sessionmaker[Session]:
    from cull.db import make_sessionmaker

    return make_sessionmaker(url)


@pytest.fixture
def sessions(db_url: str) -> Iterator[sessionmaker[Session]]:
    factory = sessionmaker_for(db_url)
    with factory() as s:
        s.execute(text("TRUNCATE jobs, photos, overrides, descriptions CASCADE"))
        s.commit()
    yield factory
    factory.kw["bind"].dispose()
