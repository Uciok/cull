"""Vision worker entrypoint: `dramatiq cull.worker.vision_main --processes 1 --threads 1`.

One at a time on purpose: Ollama holds one model in the Mac's shared memory.
"""

from __future__ import annotations

import os

import redis
from dramatiq.middleware.prometheus import Prometheus

from cull.db import make_sessionmaker
from cull.logs import configure_logging
from cull.settings import load_settings
from cull.storage import S3Storage
from cull.vision import VisionClient
from cull.worker import vision
from cull.worker.alive import start_beating

configure_logging("vision")
settings = load_settings(os.environ)
if settings.vision_model is None:
    raise SystemExit("CULL_VISION_MODEL is not set (see .env.example)")

storage = S3Storage(
    settings.s3_endpoint, settings.s3_bucket, settings.s3_access_key, settings.s3_secret_key
)
storage.ensure_bucket()
vision.configure(
    vision.VisionDeps(
        sessions=make_sessionmaker(settings.database_url),
        storage=storage,
        client=VisionClient(settings.vision_url, settings.vision_model),
    )
)
broker = vision.broker
broker.add_middleware(Prometheus())
if settings.redis_url:
    start_beating(redis.Redis.from_url(settings.redis_url, socket_timeout=5))
