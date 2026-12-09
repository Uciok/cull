"""Configuration: thresholds, series grouping and XMP styling, loaded from TOML."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from cull.models import Label


@dataclass(frozen=True)
class Thresholds:
    # Provisional: sharp low-light portraits measured 37-69, a simulated missed focus ~2.
    sharpness_reject: float = 10.0
    sharpness_maybe: float = 25.0
    highlights_reject: float = 0.05
    shadows_reject: float = 0.30
    blink_closed: float = 0.6  # MediaPipe eyeBlink score above which an eye counts as closed


@dataclass(frozen=True)
class SeriesCfg:
    max_gap_seconds: float = 2.0
    phash_max_distance: int = 10


@dataclass(frozen=True)
class XmpStyle:
    label: str | None
    rating: int


def _default_xmp() -> dict[Label, XmpStyle]:
    return {
        Label.KEEP: XmpStyle("Red", 3),
        Label.MAYBE: XmpStyle("Yellow", 2),
        Label.REJECT: XmpStyle(None, 1),
    }


@dataclass(frozen=True)
class Config:
    thresholds: Thresholds = field(default_factory=Thresholds)
    series: SeriesCfg = field(default_factory=SeriesCfg)
    xmp: dict[Label, XmpStyle] = field(default_factory=_default_xmp)


def _override[T](base: T, values: dict[str, Any]) -> T:
    known = {f.name: f.type for f in fields(base)}  # type: ignore[arg-type]
    updates: dict[str, Any] = {}
    for key, value in values.items():
        if key not in known:
            raise ValueError(f"unknown config key: {key}")
        current = getattr(base, key)
        updates[key] = type(current)(value)
    return replace(base, **updates)  # type: ignore[type-var]


def load_config(path: Path | None) -> Config:
    """Load config from a TOML file; missing keys fall back to defaults."""
    cfg = Config()
    if path is None:
        return cfg
    with path.open("rb") as fh:
        data = tomllib.load(fh)

    xmp = dict(cfg.xmp)
    for name, style in data.get("xmp", {}).items():
        label = Label(name)
        xmp[label] = XmpStyle(style.get("label"), int(style.get("rating", xmp[label].rating)))

    return Config(
        thresholds=_override(cfg.thresholds, data.get("thresholds", {})),
        series=_override(cfg.series, data.get("series", {})),
        xmp=xmp,
    )


def config_to_dict(cfg: Config) -> dict[str, Any]:
    """JSON-serialisable snapshot of a config (stored with each service job)."""
    return {
        "thresholds": asdict(cfg.thresholds),
        "series": asdict(cfg.series),
        "xmp": {label.value: asdict(style) for label, style in cfg.xmp.items()},
    }


def config_from_dict(data: dict[str, Any]) -> Config:
    return Config(
        thresholds=Thresholds(**data["thresholds"]),
        series=SeriesCfg(**data["series"]),
        xmp={Label(k): XmpStyle(v["label"], int(v["rating"])) for k, v in data["xmp"].items()},
    )
