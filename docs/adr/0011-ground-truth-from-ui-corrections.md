# ADR 0011: Evaluation ground truth = UI corrections on exported folders

**Status:** accepted · 2026-12-11

## Context
To know how often cull is wrong we need the user's own decisions. The user has no
Lightroom-culled event with labels written to XMP. The only source is the corrections
(overrides) made in the review UI. A correction says "cull was wrong". But a photo without one
may be agreed with, or simply not looked at yet.

## Decision
- **Export = reviewed.**
  - Every successful XMP export sets `jobs.reviewed_at = now()`.
  - Re-exporting refreshes it, even when all sidecars already existed.
  - A failed export (unknown job, unfinished job) leaves it unset.
- **Truth.** Within reviewed folders, truth is the override if one exists, otherwise cull's own
  label: no correction means the user agreed.
- **One row per file.** Each file counts once, from its latest *reviewed* job (`DISTINCT ON
  photo_path`, newest `created_at`). A later unreviewed re-run never displaces it.
- **Errors left out.** Photos with no automatic label (analysis errors) are left out of the
  matrix and reported as a count.
- **The report.**
  - It lists **rescued rejects** first: cull said reject, the user said keep or maybe. That is
    the only error that can lose a photo.
  - Then **rejected keeps**, which cost review time, the confusion matrix, per-label
    precision/recall, and the overall agreement.
  - It reports only and never proposes thresholds. Tuning `config.toml` stays a human decision.
- **Local only.** `make eval` runs inside the api container and writes `out/eval-<date>.md`
  (gitignored). Real paths and results never reach the repo or CI.
- **CI.** The CI eval runs the real pipeline on a generated set with known answers. It fails on
  any rescued reject or if agreement drops below `eval/baseline.json`. This is a regression gate
  for the rules, not a measure of quality on real photos.

## Consequences
- Blind spot: exporting before the review is finished counts unreviewed photos as agreement,
  which inflates the numbers. The report cannot detect this.
- Only folders reviewed after M5 ships have `reviewed_at`; older exports are not counted until
  they are exported again.
