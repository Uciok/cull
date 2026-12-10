# M4 — observability design

Status: approaches chosen, builder check done, pending user approval · 2026-12-09

## Intent

The stack (api, Dramatiq workers, Postgres, Redis, SeaweedFS, UI) runs on one MacBook. Today
the only way to see what it is doing is `make logs` and the UI's progress counter. M4 adds what
a production service would have:

- metrics in Prometheus: throughput, time per analysis stage, queue length, decisions;
- dashboards in Grafana, provisioned from the repo;
- logs from every container in one place: Loki, collected by Grafana Alloy, structured JSON
  from our services;
- an alert when a job stops making progress (promised in M2, ADR 0006).

It is a portfolio piece for an AI DevOps role, so the instrumentation must be real, tested code.
It must also stay small enough for 16 GB RAM next to Lightroom.

## Goals

- After `make up`, Grafana at `127.0.0.1:3000` shows ready dashboards with no clicking or login.
- Worker metrics:
  - Dramatiq's own metrics: messages, failures, retries, duration, in progress.
  - Per-stage timings of `analyze_photo`.
  - Photos processed, by outcome.
- API `/metrics`: HTTP metrics plus application gauges computed from Postgres and Redis on each
  scrape: jobs by status, stuck jobs, queue length, decisions by label, manual corrections.
- Logs of all containers searchable in Grafana. api and worker log JSON with `job_id` /
  `photo_id` fields where known.
- Alert `Zawieszona analiza`: work is waiting but the whole system has made no progress for 10
  minutes. It is visible in Grafana only.

## Non-goals

- Notifications outside Grafana: no e-mail, push or desktop (user decision).
- Tracing (OpenTelemetry), uptime checks, Postgres/Redis/SeaweedFS internals (no
  `postgres_exporter` / `redis_exporter`).
- Long-term storage or HA of the observability stack.

## Anti-goals

- Any data leaving the Mac. Grafana, Prometheus and Loki are local, and only Grafana is
  published, on `127.0.0.1`. Logs may contain folder and file names; they stay local.
- High-cardinality labels that grow with photos (no `photo_id` or path labels on metrics). Those
  belong in logs.
- Business definitions such as "stuck" or "reject share" written as untested SQL or PromQL only.
- A noticeably slower analysis. Instrumentation overhead must be negligible next to the
  per-photo work, which takes seconds.

## Constraints

- Zero cost, open source, pinned image versions; RAM budget for the four new containers
  about 0.8 GB.
- Compose stack and conventions from M2/M3, and the CLAUDE.md rules (TDD for logic, English code).

## Approaches considered

**Alert delivery:**

| | Choice |
|---|---|
| A. Shown in Grafana only | **chosen** |
| B. macOS notification via a local receiver | |
| C. Push via the public ntfy.sh | |

Long analyses are already followed in the UI. B adds moving parts. C sends folder names off the
machine.

**Where application metrics come from:**

| | A. Our api's `/metrics` (chosen) | B. `postgres_exporter` + `redis_exporter` |
|---|---|---|
| Logic | Python, unit-tested with pytest | SQL in exporter YAML, untested |
| Containers | none extra | two extra |
| Story | the app instruments itself | metrics bolted on from outside |

**User chose A.** Querying Postgres directly from Grafana was ruled out: alerts and panels would
have two sources of truth.

## Design

### New services (compose)

| Service | Image (pinned) | Published | Notes |
|---|---|---|---|
| prometheus | `prom/prometheus` | no | scrapes `api:8000/metrics` and `worker:9191`; 15-day retention |
| grafana | `grafana/grafana` | `127.0.0.1:3000` | anonymous access with Admin role (local only, no auth by design); datasources, dashboards and alert rules provisioned from `deploy/compose/grafana/` |
| loki | `grafana/loki` | no | single binary, filesystem storage, 7-day retention |
| alloy | `grafana/alloy` | no | reads container logs through the Docker socket (read-only); labels `service` (compose service name) and `container`; ships to Loki |

All four get `restart: unless-stopped` and named volumes where they store data. `make up` prints
the Grafana URL.

### Worker metrics

- Dramatiq's Prometheus middleware, exposed on `:9191` and aggregated across worker processes
  (multiprocess mode).
- `cull_stage_seconds{stage}`: a histogram around each step of `analyze_photo`.
  - Stages: `preview` (load_preview), `analysis` (the whole `analyze()`), `faces` (detector
    calls inside it), `thumbnails` (render both JPEGs), `storage` (S3 puts), `record` (DB
    transaction).
  - Buckets suited to 10 ms–30 s.
  - Faces are timed by wrapping the detector in the worker, so `cull.pipeline` stays free of
    metrics code.
- `cull_photos_processed_total{outcome="done"|"error"}`. Photos per minute is `rate()` of it.

