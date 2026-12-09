# ADR 0008: XMP export from the UI writes next to the photos, create-only

**Status:** accepted · 2026-12-09

## Context
In M3 the photographer culls in the cull UI **before** importing into Lightroom Classic.
Lightroom reads sidecars at import, so the corrected decisions must land as `<photo>.xmp` next
to each original. In M2 the photo folder is mounted read-only into every container, so the
services could not write anything there.

## Decision
- Only the api gets a second mount of the same folder, **writable**, at `/export`. Every read
  keeps going through `/photos:ro`; the worker stays read-only.
- `POST /jobs/{id}/export` writes one sidecar per photo from the effective decision (manual if
  set, else automatic) through the existing `write_xmp`, i.e. mode `"x"`.
- **Nothing is ever overwritten**, not even a sidecar an earlier export wrote (user decision).
  Existing files are skipped and listed. To export a corrected decision again, the photographer
  deletes that `.xmp` by hand. The UI says so before and after exporting.
- Errored photos without a manual decision are skipped, as in the CLI.

## Consequences
- One click from review to an import-ready folder; ADR 0001 and the CLAUDE.md hard rule stand.
- For the api, "never modifies originals" is guaranteed by code (create-only `.xmp`, writes only
  under `/export`) rather than by the filesystem. Tests pin that a foreign `.xmp` is left byte
  for byte. The worker keeps the filesystem-level guarantee.
- Re-exporting after a late correction needs a manual delete; accepted to keep the rule absolute.
