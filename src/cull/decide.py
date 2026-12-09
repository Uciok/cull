"""Keep / maybe / reject rules. Pure: metrics + thresholds in, decision with reasons out."""

from __future__ import annotations

from cull.config import Thresholds
from cull.models import Decision, Label, Metrics

_SEVERITY = {Label.KEEP: 0, Label.MAYBE: 1, Label.REJECT: 2}


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def decide(m: Metrics, t: Thresholds, duplicate_of: str | None = None) -> Decision:
    """Evaluate every rule; the most severe label wins and all reasons are kept in order."""
    findings: list[tuple[Label, str]] = []

    if m.sharpness < t.sharpness_reject:
        findings.append((Label.REJECT, f"sharpness {m.sharpness:.1f} < {t.sharpness_reject:.1f}"))
    if m.highlights > t.highlights_reject:
        findings.append(
            (Label.REJECT, f"highlights {_pct(m.highlights)} > {_pct(t.highlights_reject)}")
        )
    if m.shadows > t.shadows_reject:
        findings.append((Label.REJECT, f"shadows {_pct(m.shadows)} > {_pct(t.shadows_reject)}"))
    if m.faces > 0 and m.eyes_closed == m.faces:
        findings.append((Label.REJECT, f"eyes closed {m.eyes_closed}/{m.faces}"))
    elif 0 < m.eyes_closed < m.faces:
        findings.append((Label.MAYBE, f"eyes closed {m.eyes_closed}/{m.faces}"))
    if t.sharpness_reject <= m.sharpness < t.sharpness_maybe:
        findings.append((Label.MAYBE, f"sharpness {m.sharpness:.1f} < {t.sharpness_maybe:.1f}"))
    if duplicate_of is not None:
        findings.append((Label.MAYBE, f"series: best is {duplicate_of}"))

    if not findings:
        return Decision(Label.KEEP, ("ok",))
    label = max((f[0] for f in findings), key=_SEVERITY.__getitem__)
    return Decision(label, tuple(reason for _, reason in findings))
