from cull.config import Thresholds
from cull.decide import decide
from cull.models import Label, Metrics

# Explicit values so the rules are tested independently of the shipped defaults.
T = Thresholds(sharpness_reject=40.0, sharpness_maybe=100.0)


def m(
    sharpness: float = 500.0,
    highlights: float = 0.0,
    shadows: float = 0.0,
    faces: int = 0,
    eyes_closed: int = 0,
) -> Metrics:
    return Metrics(sharpness, highlights, shadows, faces, eyes_closed)


def test_reject_blurry() -> None:
    d = decide(m(sharpness=12.34), T)
    assert d.label is Label.REJECT
    assert d.reasons == ("sharpness 12.3 < 40.0",)


def test_reject_highlights() -> None:
    d = decide(m(highlights=0.07), T)
    assert d.label is Label.REJECT
    assert d.reasons == ("highlights 7.0% > 5.0%",)


def test_reject_shadows() -> None:
    d = decide(m(shadows=0.412), T)
    assert d.label is Label.REJECT
    assert d.reasons == ("shadows 41.2% > 30.0%",)


def test_reject_all_eyes_closed() -> None:
    d = decide(m(faces=2, eyes_closed=2), T)
    assert d.label is Label.REJECT
    assert d.reasons == ("eyes closed 2/2",)


def test_maybe_some_eyes_closed() -> None:
    d = decide(m(faces=3, eyes_closed=1), T)
    assert d.label is Label.MAYBE
    assert d.reasons == ("eyes closed 1/3",)


def test_maybe_soft() -> None:
    d = decide(m(sharpness=72.0), T)
    assert d.label is Label.MAYBE
    assert d.reasons == ("sharpness 72.0 < 100.0",)


def test_maybe_duplicate() -> None:
    d = decide(m(), T, duplicate_of="DSC01234")
    assert d.label is Label.MAYBE
    assert d.reasons == ("series: best is DSC01234",)


def test_keep_ok() -> None:
    d = decide(m(), T)
    assert d.label is Label.KEEP
    assert d.reasons == ("ok",)


def test_most_severe_wins() -> None:
    d = decide(m(sharpness=10.0), T, duplicate_of="X")
    assert d.label is Label.REJECT
    assert d.reasons == ("sharpness 10.0 < 40.0", "series: best is X")


def test_boundary_equal_threshold_is_not_reject() -> None:
    d = decide(m(sharpness=40.0), T)
    assert d.label is Label.MAYBE
