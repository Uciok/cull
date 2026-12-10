# ADR 0009: The app computes its own metrics; "stuck" is system-wide

**Status:** accepted · 2026-12-10

## Context
M4 adds Prometheus, Grafana, Loki and Alloy. Technical metrics come from Dramatiq's middleware
and our HTTP middleware. Application metrics (jobs by status, decisions, corrections, queue
length, stuck jobs) could come either from off-the-shelf exporters (`postgres_exporter` with
SQL in YAML, `redis_exporter`) or from our own code.

## Decision
- The api serves `/metrics` with a scrape-time collector (`cull.api.metrics.AppCollector`) that
  computes the application gauges from Postgres and Redis. The definitions are Python with
  pytest tests against a real Postgres, not SQL in an exporter config.
- The worker serves Dramatiq's metrics plus `cull_stage_seconds{stage}` and
  `cull_photos_processed_total{outcome}` on `:9191`, aggregated across processes.
  `prometheus_client` is imported lazily there, after Dramatiq sets the multiprocess directory.
- **Stuck** = active jobs (`queued|scanning|analyzing|finalizing`) while `max(jobs.updated_at)`
  over all jobs is older than `CULL_STUCK_AFTER_MINUTES`. It is system-wide because retried
  photos of one job wait behind the next job's photos in the shared FIFO queue. It includes
  `queued`, so a dead worker is caught. `prepare_job` refreshes `updated_at` while scanning.
- Decisions and corrections are counted over the latest finished job of each folder.
- No metric label carries a photo id or path. Per-photo detail is in the JSON logs (`job_id`,
  `photo_id`).
- The alert is shown in Grafana only, with no contact point (nothing leaves the Mac).

## Consequences
- No extra exporter containers; the scrape never fails when Postgres or Redis is down
  (`cull_metrics_source_up` says which source is missing).
- Each scrape runs a few aggregate queries. That is negligible at local scale; revisit (cache or
  recording rules) if libraries grow to millions of photos.
