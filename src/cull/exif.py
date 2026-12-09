"""Capture time and orientation via exiftool (batched, read-only)."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

BATCH = 200


class ExifToolMissing(RuntimeError):
    pass


@dataclass(frozen=True)
class ExifInfo:
    captured_at: datetime | None
    orientation: int


def _parse_time(value: Any, subsec: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        at = datetime.strptime(value[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    digits = "".join(ch for ch in str(subsec or "") if ch.isdigit())
    if digits:
        at = at.replace(microsecond=int(digits[:6].ljust(6, "0")))
    return at


def parse_exiftool_json(rows: list[dict[str, Any]]) -> dict[Path, ExifInfo]:
    out: dict[Path, ExifInfo] = {}
    for row in rows:
        orientation = row.get("Orientation")
        out[Path(row["SourceFile"])] = ExifInfo(
            captured_at=_parse_time(row.get("DateTimeOriginal"), row.get("SubSecTimeOriginal")),
            orientation=orientation if isinstance(orientation, int) else 1,
        )
    return out


def read_exif(paths: list[Path]) -> dict[Path, ExifInfo]:
    exiftool = shutil.which("exiftool")
    if exiftool is None:
        raise ExifToolMissing("exiftool not found; install it with `brew install exiftool`")
    result: dict[Path, ExifInfo] = {}
    for i in range(0, len(paths), BATCH):
        batch = [str(p) for p in paths[i : i + BATCH]]
        tags = ["-DateTimeOriginal", "-SubSecTimeOriginal", "-Orientation#"]
        proc = subprocess.run(
            [exiftool, "-json", *tags, *batch],
            capture_output=True,
            text=True,
            check=False,  # exiftool exits 1 if any file is unreadable; the rest is still valid
        )
        if proc.stdout.strip():
            result.update(parse_exiftool_json(json.loads(proc.stdout)))
    # Paths exiftool could not read get neutral defaults.
    return {p: result.get(p, ExifInfo(None, 1)) for p in paths}
