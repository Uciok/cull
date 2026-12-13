import pytest
from prometheus_client import REGISTRY

from cull.metrics import STAGES, photo_processed, stage


def _count(stage_name: str) -> float:
    return REGISTRY.get_sample_value("cull_stage_seconds_count", {"stage": stage_name}) or 0.0


def test_stage_records_histogram() -> None:
    before = _count("preview")
    with stage("preview"):
        pass
    assert _count("preview") == before + 1


def test_stage_records_even_when_the_step_raises() -> None:
    before = _count("storage")
    with pytest.raises(OSError), stage("storage"):
        raise OSError("s3 down")
    assert _count("storage") == before + 1


def test_unknown_stage_rejected() -> None:
    with pytest.raises(ValueError), stage("nope"):
        pass


def test_photo_processed_counts_by_outcome() -> None:
    def value(outcome: str) -> float:
        sample = REGISTRY.get_sample_value("cull_photos_processed_total", {"outcome": outcome})
        return sample or 0.0

    before = value("error")
    photo_processed("error")
    assert value("error") == before + 1


def test_stage_names() -> None:
    assert STAGES == ("preview", "analysis", "faces", "thumbnails", "storage", "record")


def test_importing_worker_code_does_not_import_prometheus_client() -> None:
    """prometheus_client fixes single- vs multi-process mode on its first import. In the worker
    that must happen after Dramatiq sets PROMETHEUS_MULTIPROC_DIR, or every process keeps its
    metrics in private memory and :9191 serves nothing."""
    import subprocess
    import sys

    code = "import sys, cull.metrics, cull.worker.actors;print('prometheus_client' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_vision_metrics() -> None:
    from prometheus_client import REGISTRY

    from cull.metrics import photo_described

    before = REGISTRY.get_sample_value("cull_vision_photos_total", {"outcome": "done"}) or 0
    photo_described("done", 12.5)
    assert REGISTRY.get_sample_value("cull_vision_photos_total", {"outcome": "done"}) == before + 1
    assert (REGISTRY.get_sample_value("cull_vision_seconds_sum") or 0) >= 12.5
