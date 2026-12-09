# ADR 0006: Job completion counted in Postgres, not with Dramatiq groups

**Status:** accepted · 2026-12-09

## Context
`finalize_job` must run exactly once, after the last `analyze_photo` of a job. Dramatiq offers
groups with a completion callback, but they need a result backend (more Redis state) and hide
the job's progress inside the queue.

## Decision
Each photo result is stored in one transaction that:

1. updates the photo row `WHERE id = :id AND status = 'pending'`, and only if a row changed,
2. runs `UPDATE jobs SET done = done + 1 ... RETURNING done, total`.

The call that sees `done == total` enqueues `finalize_job`. `prepare_job` inserts photos with
`ON CONFLICT DO NOTHING` and re-enqueues only pending rows.

## Consequences
- Redelivered or duplicated messages are no-ops; concurrent workers cannot both finalize
  (the row update is atomic). Covered by tests against a real Postgres, not SQLite.
- Progress is a plain `SELECT` (`GET /jobs/{id}` shows `done/total`).
- A worker killed mid-task is handled by the Redis broker requeueing its messages. A job stuck
  for another reason is visible via `jobs.updated_at`; alerting on it comes with M4.
