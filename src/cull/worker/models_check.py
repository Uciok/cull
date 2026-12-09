from __future__ import annotations

from pathlib import Path

from cull.faces import LANDMARKER_FILE, YUNET_FILE


def check_models(models_dir: Path) -> None:
    """Refuse to run without face models: silently skipping faces would change every label."""
    missing = [n for n in (YUNET_FILE, LANDMARKER_FILE) if not (models_dir / n).is_file()]
    if missing:
        raise SystemExit(
            f"missing face models in {models_dir} ({', '.join(missing)}) — run: make models"
        )
