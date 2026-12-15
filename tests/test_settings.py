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
    assert s.export_enabled is True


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


@pytest.mark.parametrize("value", ["false", "0", "NO"])
def test_export_can_be_disabled(value: str) -> None:
    s = load_settings({"CULL_DATABASE_URL": "db", "CULL_EXPORT_ENABLED": value})
    assert s.export_enabled is False


@pytest.mark.parametrize("value", ["true", "1", "Yes", " on "])
def test_export_enabled_values(value: str) -> None:
    s = load_settings({"CULL_DATABASE_URL": "db", "CULL_EXPORT_ENABLED": value})
    assert s.export_enabled is True


@pytest.mark.parametrize("value", ["", "flase", "disabled"])
def test_export_switch_rejects_unknown_values(value: str) -> None:
    with pytest.raises(ValueError, match="CULL_EXPORT_ENABLED"):
        load_settings({"CULL_DATABASE_URL": "db", "CULL_EXPORT_ENABLED": value})


def test_vision_is_off_unless_a_model_is_set() -> None:
    off = load_settings({"CULL_DATABASE_URL": "db", "CULL_VISION_MODEL": " "})
    assert off.vision_model is None
    assert off.vision_url == "http://host.docker.internal:11434"
    on = load_settings({"CULL_DATABASE_URL": "db", "CULL_VISION_MODEL": "eye:4b"})
    assert on.vision_model == "eye:4b"


def test_host_roots_parsed() -> None:
    s = load_settings(
        {"CULL_DATABASE_URL": "db", "CULL_HOST_ROOTS": "Mac=/Users/me; Dyski=/Volumes"}
    )
    assert s.host_roots == {"Mac": Path("/Users/me"), "Dyski": Path("/Volumes")}
    assert load_settings({"CULL_DATABASE_URL": "db"}).host_roots == {}


@pytest.mark.parametrize("value", ["Mac", "Mac=relative/path", "Mac=/a;Mac=/b", "=/a", "a/b=/x"])
def test_bad_host_roots_fail(value: str) -> None:
    with pytest.raises(ValueError, match="CULL_HOST_ROOTS"):
        load_settings({"CULL_DATABASE_URL": "db", "CULL_HOST_ROOTS": value})
