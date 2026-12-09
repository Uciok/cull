from pathlib import Path

import pytest

from cull.faces import LANDMARKER_FILE, YUNET_FILE
from cull.worker.models_check import check_models


def test_missing_models_stop_the_worker(tmp_path: Path) -> None:
    (tmp_path / YUNET_FILE).write_bytes(b"x")
    with pytest.raises(SystemExit, match="run: make models"):
        check_models(tmp_path)


def test_present_models_pass(tmp_path: Path) -> None:
    for name in (YUNET_FILE, LANDMARKER_FILE):
        (tmp_path / name).write_bytes(b"x")
    check_models(tmp_path)
