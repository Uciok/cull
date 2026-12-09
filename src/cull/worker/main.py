"""Worker entrypoint: `dramatiq cull.worker.main --processes N --threads 1`.

Threads stay at 1: the MediaPipe/OpenCV detector is created once per process and not shared.
"""

from __future__ import annotations

import os
from functools import cache

from cull.db import make_sessionmaker
from cull.deps import Deps
from cull.faces import FaceDetector
from cull.settings import load_settings
from cull.storage import S3Storage
from cull.worker import actors
from cull.worker.models_check import check_models

settings = load_settings(os.environ)
check_models(settings.models_dir)


@cache
def _detector() -> FaceDetector:
    return FaceDetector(settings.models_dir)


storage = S3Storage(
    settings.s3_endpoint, settings.s3_bucket, settings.s3_access_key, settings.s3_secret_key
)
storage.ensure_bucket()
actors.configure(
    Deps(
        settings=settings,
        sessions=make_sessionmaker(settings.database_url),
        storage=storage,
        detector=_detector,
        redis_ping=lambda: True,
    )
)
broker = actors.broker
