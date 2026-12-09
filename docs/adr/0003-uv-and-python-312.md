# ADR 0003: Python 3.12 managed by uv

**Status:** accepted · 2026-12-09

## Context
The pipeline depends on native wheels (MediaPipe, OpenCV, rawpy) that must exist for
macOS arm64 (development) and Linux amd64/arm64 (CI, containers). Builds must be reproducible.

## Decision
- Pin Python to 3.12, the newest version every native dependency ships wheels for.
- Use `uv` for interpreter, virtualenv and a committed `uv.lock`; CI runs `uv sync --locked`.
- Tooling: ruff (lint + format), mypy `--strict`, pytest.

## Consequences
- One fast tool replaces pyenv + pip + pip-tools; the lock file makes CI and Docker images
  install exactly what was tested locally.
- Moving to 3.13 waits until MediaPipe publishes wheels for it.
