from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from cull.config import Config
from cull.exif import ExifInfo
from cull.faces import Face
from cull.models import Decision, Label, Metrics, PhotoResult
from cull.pipeline import discover, finalize, run


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_discover_case_insensitive_and_excludes_out(tmp_path: Path) -> None:
    a = _touch(tmp_path / "a.ARW")
    b = _touch(tmp_path / "b.jpg")
    c = _touch(tmp_path / "sub" / "c.JPEG")
    _touch(tmp_path / "out" / "d.jpg")
    _touch(tmp_path / ".hidden.jpg")
    _touch(tmp_path / "notes.txt")
    assert discover(tmp_path, exclude=tmp_path / "out") == [a, b, c]


def test_corrupt_file_becomes_maybe_with_error(tmp_path: Path, sharp_img: np.ndarray) -> None:
    good = tmp_path / "good.jpg"
    cv2.imwrite(str(good), sharp_img)
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"garbage")
    exif = {p: ExifInfo(None, 1) for p in (good, bad)}

    results = {r.path.name: r for r in run(tmp_path, [bad, good], exif, Config(), detector=None)}

    assert results["bad.jpg"].decision.label is Label.MAYBE
    assert results["bad.jpg"].decision.reasons[0].startswith("error: ")
    assert results["bad.jpg"].error is not None
    assert results["good.jpg"].decision.label is Label.KEEP


def test_burst_marks_non_best_as_duplicate(tmp_path: Path, scene_img: np.ndarray) -> None:
    t0 = datetime(2026, 5, 1, 12)
    sharp, soft = tmp_path / "DSC1.jpg", tmp_path / "DSC2.jpg"
    cv2.imwrite(str(sharp), scene_img)
    cv2.imwrite(str(soft), cv2.GaussianBlur(scene_img, (0, 0), 1.0))
    exif = {sharp: ExifInfo(t0, 1), soft: ExifInfo(t0 + timedelta(seconds=0.3), 1)}

    results = {r.path.name: r for r in run(tmp_path, [sharp, soft], exif, Config(), None)}

    assert results["DSC1.jpg"].best_in_series
    assert results["DSC1.jpg"].series_id == results["DSC2.jpg"].series_id == 1
    assert "series: best is DSC1" in results["DSC2.jpg"].decision.reasons


def test_discover_prefers_raw_over_same_stem_jpg(tmp_path: Path) -> None:
    raw = _touch(tmp_path / "DSC0001.ARW")
    _touch(tmp_path / "DSC0001.JPG")
    solo = _touch(tmp_path / "DSC0002.jpg")
    other_dir = _touch(tmp_path / "sub" / "DSC0001.jpg")
    assert discover(tmp_path, exclude=None) == [raw, solo, other_dir]


class FakeDetector:
    def __init__(self, faces: list[Face]) -> None:
        self.faces = faces

    def detect(self, bgr: np.ndarray) -> list[Face]:
        return self.faces


def test_decision_uses_frame_sharpness_and_reports_face_sharpness(
    tmp_path: Path, bokeh_img: np.ndarray
) -> None:
    """Face crops are naturally smooth; until face thresholds are calibrated they only inform."""
    path = tmp_path / "p.jpg"
    cv2.imwrite(str(path), bokeh_img)
    blurry_corner = Face((0, 0, 300, 300), 0.95, 0.1, 0.1)

    [r] = run(tmp_path, [path], {path: ExifInfo(None, 1)}, Config(),
              FakeDetector([blurry_corner]))  # type: ignore[arg-type]  # fmt: skip

    assert r.metrics is not None
    assert r.metrics.face_sharpness is not None
    assert r.metrics.sharpness > 10 * r.metrics.face_sharpness
    assert r.decision.label is Label.KEEP


def test_closed_eyes_counted_with_blink_threshold(tmp_path: Path, sharp_img: np.ndarray) -> None:
    path = tmp_path / "p.jpg"
    cv2.imwrite(str(path), sharp_img)
    faces = [Face((0, 0, 300, 300), 0.9, 0.9, 0.8), Face((400, 0, 300, 300), 0.9, 0.1, 0.2)]

    [r] = run(tmp_path, [path], {path: ExifInfo(None, 1)}, Config(),
              FakeDetector(faces))  # type: ignore[arg-type]  # fmt: skip

    assert r.metrics is not None
    assert (r.metrics.faces, r.metrics.eyes_closed) == (2, 1)
    assert r.decision.reasons == ("eyes closed 1/2",)


def _result(name: str, t: datetime, sharpness: float, phash: str = "ff00" * 4) -> PhotoResult:
    metrics = Metrics(sharpness, 0.0, 0.0, 0, 0)
    return PhotoResult(Path(name), t, metrics, phash, None, False, Decision(Label.KEEP, ()))


def test_finalize_assigns_series_and_decisions() -> None:
    t0 = datetime(2026, 5, 1, 12)
    results = [_result("A1.jpg", t0, 80.0), _result("A2.jpg", t0 + timedelta(seconds=1), 60.0)]
    finalize(results, Config())
    assert results[0].series_id == results[1].series_id == 1
    assert [r.best_in_series for r in results] == [True, False]
    assert results[0].decision == Decision(Label.KEEP, ("ok",))
    assert results[1].decision.reasons == ("series: best is A1",)


def test_finalize_skips_errored_results() -> None:
    errored = PhotoResult(
        Path("bad.jpg"), None, None, None, None, False,
        Decision(Label.MAYBE, ("error: boom",)), error="boom",
    )  # fmt: skip
    finalize([errored], Config())
    assert errored.decision == Decision(Label.MAYBE, ("error: boom",))
    assert errored.series_id is None


def _empty(p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")


def test_count_photos_matches_discover(tmp_path: Path) -> None:
    from cull.pipeline import count_photos

    for name in ("a.ARW", "a.JPG", "b.jpg", "sub/c.arw", "sub/c.jpg", "sub/d.JPEG", "x.txt",
                 ".hidden/e.jpg", "sub/.f.jpg", "node/g.png"):  # fmt: skip
        _empty(tmp_path / name)
    assert count_photos(tmp_path, limit=1000) == (len(discover(tmp_path, exclude=None)), True)
    assert count_photos(tmp_path, limit=1000) == (4, True)


def test_count_photos_stops_at_the_limit(tmp_path: Path) -> None:
    from cull.pipeline import count_photos

    for i in range(30):
        _empty(tmp_path / f"d{i // 10}" / f"{i:02}.jpg")  # 3 folders of 10
    count, complete = count_photos(tmp_path, limit=10)
    assert complete is False and 0 < count < 30  # stopped before the last folder
    assert count_photos(tmp_path / "missing", limit=10) == (0, True)


def test_count_photos_never_enters_hidden_folders(tmp_path: Path) -> None:
    from cull.pipeline import count_photos

    for i in range(50):
        _empty(tmp_path / ".venv" / f"{i}.py")
    _empty(tmp_path / "a.jpg")
    assert count_photos(tmp_path, limit=10) == (1, True)


def test_count_photos_stops_at_the_deadline(tmp_path: Path) -> None:
    import time

    from cull.pipeline import count_photos

    _empty(tmp_path / "a.jpg")
    assert count_photos(tmp_path, limit=1000, deadline=time.monotonic() - 1) == (0, False)
    assert count_photos(tmp_path, limit=1000, deadline=time.monotonic() + 60) == (1, True)
