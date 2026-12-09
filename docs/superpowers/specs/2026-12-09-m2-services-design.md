# M2 — services design

Status: approach A chosen, builder check done, pending user approval · 2026-12-09

## Intent

M1 is a CLI that culls a folder in one process. M2 turns the same core into services so that:

- a job is submitted over HTTP and processed in the background by scalable workers,
- results live in a database the M3 UI can read and correct,
- previews/thumbnails are stored once and served to the UI,
- the whole stack starts with one command: `make up`.

This is a portfolio project for an AI DevOps role, so the services must be realistic (queue,
DB migrations, object storage, health checks, containers) while staying small enough to run
on one MacBook M1 with 16 GB RAM next to Lightroom.

## Goals

- `make up` starts api, worker, postgres, redis, seaweedfs (+ a one-shot migration) via
  docker compose; `make down` stops them.
- `POST /jobs {"path": "<folder relative to PHOTOS_DIR>"}` returns `202` with a job id;
  the folder is analysed in the background with the **same scoring and decision logic as the
  CLI** (identical labels and reasons for the same files and config).
- Job progress and per-photo results are queryable; a photo's decision can be overridden by
  hand without losing the automatic one.
- Thumbnail (400 px long edge) and preview (1600 px long edge) JPEGs per photo stored in
  SeaweedFS and served through the API.
- Green CI including tests against a real Postgres.

## Non-goals (M2)

- UI (M3), XMP export from the API (M3; the CLI keeps writing XMP), metrics/logs stack (M4),
  image publishing/Trivy/eval (M5), k3s/IaC (M6), Ollama (M7).
- Auth, multi-user, job cancellation, re-running a job in place (submit a new job instead).

## Anti-goals (failure even if it "works")

- Any write to the photo folder. Originals are mounted **read-only** (`:ro`); no code path may
  open a source file for writing.
- Any service reachable from outside the Mac. All published ports bind to `127.0.0.1`.
- A job that hangs forever because one photo or one task failed.
- Diverging logic between CLI and services (two implementations of series/decision).
- Dependencies that need an account, a key or payment.

## Constraints

- Hard rules from `CLAUDE.md` apply unchanged (originals untouchable, no photo data over the
  network beyond the local compose network, zero cost, English code/docs, TDD for logic).
- Runs on Docker Desktop on Apple Silicon: images must be `linux/arm64`-native (verified:
  mediapipe 1.3.0, opencv-contrib 5.1, rawpy 0.28 ship `manylinux aarch64` wheels).
- Python 3.12, uv, ruff, mypy strict — same toolchain as M1.

## Approaches considered (queue granularity)

| | A. One task per photo + finalize (chosen) | B. One queue per stage |
|---|---|---|
| Shape | `analyze_photo` does preview → metrics → thumbs; `finalize_job` does series + decisions | preview → quality → faces → finalize queues, images passed via SeaweedFS |
| Messages per photo | 1 | ~3–4 |
| Failure handling | retry one task | partial state between stages |
| Scaling | add worker processes | scale stages independently |

Chosen **A** (user decision). On a single 16 GB machine independent stage scaling buys
nothing, while B multiplies messages, intermediate storage and failure modes. Per-stage timing
will still be measured inside the task in M4.

## Architecture

```
curl / M3 UI ──HTTP──> api (FastAPI) ──enqueue──> redis ──> worker (Dramatiq) ×N
                         │   ▲                                  │
                         │   └──────── postgres <───────────────┤
                         └── S3 GET ──> seaweedfs <── S3 PUT ───┘
                                          /photos (PHOTOS_DIR, read-only) ──> worker
```

### Code layout

Subpackages of the existing `cull` package, one Docker image, different commands:

- `cull/api/` — FastAPI app, routers, request/response schemas.
- `cull/worker/` — Dramatiq broker setup and actors.
- `cull/db/` — SQLAlchemy 2 models, session factory; `alembic/` migrations at repo root.
- `cull/storage.py` — `Storage` protocol (`put(key, bytes)`, `get(key) -> bytes`), S3
  implementation (boto3 → SeaweedFS S3 gateway) and an in-memory one for tests.
- `cull/settings.py` — env-based settings (database URL, redis URL, S3 endpoint/bucket,
  photos root, config path, models dir).

Why one image: one lockfile, one build, one thing to scan in M5.

### Shared core (refactor, no behaviour change)

`pipeline.run` is split so series assignment + decisions become a pure function reused by the
CLI and `finalize_job`, e.g. `finalize(results: list[PhotoResult], cfg) -> list[PhotoResult]`.
The CLI output must stay byte-identical for the same input; existing tests guard this.
`discover`, `read_exif`, `load_preview`, `analyze` are reused as-is.

