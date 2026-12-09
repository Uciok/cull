from datetime import datetime
from pathlib import Path

from cull.exif import ExifInfo, parse_exiftool_json


def test_parse_exiftool_subsec() -> None:
    rows = [
        {
            "SourceFile": "/ev/DSC1.ARW",
            "DateTimeOriginal": "2026:05:01 12:00:00",
            "SubSecTimeOriginal": 45,
            "Orientation": 6,
        }
    ]
    got = parse_exiftool_json(rows)
    assert got[Path("/ev/DSC1.ARW")] == ExifInfo(datetime(2026, 5, 1, 12, 0, 0, 450000), 6)


def test_parse_missing_date() -> None:
    got = parse_exiftool_json([{"SourceFile": "/ev/a.jpg"}])
    assert got[Path("/ev/a.jpg")] == ExifInfo(None, 1)


def test_parse_garbage_date_is_none() -> None:
    got = parse_exiftool_json([{"SourceFile": "/a.jpg", "DateTimeOriginal": "0000:00:00 00:00:00"}])
    assert got[Path("/a.jpg")].captured_at is None
