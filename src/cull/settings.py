"""Service settings from environment variables (12-factor style)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

_FALSE = {"false", "0", "no"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str | None
    s3_endpoint: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str
    photos_root: Path
    models_dir: Path
    config_path: Path | None
    export_root: Path  # writable mount of the photos folder, used only to create .xmp
    stuck_after: timedelta  # no progress for this long while jobs wait -> "stuck" (alert)
    export_enabled: bool = True  # False where photos are read-only everywhere (k3s demo)


def load_settings(env: Mapping[str, str]) -> Settings:
    if not env.get("CULL_DATABASE_URL"):
        raise KeyError("CULL_DATABASE_URL is required")
    config = env.get("CULL_CONFIG")
    return Settings(
        database_url=env["CULL_DATABASE_URL"],
        redis_url=env.get("CULL_REDIS_URL") or None,
        s3_endpoint=env.get("CULL_S3_ENDPOINT", "http://seaweedfs:8333"),
        s3_bucket=env.get("CULL_S3_BUCKET", "cull"),
        s3_access_key=env.get("CULL_S3_ACCESS_KEY", "cull"),
        s3_secret_key=env.get("CULL_S3_SECRET_KEY", "cull"),
        photos_root=Path(env.get("CULL_PHOTOS_ROOT", "/photos")),
        models_dir=Path(env.get("CULL_MODELS_DIR", "/models")),
        config_path=Path(config) if config else None,
        export_root=Path(env.get("CULL_EXPORT_ROOT", "/export")),
        stuck_after=timedelta(minutes=float(env.get("CULL_STUCK_AFTER_MINUTES", "10"))),
        export_enabled=env.get("CULL_EXPORT_ENABLED", "true").strip().lower() not in _FALSE,
    )
