"""Service settings from environment variables (12-factor style)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    """Strict boolean: an unknown value (typo, empty) fails at startup instead of guessing."""
    if name not in env:
        return default
    value = env[name].strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ValueError(f"{name} must be one of true/false, 1/0, yes/no, on/off; got {env[name]!r}")


def _host_roots(value: str) -> dict[str, Path]:
    """`Name=/abs/path;Other=/abs/path`; a mistake fails at startup, not on the first paste."""
    roots: dict[str, Path] = {}
    for item in filter(None, (part.strip() for part in value.split(";"))):
        name, sep, path = (x.strip() for x in item.partition("="))
        if not sep or not name or "/" in name or not path.startswith("/") or name in roots:
            raise ValueError(
                f"CULL_HOST_ROOTS must look like Mac=/Users/me;Dyski=/Volumes: {item!r}"
            )
        roots[name] = Path(path)
    return roots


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
    # Photo descriptions (M7): off unless a model is set. The address must be this machine.
    vision_url: str = "http://host.docker.internal:11434"
    vision_model: str | None = None
    # Host folders behind the named top folders of photos_root (compose: Mac=$HOME;Dyski=/Volumes),
    # to turn a path pasted from Finder into a job path. Empty: pasting is off (k3s demo).
    host_roots: dict[str, Path] = field(default_factory=dict)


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
        export_enabled=_flag(env, "CULL_EXPORT_ENABLED", default=True),
        vision_url=env.get("CULL_VISION_URL") or Settings.vision_url,
        vision_model=env.get("CULL_VISION_MODEL", "").strip() or None,
        host_roots=_host_roots(env.get("CULL_HOST_ROOTS", "")),
    )