### API metrics (`GET /metrics`, Prometheus text format)

- HTTP: `cull_http_requests_total{method,route,status}` and
  `cull_http_request_seconds{method,route}`. `route` is the route template (`/photos/{photo_id}`),
  never the raw path. `/metrics` and `/healthz` are excluded.
- Collected on each scrape by a custom collector, all as gauges:
  - `cull_jobs{status}`: jobs per status.
  - `cull_jobs_stuck`: the number of active jobs (`queued|scanning|analyzing|finalizing`) when
    **no job at all** has made progress for `CULL_STUCK_AFTER_MINUTES` (default 10), i.e.
    `max(jobs.updated_at)` over all jobs is older than the threshold; otherwise 0.
    - System-wide on purpose: retried photos of job A wait in the shared FIFO queue behind job B.
      Job A alone looks idle while the system is healthy.
    - `queued` counts, so a dead worker (jobs never leave the queue) fires the alert.
    - `prepare_job` refreshes `jobs.updated_at` after `discover()` and again after `read_exif()`,
      so scanning a large folder is progress too. No migration is needed: the column exists.
  - `cull_queue_messages{queue}`: Dramatiq queue lengths in Redis, including the delay queue.
  - `cull_photo_decisions{label, source="auto"|"effective"}`: decisions in the **latest finished
    job of each folder** (`jobs.path`), so re-analysing a folder never double-counts.
    "effective" applies the overrides.
  - `cull_overrides{label}`: every manual decision stored (rows of `overrides`).
  - `cull_corrections{from_label, to_label}`: manual decisions that **disagree** with the
    automatic label. Counted over the same set of photos (latest finished job per folder), and
    only where `override.label != photo.label`. This is the set M5 evaluates against.
- If Postgres or Redis is down during a scrape, the collector skips those gauges and sets
  `cull_metrics_source_up{source}` to 0. The scrape itself never fails.

### Logs

- structlog in api and worker, JSON to stdout: `ts`, `level`, `event`, `logger`, plus context
  fields.
- Worker events:
  - `job_prepared` with `job_id` and `photos`;
  - `photo_analyzed` with `job_id`, `photo_id`, `ms` and `outcome`;
  - `photo_failed` with `error`;
  - `job_finalized` and `job_failed`.
- API: one access-log line per request (method, route, status, ms). Uvicorn's default access log
  is replaced so there are no duplicate lines. Export logs `xmp_exported` with the counts.
- Third-party logs (MediaPipe, Dramatiq) stay as they are; Alloy collects them as plain text.

### Dashboards (provisioned, Polish titles)

1. **Przetwarzanie:** photos/min, active jobs, queue length, p50/p95 per stage, failures and
   retries, worker processes busy.
2. **Decyzje:** share of keep/maybe/reject (auto vs effective), manual corrections, stuck jobs.
3. **Logi:** Loki panel over api and worker, with variables for `service` and free text (e.g. a
   job id).

### Alert

Grafana-managed rule `Zawieszona analiza`: `cull_jobs_stuck > 0` for 5 minutes. It is visible
in Grafana's alert list and on the Decyzje dashboard. There is no contact point beyond Grafana's
default.

### Testing

- pytest:
  - collector gauges against the test Postgres, including stuck detection with a backdated
    `updated_at` and decision counts with overrides;
  - collector behaviour when Redis is unreachable;
  - the HTTP middleware's route-template labels;
  - stage timings recorded by a worker run on StubBroker;
  - structlog output is one JSON object per line with the bound `job_id`.
- End to end:
  - `make up`, then analyse a folder;
  - Prometheus answers `cull_photos_processed_total` and `cull_stage_seconds`;
  - Grafana lists the three dashboards and the alert rule;
  - Loki returns `photo_analyzed` lines for the job;
  - backdating a job's `updated_at` makes the alert fire.

## Decided by the user

- Alerts are shown in Grafana only.
- Application metrics come from our own instrumented code: the api `/metrics` and the worker.

## Assistant's calls

- Grafana anonymous Admin on localhost (consistent with no auth anywhere; nothing published
  beyond 127.0.0.1).
- Prometheus and Loki are not published to the host; reach them through Grafana's Explore.
- Retention: 15 days for metrics, 7 days for logs.
- Stuck threshold 10 minutes (env-configurable), plus 5 minutes pending before the alert fires.
- After the builder check:
  - "Stuck" is system-wide and includes `queued`; scanning refreshes progress.
  - Decisions are counted per folder's latest finished job.
  - Corrections, meaning disagreements with the automatic label, are their own metric.

## Left to the builder

- Exact pinned versions, panel layout, histogram buckets within the stated range.
- How the Dramatiq multiprocess directory is wired for our custom worker metrics.
- Alloy pipeline details.
