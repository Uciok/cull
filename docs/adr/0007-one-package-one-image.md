# ADR 0007: API and worker in one package and one image

**Status:** accepted · 2026-12-09

## Context
The roadmap sketched separate `services/api` and `services/worker` folders. Both need the same
scoring core (`cull.pipeline`, `cull.jobs`), the same DB models and the same settings.

## Decision
`cull.api` and `cull.worker` are subpackages of `cull`. One Dockerfile builds one image; compose
runs it with different commands (`uvicorn ...`, `dramatiq ...`, `alembic upgrade head`).
Face models and photos are mounted, never baked in.

## Consequences
- One lockfile, one build, one image to scan and publish in M5.
- The api image carries MediaPipe/OpenCV it never uses (image ≈ 1.6 GB). Acceptable locally;
  revisit with a slimmer api target if image size starts to matter in CI or on k3s (M6).