### Photo access

- `.env` sets `PHOTOS_DIR` (default `~/Pictures`); compose mounts it at `/photos:ro` into the
  worker (and the api, for path validation only).
- Jobs take a path relative to `/photos`. The API resolves it and rejects anything outside
  `/photos` (`..`, absolute paths, symlinks escaping the root) with `400`, and a missing or
  non-directory path with `404`.
- Thresholds: the **api** reads `CULL_CONFIG` (mounted `config.toml`, optional; defaults
  otherwise) once at startup; an invalid file makes the api fail to start, not a job fail
  later. The effective config is **snapshotted into the job row** at `POST /jobs`; workers use
  only the snapshot — changing config mid-job cannot mix thresholds.
- Face detection is always on in the services (as the CLI default). The worker refuses to start
  with `missing face models in /models — run: make models` when either model file is absent;
  `make up` depends on `make models`.

### Job lifecycle

Statuses: `queued → scanning → analyzing → finalizing → done`, or `failed`.

1. `POST /jobs` validates the path, inserts the job (`queued`, config snapshot), enqueues
   `prepare_job(job_id)`, returns `202 {"id": ...}`. It does not walk the folder itself, so the
   request stays fast for large folders.
2. `prepare_job`: status `scanning`; `discover()` the folder; `read_exif()` in batches (one
   exiftool call per 200 files, as the CLI); insert one `photos` row per file (`pending`,
   relative path, captured_at, orientation) with `ON CONFLICT (job_id, rel_path) DO NOTHING`;
   set `total`; status `analyzing`; enqueue `analyze_photo(photo_id)` for every row still
   `pending`. Safe to run twice. Empty folder → job goes straight to `done` with 0 photos.
3. `analyze_photo`: load preview with orientation → `analyze()` → metrics + phash; encode
   thumbnail and preview JPEGs and `put` them to storage; write metrics to the row.
4. Completion counter, in **one transaction**:
   `UPDATE photos SET status='done'|'error' ... WHERE id=:id AND status='pending'`; only if that
   updated a row: `UPDATE jobs SET done = done + 1 WHERE id=:job RETURNING done, total`. The
   task that sees `done == total` enqueues `finalize_job(job_id)`. The `status='pending'` guard
   makes retries and duplicate deliveries count once.
5. `finalize_job`: status `finalizing`; load all photo rows of the job; run the shared
   `finalize()`; write `series_id`, `best_in_series`, `label`, `reasons`; status `done`,
   `finished_at`.

Why a counter in Postgres rather than Dramatiq groups with a completion callback: groups need
a results backend in Redis; the counter is simpler and the job's state is a plain `SELECT`.

### Errors and retries

- A photo-level error (unreadable/corrupt file, no embedded JPEG — anything raised by
  preview/analysis) is **not retried**: the row is stored as `error` with
  `label=maybe`, `reasons=["error: <message>"]`, exactly as the CLI does, and it counts toward
  `done`.
- Infrastructure errors (DB, Redis, S3 unavailable) are retried by Dramatiq, max 2 retries with
  backoff. When retries are exhausted the photo is marked `error` and counted (failure
  callback), so the job still completes.
- `prepare_job` or `finalize_job` failing after retries sets the job to `failed` with an
  `error` message.
- A worker process that dies mid-task (OOM, `docker compose down`): Dramatiq's Redis broker
  requeues messages of dead workers; the `status='pending'` guard and the idempotent
  `prepare_job` make redelivery safe. No reaper in M2; `jobs.updated_at` is kept current so M4
  can alert on jobs stuck longer than a threshold.

### Data model (Postgres)

`jobs`: `id` uuid pk · `path` text (relative) · `status` · `total` int · `done` int ·
`config` jsonb (snapshot) · `error` text null · `created_at` · `updated_at` ·
`finished_at` null.

`photos`: `id` uuid pk · `job_id` fk · `rel_path` text (unique per job) · `captured_at` null ·
`orientation` int · `status` (`pending|done|error`) · metric columns as in `Metrics`
(`sharpness`, `highlights`, `shadows`, `faces`, `eyes_closed`, `face_sharpness` null) ·
`phash` text null · `series_id` int null · `best_in_series` bool · `label` (auto, null until
finalized) · `reasons` text[] · `error` text null · `thumb_key`, `preview_key` text null.

