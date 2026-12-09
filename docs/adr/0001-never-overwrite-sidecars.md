# ADR 0001: Never overwrite existing XMP sidecars

**Status:** accepted · 2026-12-09

## Context
Lightroom Classic can write its own `.xmp` next to each RAW ("Save Metadata to Files"). Those
files may hold the photographer's ratings, labels and develop settings. The pipeline's core
promise is that the user's originals and their edits are never at risk.

## Decision
- By default sidecars go to `<out>/xmp/`, mirroring the input tree. Nothing is written into the
  photo folder. That folder belongs to the tool, so re-runs (e.g. after recalibrating
  thresholds) overwrite it.
- With `--sidecars`, `.xmp` files are written next to the photos, but only with exclusive-create
  (`open(path, "x")`). An existing file is left alone and counted as `skipped_exists`.
- Unreadable photos get no sidecar at all.

## Consequences
- Data loss from the pipeline is impossible by construction, not by convention.
- If a sidecar already exists, the decision is only in the report. Merging into existing XMP is
  a possible later feature.
