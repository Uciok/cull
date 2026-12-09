"""Production entrypoint: `uvicorn cull.api.main:app`. Everything comes from the environment."""

from __future__ import annotations

import os

import redis

from cull.api.app import create_app
from cull.config import load_config
from cull.db import make_sessionmaker
from cull.deps import Deps
from cull.settings import load_settings
from cull.storage import S3Storage


def _redis_ping(url: str | None) -> bool:
    if url is None:
        return False
    try:
        return bool(redis.Redis.from_url(url, socket_timeout=2).ping())
    except redis.RedisError:
        return False


settings = load_settings(os.environ)
cfg = load_config(settings.config_path)  # a broken config.toml stops the api here, not mid-job
storage = S3Storage(
    settings.s3_endpoint, settings.s3_bucket, settings.s3_access_key, settings.s3_secret_key
)
storage.ensure_bucket()
deps = Deps(
    settings=settings,
    sessions=make_sessionmaker(settings.database_url),
    storage=storage,
    detector=lambda: None,  # the api never analyses photos
    redis_ping=lambda: _redis_ping(settings.redis_url),
)
app = create_app(deps, cfg)
