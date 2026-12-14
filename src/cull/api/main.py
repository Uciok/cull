"""Production entrypoint: `uvicorn cull.api.main:app`. Everything comes from the environment."""

from __future__ import annotations

import os

import redis

from cull.api.app import create_app
from cull.config import load_config
from cull.db import make_sessionmaker
from cull.deps import Deps
from cull.logs import configure_logging
from cull.settings import load_settings
from cull.storage import S3Storage
from cull.vision import VisionClient
from cull.worker.alive import require_alive

# Dramatiq's queues and their delay (retry) queues
QUEUES = ("default", "default.DQ", "vision", "vision.DQ")


def _queue_lengths(url: str | None) -> dict[str, int]:
    if url is None:
        return {}
    client = redis.Redis.from_url(url, socket_timeout=2)
    return {q: int(client.llen(f"dramatiq:{q}")) for q in QUEUES}


def _redis_ping(url: str | None) -> bool:
    if url is None:
        return False
    try:
        return bool(redis.Redis.from_url(url, socket_timeout=2).ping())
    except redis.RedisError:
        return False


configure_logging("api")
settings = load_settings(os.environ)
cfg = load_config(settings.config_path)  # a broken config.toml stops the api here, not mid-job
storage = S3Storage(
    settings.s3_endpoint, settings.s3_bucket, settings.s3_access_key, settings.s3_secret_key
)
storage.ensure_bucket()
vision_client = (
    VisionClient(settings.vision_url, settings.vision_model) if settings.vision_model else None
)


def _vision_check() -> None:
    if vision_client is not None:
        vision_client.check()
        if settings.redis_url:
            require_alive(redis.Redis.from_url(settings.redis_url, socket_timeout=2))


deps = Deps(
    settings=settings,
    sessions=make_sessionmaker(settings.database_url),
    storage=storage,
    detector=lambda: None,  # the api never analyses photos
    redis_ping=lambda: _redis_ping(settings.redis_url),
    queue_lengths=lambda: _queue_lengths(settings.redis_url),
    vision_check=_vision_check,
)
app = create_app(deps, cfg)
