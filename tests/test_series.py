from datetime import datetime, timedelta

import numpy as np

from cull.series import Shot, best, group, phash

T0 = datetime(2026, 5, 1, 12, 0, 0)
SAME = "0" * 16
FAR = f"{(1 << 30) - 1:016x}"  # 30 bits differ from SAME


def shot(key: str, seconds: float | None, h: str = SAME, score: tuple[float, ...] = (0,)) -> Shot:
    at = None if seconds is None else T0 + timedelta(seconds=seconds)
    return Shot(key, at, h, score)


def test_burst_grouped() -> None:
    shots = [shot("a", 0), shot("b", 0.5), shot("c", 1.0)]
    assert group(shots, max_gap_s=2.0, max_dist=10) == [["a", "b", "c"]]


def test_time_gap_splits() -> None:
    shots = [shot("a", 0), shot("b", 0.5), shot("c", 10), shot("d", 10.5)]
    assert group(shots, 2.0, 10) == [["a", "b"], ["c", "d"]]


def test_different_content_splits() -> None:
    shots = [shot("a", 0), shot("b", 0.1, FAR)]
    assert group(shots, 2.0, 10) == []


def test_unsorted_input_is_sorted_by_time() -> None:
    shots = [shot("b", 0.5), shot("a", 0)]
    assert group(shots, 2.0, 10) == [["a", "b"]]


def test_no_timestamp_never_grouped() -> None:
    shots = [shot("a", None), shot("b", None), shot("c", 0)]
    assert group(shots, 2.0, 10) == []


def test_best_prefers_open_eyes_over_sharpness() -> None:
    shots = [shot("a", 0, score=(-1, 900.0)), shot("b", 0.5, score=(0, 300.0))]
    assert best(shots) == "b"


def test_best_tie_picks_earlier_key() -> None:
    shots = [shot("b", 0, score=(0, 1.0)), shot("a", 0.5, score=(0, 1.0))]
    assert best(shots) == "a"


def test_phash_same_image_same_hash(sharp_img: np.ndarray) -> None:
    h = phash(sharp_img)
    assert len(h) == 16
    assert h == phash(sharp_img.copy())
