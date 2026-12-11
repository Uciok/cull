"""How cull's automatic labels compare with the user's decisions. Pure: no I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cull.models import Label

LABELS = (Label.KEEP, Label.MAYBE, Label.REJECT)


@dataclass(frozen=True)
class Pair:
    """One file: what cull said, what the user decided, and cull's reasons."""

    path: str
    auto: Label
    truth: Label
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class EvalReport:
    matrix: dict[Label, dict[Label, int]]  # matrix[auto][truth]
    precision: dict[Label, float | None]  # None when cull never said that label
    recall: dict[Label, float | None]  # None when the user never said that label
    agreement: float | None  # None when there is nothing to compare
    rescued_rejects: list[Pair]  # cull: reject, user: keep or maybe (could lose a photo)
    rejected_keeps: list[Pair]  # cull: keep, user: reject (costs review time)
    total: int
    errors: int  # photos left out: no automatic label
    folders: int  # reviewed folders counted


def _ratio(n: int, d: int) -> float | None:
    return n / d if d else None


def evaluate(pairs: Sequence[Pair], errors: int = 0, folders: int = 0) -> EvalReport:
    matrix = {a: dict.fromkeys(LABELS, 0) for a in LABELS}
    for p in pairs:
        matrix[p.auto][p.truth] += 1
    total = len(pairs)
    return EvalReport(
        matrix=matrix,
        precision={x: _ratio(matrix[x][x], sum(matrix[x].values())) for x in LABELS},
        recall={x: _ratio(matrix[x][x], sum(matrix[a][x] for a in LABELS)) for x in LABELS},
        agreement=_ratio(sum(matrix[x][x] for x in LABELS), total),
        rescued_rejects=[
            p for p in pairs if p.auto is Label.REJECT and p.truth is not Label.REJECT
        ],
        rejected_keeps=[p for p in pairs if p.auto is Label.KEEP and p.truth is Label.REJECT],
        total=total,
        errors=errors,
        folders=folders,
    )


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _pair_table(pairs: list[Pair]) -> list[str]:
    if not pairs:
        return ["None.", ""]
    lines = ["| file | cull | you | cull's reasons |", "|---|---|---|---|"]
    lines += [
        f"| {_cell(p.path)} | {p.auto} | {p.truth} | {_cell('; '.join(p.reasons))} |" for p in pairs
    ]
    return [*lines, ""]


def to_markdown(r: EvalReport, title: str) -> str:
    out = [f"# {title}", ""]
    if r.total == 0:
        out += [f"No reviewed folders yet ({r.errors} errors). Export a folder from the UI "
                "after reviewing it, then run the evaluation again.", ""]  # fmt: skip
        return "\n".join(out)
    out += [f"{r.folders} folders · {r.total} files · {r.errors} errors left out", ""]
    out += ["## Rescued rejects (cull: reject, you: keep/maybe)", ""]
    out += _pair_table(r.rescued_rejects)
    out += ["## Rejected keeps (cull: keep, you: reject)", ""]
    out += _pair_table(r.rejected_keeps)
    out += ["## Confusion matrix (rows: cull, columns: you)", ""]
    out += ["| cull \\ you | " + " | ".join(LABELS) + " |", "|---|---|---|---|"]
    out += [f"| {a} | " + " | ".join(str(r.matrix[a][t]) for t in LABELS) + " |" for a in LABELS]
    out += ["", "| label | precision | recall |", "|---|---|---|"]
    out += [f"| {x} | {_pct(r.precision[x])} | {_pct(r.recall[x])} |" for x in LABELS]
    out += ["", f"**Agreement: {_pct(r.agreement)}**", ""]
    return "\n".join(out)
