# ADR 0005: One queue task per photo, plus one finalize task per job

**Status:** accepted · 2026-12-09

## Context
M2 moves analysis onto a Redis queue with Dramatiq workers. Two shapes were considered:

- **A.** `analyze_photo` runs the whole per-photo pipeline (preview → metrics → thumbnails);
  `finalize_job` runs series grouping and decisions once all photos are in.
- **B.** One queue per stage (preview → quality → faces → finalize), passing images between
  stages through object storage.

Series grouping needs every photo of a job at once, so a finalize step exists in both.

## Decision
A. One message per photo, retried as a unit. Photo-level failures (unreadable file) become
`maybe` with an `error:` reason immediately; infrastructure failures (DB, S3) are retried twice
and then counted as errors too, so a job always finishes.

## Consequences
- 1 message per photo instead of ~4; no intermediate images in storage; one place to retry.
- Stages cannot be scaled independently. On a single 16 GB Mac that buys nothing; add worker
  processes instead (`WORKER_PROCESSES`).
- Per-stage timings are still wanted for M4 and will be measured inside the task.
