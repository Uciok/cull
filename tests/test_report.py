import csv
import json
from datetime import datetime
from pathlib import Path

from cull.models import Decision, Label, Metrics, PhotoResult
from cull.report import write_csv, write_json


def _result() -> PhotoResult:
    return PhotoResult(
        path=Path("/ev/DSC1.ARW"),
        captured_at=datetime(2026, 5, 1, 12, 0, 0, 450000),
        metrics=Metrics(12.3, 0.01, 0.0, 2, 1, face_sharpness=4.5),
        phash="00ff00ff00ff00ff",
        series_id=3,
        best_in_series=False,
        decision=Decision(Label.REJECT, ("sharpness 12.3 < 40.0", "eyes closed 1/2")),
    )


def test_json_roundtrip(tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    write_json([_result()], out)
    data = json.loads(out.read_text())
    row = data["photos"][0]
    assert row["path"] == "/ev/DSC1.ARW"
    assert row["label"] == "reject"
    assert row["reasons"] == ["sharpness 12.3 < 40.0", "eyes closed 1/2"]
    assert row["metrics"]["sharpness"] == 12.3
    assert row["captured_at"] == "2026-05-01T12:00:00.450000"
    assert data["summary"] == {"keep": 0, "maybe": 0, "reject": 1}


def test_csv_reasons_joined(tmp_path: Path) -> None:
    out = tmp_path / "report.csv"
    write_csv([_result()], out)
    rows = list(csv.DictReader(out.open()))
    assert rows[0]["reasons"] == "sharpness 12.3 < 40.0; eyes closed 1/2"
    assert rows[0]["eyes_closed"] == "1"
    assert rows[0]["face_sharpness"] == "4.5"
    assert list(rows[0]) == [
        "path", "label", "reasons", "sharpness", "highlights", "shadows",
        "faces", "eyes_closed", "face_sharpness", "series_id", "best_in_series", "error",
    ]  # fmt: skip


def test_csv_error_row_without_metrics(tmp_path: Path) -> None:
    r = _result()
    r.metrics = None
    r.error = "boom"
    out = tmp_path / "report.csv"
    write_csv([r], out)
    row = next(csv.DictReader(out.open()))
    assert row["sharpness"] == ""
    assert row["error"] == "boom"
