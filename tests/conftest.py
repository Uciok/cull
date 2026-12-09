"""Synthetic test images. No real photos (and no people) ever live in the repo."""

import cv2
import numpy as np
import pytest

H, W = 1600, 2400


def _texture() -> np.ndarray:
    rng = np.random.default_rng(42)
    noise = rng.integers(40, 216, size=(H, W), dtype=np.uint8)
    yy, xx = np.mgrid[0:H, 0:W]
    checker = (((yy // 40) + (xx // 40)) % 2 * 80).astype(np.uint8)
    gray = cv2.addWeighted(noise, 0.6, checker, 0.6, 0)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


@pytest.fixture
def sharp_img() -> np.ndarray:
    return _texture()


@pytest.fixture
def blurry_img() -> np.ndarray:
    return cv2.GaussianBlur(_texture(), (0, 0), 8)


@pytest.fixture
def bokeh_img() -> np.ndarray:
    sharp = _texture()
    img = cv2.GaussianBlur(sharp, (0, 0), 8)
    # Subject spans the central tile of a 3x3 grid, like a car filling the middle of a frame.
    cy, cx, r = H // 2, W // 2, 400
    img[cy - r : cy + r, cx - r : cx + r] = sharp[cy - r : cy + r, cx - r : cx + r]
    return img


@pytest.fixture
def overexposed_img() -> np.ndarray:
    img = _texture()
    img[:, : int(W * 0.6)] = 255
    return img


@pytest.fixture
def scene_img() -> np.ndarray:
    """Large shapes plus fine grain: stable perceptual hash, like a real frame of a burst.

    Pure noise textures are pathological for pHash (DCT terms sit near the median and flip).
    """
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (90, 120, 150)
    cv2.circle(img, (800, 700), 350, (20, 200, 240), -1)
    cv2.rectangle(img, (1500, 300), (2100, 1300), (200, 60, 30), -1)
    grain = np.random.default_rng(1).integers(-40, 40, (H, W, 1)).astype(np.int16)
    return np.clip(img.astype(np.int16) + grain, 0, 255).astype(np.uint8)


@pytest.fixture
def dark_img() -> np.ndarray:
    return np.full((H, W, 3), 2, dtype=np.uint8)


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
        s.execute(text("TRUNCATE jobs, photos, overrides CASCADE"))
        s.commit()
    yield factory
    factory.kw["bind"].dispose()
