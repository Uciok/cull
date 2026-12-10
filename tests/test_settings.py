from pathlib import Path

import pytest

from cull.settings import load_settings


def test_requires_database_url() -> None:
    with pytest.raises(KeyError, match="CULL_DATABASE_URL"):
        load_settings({})


def test_defaults() -> None:
    s = load_settings({"CULL_DATABASE_URL": "postgresql+psycopg://x"})
    assert s.photos_root == Path("/photos")
    assert s.models_dir == Path("/models")
    assert s.s3_bucket == "cull"
    assert s.redis_url is None
    assert s.config_path is None
    assert s.export_root == Path("/export")
    assert s.stuck_after.total_seconds() == 600


def test_reads_values() -> None:
    s = load_settings(
        {
            "CULL_DATABASE_URL": "db",
            "CULL_REDIS_URL": "redis://r:6379/0",
            "CULL_S3_ENDPOINT": "http://seaweedfs:8333",
            "CULL_CONFIG": "/config/config.toml",
            "CULL_PHOTOS_ROOT": "/tmp/p",
        }
    )
    assert s.redis_url == "redis://r:6379/0"
    assert s.s3_endpoint == "http://seaweedfs:8333"
    assert s.config_path == Path("/config/config.toml")
    assert s.photos_root == Path("/tmp/p")
