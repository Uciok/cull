import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from cull import cli
from cull.exif import ExifInfo


def _fake_exif(paths: list[Path]) -> dict[Path, ExifInfo]:
    return {p: ExifInfo(None, 1) for p in paths}


def _fingerprint(folder: Path) -> dict[str, tuple[str, int]]:
    return {
        p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        for p in sorted(folder.iterdir())
        if p.is_file()
    }


@pytest.fixture
def event(tmp_path: Path, sharp_img: np.ndarray, blurry_img: np.ndarray) -> Path:
    folder = tmp_path / "event"
    folder.mkdir()
    cv2.imwrite(str(folder / "sharp.jpg"), sharp_img)
    cv2.imwrite(str(folder / "blurry.jpg"), blurry_img)
    return folder


def test_cli_end_to_end_leaves_originals_untouched(
    event: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "read_exif", _fake_exif)
    before = _fingerprint(event)
    out = tmp_path / "out"

    assert cli.main([str(event), "--out", str(out), "--no-faces"]) == 0

    assert _fingerprint(event) == before
    report = json.loads((out / "report.json").read_text())
    labels = {Path(p["path"]).name: p["label"] for p in report["photos"]}
    assert labels == {"sharp.jpg": "keep", "blurry.jpg": "reject"}
    assert (out / "report.csv").exists()
    assert (out / "xmp" / "sharp.xmp").exists()
    assert "keep 1 · maybe 0 · reject 1 · xmp written 2, skipped 0" in capsys.readouterr().out


def test_cli_sidecars_skip_existing(
    event: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "read_exif", _fake_exif)
    (event / "sharp.xmp").write_text("lightroom")

    assert cli.main([str(event), "--out", str(tmp_path / "o"), "--no-faces", "--sidecars"]) == 0

    assert (event / "sharp.xmp").read_text() == "lightroom"
    assert (event / "blurry.xmp").exists()
    assert "xmp written 1, skipped 1" in capsys.readouterr().out


def test_cli_missing_model_exits_2(
    event: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "read_exif", _fake_exif)
    code = cli.main([str(event), "--model", str(tmp_path / "nope.task")])
    assert code == 2
    assert "make models" in capsys.readouterr().err


def test_cli_rerun_updates_own_xmp_in_out(
    event: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "read_exif", _fake_exif)
    out = tmp_path / "out"
    assert cli.main([str(event), "--out", str(out), "--no-faces"]) == 0
    cfg = tmp_path / "cfg.toml"
    cfg.write_text("[thresholds]\nsharpness_reject = 1e9\n")  # now everything is a reject

    assert cli.main([str(event), "--out", str(out), "--no-faces", "--config", str(cfg)]) == 0

    assert 'cull:Decision="reject"' in (out / "xmp" / "sharp.xmp").read_text()
    assert "xmp written 2, skipped 0" in capsys.readouterr().out.splitlines()[-2]


def test_cli_unwritable_out_fails_before_analysis(
    event: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "read_exif", _fake_exif)

    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("analysis must not start")

    monkeypatch.setattr(cli, "run", boom)
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")

    code = cli.main([str(event), "--out", str(blocker / "out"), "--no-faces"])

    assert code == 2
    assert "cannot create output folder" in capsys.readouterr().err