`overrides` (manual decisions, **tied to the file, not to a job** — user decision):
`photo_path` text pk (path relative to `/photos`, i.e. `job.path / rel_path`, normalized) ·
`label` · `updated_at`. A correction survives re-running the folder: a new job shows it
immediately, and in M5 the overrides are the ground truth the automatic labels are scored
against.

Effective label = override for the photo's `photo_path` if one exists, else `label`. Schema is created only by Alembic
migrations (a one-shot `migrate` compose service runs `alembic upgrade head` before api and
worker start).

### API

| Method | Path | Result |
|---|---|---|
| POST | `/jobs` | `202 {id}`; `400` bad path, `404` missing folder |
| GET | `/jobs` | list, newest first |
| GET | `/jobs/{id}` | status, total, done, counts per effective label |
| GET | `/photos?job_id=&label=&limit=&offset=` | page of photos; `label` filters the effective label |
| GET | `/photos/{id}` | one photo with metrics, auto + manual label, reasons |
| PATCH | `/photos/{id}` | body `{"manual_label": "keep"|"maybe"|"reject"|null}`; upserts the override for that photo's file, `null` deletes it |
| GET | `/photos/{id}/thumbnail`, `/photos/{id}/preview` | JPEG bytes proxied from storage; `404` if not generated |
| GET | `/healthz` | `200` when DB and Redis answer, `503` otherwise |

Swagger at `/docs` is the M2 demo surface. Photos expose `rel_path`, never absolute host paths.

### Worker runtime

- Face models (`make models` output) mounted read-only at `/models`; not baked into the image.
- One `FaceDetector` per worker process, created lazily and reused across tasks (loading the
  models per photo would dominate runtime).
- Dramatiq runs with `--threads 1` (MediaPipe/OpenCV objects are not shared across threads) and
  `--processes` from env, default 2 — sized for 16 GB.
- Image: `python:3.12-slim` multi-stage build with uv; system packages `libimage-exiftool-perl`,
  `libegl1`, `libgles2` plus whatever OpenCV needs at import (builder verifies, e.g. `libgl1`,
  `libglib2.0-0`); runs as a non-root user.

### Compose

Services: `postgres` (official image, named volume), `redis`, `seaweedfs` (single
`weed server -s3` container, named volume; bucket created on startup by the api/worker if
missing), `migrate` (one-shot), `api`, `worker`. Health checks on postgres/redis/seaweedfs;
api and worker wait for `migrate` to complete successfully. Ports published on `127.0.0.1`
only: api `8000`; others internal. Secrets for local Postgres/S3 come from `.env`
(`.env.example` committed, `.env` gitignored).

Makefile: `up` (build + start, detached), `down`, `logs`, `ps`.

### Testing

- Pure logic (path validation, counter/finalize decision, label override, shared `finalize`)
  — unit tests, TDD.
- Actors — Dramatiq `StubBroker` + worker in-process; storage in-memory.
- DB — real Postgres: tests read `CULL_TEST_DATABASE_URL`; CI provides it via a GitHub Actions
  `services: postgres` container. Locally they are skipped with a visible reason when the
  variable is unset. Not SQLite: the counter relies on Postgres row locking semantics.
- API — FastAPI `TestClient` against the test DB, storage in-memory, broker stubbed.
- CI (M2 scope) — existing lint/test job gains a `services: postgres` container; a second job
  builds the Docker image (no push) so a broken Dockerfile fails the PR. Multi-arch build,
  GHCR push and Trivy stay in M5.
- End-to-end — manual `make up` + `curl` on a folder of the user's photos; verify labels match
  the CLI on the same folder and originals' sha256 are unchanged.

### ADRs to add

- 0005 one task per photo + finalize (A vs B).
- 0006 job completion counter in Postgres instead of Dramatiq groups.
- 0007 api and worker as one package and one image.

## Decided by the user

- Queue granularity A.
- Manual overrides tied to the file (separate `overrides` table), not to the job.
- Photo access, job lifecycle, errors, code layout, testing approach (confirmed in conversation).

## Calls made after the builder check (assistant, not user)

- Worker death handled by broker redelivery + idempotent tasks; reaper deferred to M4 alerting.
- Missing face models → worker refuses to start; faces always on in services.
- api reads and snapshots the config; workers never read `config.toml`.
- CI in M2: Postgres-backed tests + image build without push.

## Left to the builder

- Exact library versions; SQLAlchemy sync vs async (sync is fine for this scale).
- JPEG quality for thumbnails/previews; storage key naming.
- Pagination defaults and max page size.
- How the failure callback is wired in Dramatiq.
- Exact OpenCV runtime system packages for the slim image.
