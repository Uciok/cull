from pathlib import Path

import cv2
import numpy as np

from cull.vision import Description, VisionUnavailable
from cull.vision_trial import Answer, pick, run_trial, to_html


class Fake:
    def __init__(self, result: Description | Exception) -> None:
        self.result = result
        self.calls = 0

    def describe(self, jpeg: bytes) -> Description:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _photos(folder: Path, names: list[str]) -> list[Path]:
    folder.mkdir(exist_ok=True)
    files = [folder / n for n in names]
    for f in files:
        cv2.imwrite(str(f), np.full((300, 400, 3), 120, np.uint8))
    return files


def test_pick_spreads_over_the_folder() -> None:
    files = [Path(f"{i:03}.ARW") for i in range(100)]
    chosen = pick(files, 12)
    assert len(chosen) == 12 and chosen[0] == files[0] and chosen[-1] == files[-1]
    assert pick(files[:5], 12) == files[:5]


def test_trial_never_writes_into_the_photo_folder(tmp_path: Path) -> None:
    files = _photos(tmp_path / "in", ["a.jpg", "b.jpg"])
    before = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in files}
    good = Fake(Description("Fiat", "126p", "high", "Maluch w słońcu."))
    bad = Fake(VisionUnavailable("model not installed"))
    rows = run_trial(files, {"good": good, "bad": bad})
    assert {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in files} == before
    assert sorted(p.name for p in (tmp_path / "in").iterdir()) == ["a.jpg", "b.jpg"]
    assert [r.answers["good"].description for r in rows] == [good.result] * 2
    assert all(r.answers["bad"].error == "model not installed" for r in rows)
    assert all(r.answers["good"].seconds >= 0 for r in rows)


def test_one_model_at_a_time(tmp_path: Path) -> None:
    """Switching models per photo would reload gigabytes every time."""
    order: list[str] = []

    class Log(Fake):
        def __init__(self, name: str) -> None:
            super().__init__(Description(None, None, None, "x"))
            self.name = name

        def describe(self, jpeg: bytes) -> Description:
            order.append(self.name)
            return super().describe(jpeg)

    run_trial(_photos(tmp_path / "in", ["a.jpg", "b.jpg"]), {"m1": Log("m1"), "m2": Log("m2")})
    assert order == ["m1", "m1", "m2", "m2"]


def test_unreadable_photo_is_reported(tmp_path: Path) -> None:
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"nope")
    model = Fake(Description(None, None, None, "x"))
    (row,) = run_trial([broken], {"m": model})
    assert row.answers["m"].error and model.calls == 0


def test_html_escapes_everything(tmp_path: Path) -> None:
    (row,) = run_trial(
        _photos(tmp_path / "in", ["a&b.jpg"]),
        {"<m>": Fake(Description("<b>Fiat</b>", None, "low", "<script>alert(1)</script>"))},
    )
    html = to_html([row], ["<m>"])
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "a&amp;b.jpg" in html and "&lt;m&gt;" in html
    assert 'src="data:image/jpeg;base64,' in html


def test_html_shows_errors_and_unknown_cars(tmp_path: Path) -> None:
    (row,) = run_trial(
        _photos(tmp_path / "in", ["a.jpg"]),
        {"m": Fake(Description(None, None, "low", "Auto o zmierzchu."))},
    )
    row.answers["n"] = Answer(None, "odd format", 1.0)
    html = to_html([row], ["m", "n"])
    assert "nie wiem" in html and "odd format" in html
