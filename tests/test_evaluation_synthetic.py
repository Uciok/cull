import shutil
from pathlib import Path

import pytest

from cull.config import Config
from cull.evaluation.__main__ import main
from cull.evaluation.report import Pair, evaluate
from cull.evaluation.synthetic import check_gate, write_demo_set, write_synthetic_set
from cull.exif import read_exif
from cull.models import Label
from cull.pipeline import run

K, M, R = Label.KEEP, Label.MAYBE, Label.REJECT


def test_check_gate_rescued_reject_fails() -> None:
    r = evaluate([Pair("a", R, K, ()), Pair("b", K, K, ())])
    assert any("rescued" in msg for msg in check_gate(r, 0.0))


def test_check_gate_agreement_drop_fails() -> None:
    pairs = [Pair(str(i), K, K, ()) for i in range(8)] + [Pair("x", M, K, ()), Pair("y", K, M, ())]
    r = evaluate(pairs)  # agreement 0.8, no rescued rejects
    msgs = check_gate(r, 0.9)
    assert len(msgs) == 1 and "0.9" in msgs[0]


def test_check_gate_passes() -> None:
    r = evaluate([Pair("a", K, K, ()), Pair("b", R, R, ())])
    assert check_gate(r, 1.0) == []


def test_synthetic_set_labels(tmp_path: Path) -> None:
    files, exif, expected = write_synthetic_set(tmp_path)
    assert {K, M, R} <= set(expected.values())
    assert set(files) == set(exif) == set(expected)
    assert all(f.is_file() and f.read_bytes()[:2] == b"\xff\xd8" for f in files)  # JPEG


def test_synthetic_run_matches_expected(tmp_path: Path) -> None:
    files, exif, expected = write_synthetic_set(tmp_path)
    results = run(tmp_path, files, exif, Config(), detector=None)
    got = {r.path: r.decision.label for r in results}
    assert got == expected, {p.name: (got[p], expected[p]) for p in files if got[p] != expected[p]}


def test_cli_missing_baseline_exit_2(tmp_path: Path) -> None:
    code = main(["synthetic", "--no-faces", "--baseline", str(tmp_path / "missing.json")])
    assert code == 2


def test_cli_synthetic_passes_and_writes_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"agreement": 1.0}')
    summary = tmp_path / "summary.md"
    code = main(["synthetic", "--no-faces", "--baseline", str(baseline), "--summary", str(summary)])
    assert code == 0
    assert "Agreement: 100.0%" in summary.read_text()
    assert "Agreement: 100.0%" in capsys.readouterr().out


def _ref(tmp_path: Path) -> Path:
    (tmp_path / "ref").mkdir()
    return tmp_path / "ref"


needs_exiftool = pytest.mark.skipif(shutil.which("exiftool") is None, reason="exiftool missing")


@needs_exiftool
def test_demo_set_has_capture_times(tmp_path: Path) -> None:
    files = write_demo_set(tmp_path / "out")
    _, exif, _ = write_synthetic_set(_ref(tmp_path))
    expected = {p.name: info.captured_at for p, info in exif.items()}
    got = {p.name: info.captured_at for p, info in read_exif(files).items()}
    assert got == expected


@needs_exiftool
def test_demo_set_labels_match_through_exiftool(tmp_path: Path) -> None:
    out = tmp_path / "out"
    files = write_demo_set(out)
    _, _, expected = write_synthetic_set(_ref(tmp_path))
    want = {p.name: label for p, label in expected.items()}
    results = run(out / "Demo", files, read_exif(files), Config(), detector=None)
    assert {r.path.name: r.decision.label for r in results} == want


@needs_exiftool
def test_demo_set_idempotent(tmp_path: Path) -> None:
    first = write_demo_set(tmp_path)
    times = {p: i.captured_at for p, i in read_exif(first).items()}
    second = write_demo_set(tmp_path)
    assert second == first
    assert {p: i.captured_at for p, i in read_exif(second).items()} == times


@needs_exiftool
def test_cli_demo_set(tmp_path: Path) -> None:
    assert main(["demo-set", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "Demo" / "sharp.jpg").is_file()


@needs_exiftool
def test_demo_set_refuses_foreign_files(tmp_path: Path) -> None:
    foreign = tmp_path / "Demo" / "sharp.jpg"
    foreign.parent.mkdir()
    foreign.write_bytes(b"a real photo")
    with pytest.raises(FileExistsError, match="not a cull demo folder"):
        write_demo_set(tmp_path)
    assert foreign.read_bytes() == b"a real photo"
    assert sorted(p.name for p in foreign.parent.iterdir()) == ["sharp.jpg"]
