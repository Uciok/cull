import json
from pathlib import Path

from cull.config import XmpStyle, config_from_dict, config_to_dict, load_config
from cull.models import Label


def test_defaults_when_no_file() -> None:
    cfg = load_config(None)
    assert cfg.thresholds.sharpness_reject == 10.0
    assert cfg.thresholds.sharpness_maybe == 25.0
    assert cfg.thresholds.blink_closed == 0.6
    assert cfg.xmp[Label.KEEP] == XmpStyle("Red", 3)
    assert cfg.xmp[Label.MAYBE] == XmpStyle("Yellow", 2)
    assert cfg.xmp[Label.REJECT] == XmpStyle(None, 1)


def test_partial_toml_overrides_only_given_keys(tmp_path: Path) -> None:
    path = tmp_path / "cfg.toml"
    path.write_text("[thresholds]\nsharpness_reject = 25\n")
    cfg = load_config(path)
    assert cfg.thresholds.sharpness_reject == 25.0
    assert cfg.thresholds.sharpness_maybe == 25.0
    assert cfg.series.max_gap_seconds == 2.0


def test_xmp_style_override(tmp_path: Path) -> None:
    path = tmp_path / "cfg.toml"
    path.write_text('[xmp.maybe]\nlabel = "Purple"\nrating = 2\n')
    cfg = load_config(path)
    assert cfg.xmp[Label.MAYBE] == XmpStyle("Purple", 2)
    assert cfg.xmp[Label.KEEP] == XmpStyle("Red", 3)


def test_config_dict_round_trip(tmp_path: Path) -> None:
    toml = tmp_path / "c.toml"
    toml.write_text(
        "[thresholds]\nsharpness_reject = 12.5\n[series]\nphash_max_distance = 7\n"
        '[xmp.keep]\nlabel = "Green"\nrating = 5\n'
    )
    cfg = load_config(toml)
    assert config_from_dict(json.loads(json.dumps(config_to_dict(cfg)))) == cfg
