# cull — project conventions

Local photo-culling pipeline (Sony ARW -> keep/maybe/reject -> Lightroom Classic XMP).
Roadmap and decisions: `docs/adr/`, milestone plans in `docs/superpowers/plans/`.

## Hard rules
- Originals are never modified, moved or deleted. Open source files read-only.
- Never overwrite an existing `.xmp` (always open with mode `"x"`).
- No network calls with photo data. No paid APIs/services, nothing requiring registration.
- No photos of people in the repo. Tests generate synthetic images at runtime.
- Thresholds live in config (`config.example.toml`), never hard-coded in logic.

## Conventions
- English for code, comments, commits, docs. Conventional Commits, small commits.
- TDD for scoring and decision logic: failing test first.
- Python 3.12 via `uv`; `src/` layout; pure functions for scoring, thin adapters for I/O
  (rawpy, exiftool, YuNet/MediaPipe).
- Decision reasons are human-readable with numbers, e.g. `sharpness 12.3 < 40.0`.

## Commands
- `make install` — sync deps
- `make test` — pytest
- `make lint` — ruff + ruff format --check + mypy (strict)
- `make models` — download the face models, YuNet + MediaPipe (once)
