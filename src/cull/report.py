"""JSON and CSV reports of a culling run."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

from cull.models import Label, PhotoResult

CSV_COLUMNS = [
    "path", "label", "reasons", "sharpness", "highlights", "shadows",
    "faces", "eyes_closed", "face_sharpness", "series_id", "best_in_series", "error",
]  # fmt: skip


def summary(results: list[PhotoResult]) -> dict[str, int]:
    counts = Counter(r.decision.label for r in results)
    return {label.value: counts.get(label, 0) for label in Label}


def _to_dict(r: PhotoResult) -> dict[str, Any]:
    return {
        "path": str(r.path),
        "captured_at": r.captured_at.isoformat() if r.captured_at else None,
        "label": r.decision.label.value,
        "reasons": list(r.decision.reasons),
        "metrics": asdict(r.metrics) if r.metrics else None,
        "phash": r.phash,
        "series_id": r.series_id,
        "best_in_series": r.best_in_series,
        "error": r.error,
    }


def write_json(results: list[PhotoResult], path: Path) -> None:
    payload = {"summary": summary(results), "photos": [_to_dict(r) for r in results]}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def write_csv(results: list[PhotoResult], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for r in results:
            m = asdict(r.metrics) if r.metrics else {}
            writer.writerow(
                {
                    "path": str(r.path),
                    "label": r.decision.label.value,
                    "reasons": "; ".join(r.decision.reasons),
                    **{k: m.get(k, "") for k in CSV_COLUMNS[3:9]},
                    "series_id": "" if r.series_id is None else r.series_id,
                    "best_in_series": r.best_in_series,
                    "error": r.error or "",
                }
            )
