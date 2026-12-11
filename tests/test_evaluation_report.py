from cull.evaluation.report import Pair, evaluate, to_markdown
from cull.models import Label

K, M, R = Label.KEEP, Label.MAYBE, Label.REJECT


def _pairs() -> list[Pair]:
    return [
        Pair("a.ARW", K, K, ("ok",)),
        Pair("b.ARW", K, R, ("ok",)),
        Pair("c.ARW", R, K, ("sharpness 4.0 < 10.0",)),
        Pair("d.ARW", R, M, ("shadows 40.0% > 30.0%",)),
        Pair("e.ARW", M, M, ("series: best is a",)),
    ]


def test_matrix_counts() -> None:
    r = evaluate(_pairs())
    assert r.matrix[K][R] == 1
    assert r.matrix[R][M] == 1
    assert r.matrix[M][K] == 0
    assert all(len(row) == 3 for row in r.matrix.values()) and len(r.matrix) == 3
    assert r.total == 5


def test_precision_recall_agreement() -> None:
    r = evaluate(_pairs())
    assert r.precision[K] == 0.5 and r.recall[K] == 0.5
    assert r.precision[M] == 1.0 and r.recall[M] == 0.5
    assert r.precision[R] == 0.0 and r.recall[R] == 0.0
    assert r.agreement == 0.4


def test_rescued_rejects_and_rejected_keeps() -> None:
    r = evaluate(_pairs())
    assert [p.path for p in r.rescued_rejects] == ["c.ARW", "d.ARW"]
    assert [p.path for p in r.rejected_keeps] == ["b.ARW"]


def test_empty_report() -> None:
    r = evaluate([])
    assert r.agreement is None and r.total == 0
    assert all(v is None for v in r.precision.values())
    assert all(v is None for v in r.recall.values())
    assert "No reviewed folders" in to_markdown(r, "cull evaluation")


def test_markdown_lists_rescued_with_reasons() -> None:
    md = to_markdown(evaluate(_pairs()), "cull evaluation")
    assert "c.ARW" in md and "sharpness 4.0 < 10.0" in md
    assert md.index("Rescued rejects") < md.index("Rejected keeps")


def test_markdown_escapes_pipe() -> None:
    md = to_markdown(evaluate([Pair("a|b.ARW", R, K, ("x",))]), "t")
    assert "a\\|b.ARW" in md


def test_markdown_header_counts() -> None:
    md = to_markdown(evaluate(_pairs(), errors=2, folders=3), "t")
    assert "3 folders" in md and "5 files" in md and "2 errors" in md
