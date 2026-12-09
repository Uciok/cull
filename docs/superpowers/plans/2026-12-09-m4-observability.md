# M4 Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Metrics (Prometheus), provisioned Grafana dashboards with a stuck-job alert, and centralised JSON logs (Loki via Alloy) for the cull stack, all local.

**Architecture:** The app instruments itself. The worker exposes Dramatiq's multiprocess Prometheus metrics plus our own stage histograms and photo counters on `:9191`. The api gets HTTP metrics and a scrape-time collector that computes job, queue and decision gauges from Postgres and Redis at `/metrics`. structlog writes JSON to stdout, and Alloy ships every container's logs to Loki. Grafana is provisioned from files.

**Tech Stack:** prometheus-client, structlog, Dramatiq Prometheus middleware, Prometheus, Grafana, Loki, Grafana Alloy (pinned images), docker compose.

**Spec:** `docs/superpowers/specs/2026-12-09-m4-observability-design.md`

## Global Constraints

- Only Grafana is published, on `127.0.0.1:3000`, anonymous Admin; Prometheus, Loki and Alloy stay internal. Nothing leaves the Mac.
- No metric label that grows with photos (no `photo_id`, no paths). Per-photo detail goes to logs.
- Retention: Prometheus 15 days, Loki 7 days. Image versions pinned (no `latest`).
- `CULL_STUCK_AFTER_MINUTES` default 10. The alert `Zawieszona analiza` fires on `cull_jobs_stuck > 0` held for 5 minutes. It is shown in Grafana only, with no contact points.
- Stuck rule: active jobs = `queued|scanning|analyzing|finalizing`. `cull_jobs_stuck` = the number of active jobs if `max(jobs.updated_at)` over **all** jobs is older than the threshold, else 0.
- Decisions are counted over the latest finished (`done`) job of each `jobs.path`. Corrections = overrides whose label differs from that photo's automatic label.
- `cull.pipeline` gets no metrics code. TDD for every collector, timing and logging behaviour; `make lint` and `make test` stay green.

## Review Focus

1. Postgres or Redis down during a scrape → `/metrics` still returns 200 and `cull_metrics_source_up{source}` is 0. Test in Task 3.
2. Two worker processes → counters and histograms aggregate across processes rather than overwriting each other. Check in Task 4 e2e (two processes, sum equals photos analysed).
3. The same folder analysed twice → decisions counted once (latest finished job). Test in Task 3.
4. Jobs queued while the worker is stopped → `cull_jobs_stuck` > 0 after the threshold. Unit test in Task 3; Task 4 e2e stops the worker.
5. Plain-text third-party log lines (MediaPipe, Dramatiq) → still in Loki, and the logs dashboard doesn't error on them. Check in Task 4 e2e.

---

### Task 1: Structured JSON logging

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (add `structlog`, `prometheus-client`)
- Create: `src/cull/logs.py`
- Test: `tests/test_logs.py`

**Interfaces:**
- Produces: `configure_logging(service: str, stream: TextIO = sys.stdout) -> None`.
  - structlog with contextvars, ISO `ts`, `level`, `event`, `logger`, `service`, JSON renderer, one object per line.
  - Stdlib logging (uvicorn, alembic) is routed through the same renderer.
  - Idempotent.
- Produces: `get_logger(name: str) -> structlog.stdlib.BoundLogger`, and `bind(**kv)` / `unbind(*keys)` as thin wrappers over `structlog.contextvars`.

- [ ] **Step 1: Failing tests**

```python
def test_json_line_with_bound_context(capsys-like StringIO):
    configure_logging("worker", stream=buf); bind(job_id="j1"); get_logger("t").info("photo_analyzed", ms=12)
    line = json.loads(buf.getvalue().splitlines()[-1])
    assert line["event"] == "photo_analyzed" and line["job_id"] == "j1" and line["ms"] == 12 and line["service"] == "worker" and line["level"] == "info" and "ts" in line
def test_stdlib_logging_is_json(): logging.getLogger("uvicorn.error").warning("x") → JSON with event "x", level "warning"
def test_unbind_removes_context()
```

- [ ] **Step 2:** `uv run pytest tests/test_logs.py` → FAIL (module missing).
- [ ] **Step 3:** implement.
- [ ] **Step 4:** pass + `make lint`.
- [ ] **Step 5:** `git commit -m "feat: add structured JSON logging"`

### Task 2: Worker metrics, stage timings, logs, scan heartbeat

**Files:**
- Create: `src/cull/metrics.py`
- Modify: `src/cull/worker/actors.py`, `src/cull/worker/main.py`, `src/cull/jobs.py`
- Test: `tests/test_worker.py`, `tests/test_jobs.py`, `tests/test_metrics.py`

**Interfaces:**
- Produces (`cull.metrics`), created lazily so Dramatiq's `PROMETHEUS_MULTIPROC_DIR` is set first in worker processes:
  - `STAGES = ("preview", "analysis", "faces", "thumbnails", "storage", "record")`.
  - `stage(name: str) -> ContextManager[None]` observes `cull_stage_seconds{stage}`. Histogram buckets: `0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30`.
  - `photo_processed(outcome: Literal["done", "error"]) -> None` increments `cull_photos_processed_total{outcome}`.
  - `TimedDetector(inner: FaceDetector)` wraps `.detect()` in `stage("faces")`.
- Produces (`cull.jobs`): `touch_job(s: Session, job_id: UUID) -> None` sets `updated_at = now()` and commits.
- Worker changes:
  - `prepare_job` calls `touch_job` after `discover()` and again after `read_exif()`.
  - `analyze_photo` wraps its steps in `stage(...)` and calls `photo_processed` after recording (an error outcome counts as `error`).
  - `analyze_photo_failed` counts as `error`.
  - Log events `job_prepared` (`photos`), `photo_analyzed` (`ms`, `outcome`), `photo_failed` (`error`), `job_finalized`, `job_failed`, with `job_id` / `photo_id` bound.
  - `cull.worker.main`: `configure_logging("worker")`; `broker.add_middleware(Prometheus())`; `main.py` wraps the detector factory in `TimedDetector`.

- [ ] **Step 1: Failing tests**

```python
def test_stage_records_histogram(): with stage("preview"): pass → REGISTRY.get_sample_value("cull_stage_seconds_count", {"stage": "preview"}) increased by 1
def test_unknown_stage_rejected(): stage("nope") raises ValueError
def test_worker_run_records_stages_and_outcomes(...):  # tests/test_worker.py, a 2-photo job with one corrupt file
    counts for stage preview == 2, thumbnails == 1, storage == 1, record == 2; photos_processed done +1, error +1
def test_touch_job_moves_updated_at(sessions): backdate updated_at by 1h → touch_job → newer than 1 minute ago
def test_prepare_touches_job_twice(monkeypatch spy on actors.touch_job): == 2 calls for a non-empty folder
```

- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** pass + lint.
- [ ] **Step 5:** `git commit -m "feat: instrument the worker with stage timings, outcomes and JSON logs"`

### Task 3: API `/metrics` — HTTP metrics and application collector

**Files:**
- Create: `src/cull/api/metrics.py`
- Modify: `src/cull/api/app.py`, `src/cull/api/main.py`, `src/cull/deps.py`, `src/cull/settings.py` (`stuck_after: timedelta` from `CULL_STUCK_AFTER_MINUTES`, default 10)
- Test: `tests/test_api_metrics.py` (Postgres), `tests/test_settings.py`

**Interfaces:**
- `Deps` gains `queue_lengths: Callable[[], dict[str, int]]`. Production reads Redis `LLEN` of Dramatiq's `default` queue and its delay queue (key names as used by the installed Dramatiq Redis broker; verify there). Tests inject a fake. Raising means Redis is down.
- Produces (`cull.api.metrics`):
  - `stuck_jobs(active: int, last_progress: datetime | None, now: datetime, after: timedelta) -> int`: a pure function implementing the stuck rule.
  - `AppCollector(deps: Deps, now: Callable[[], datetime] = utcnow)`: a prometheus_client custom collector yielding:
    - `cull_jobs{status}`;
    - `cull_jobs_stuck`;
    - `cull_queue_messages{queue}`;
    - `cull_photo_decisions{label,source}`;
    - `cull_overrides{label}`;
    - `cull_corrections{from_label,to_label}`;
    - `cull_metrics_source_up{source="postgres"|"redis"}`.
  - `install(app: FastAPI, deps: Deps) -> None` registers:
    - an HTTP middleware for `cull_http_requests_total{method,route,status}` and `cull_http_request_seconds{method,route}`, where `route` is the matched route template or `"unmatched"`, and `/metrics` and `/healthz` are skipped;
    - an access log line `request` with `method`, `route`, `status` and `ms`;
    - `GET /metrics` built on its own `CollectorRegistry` (HTTP metrics + `AppCollector`).
- The api entrypoint calls `configure_logging("api")` and runs uvicorn with `--no-access-log` (compose command).

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.parametrize(...) def test_stuck_jobs(): (2, now-11m, now, 10m) → 2; (2, now-9m, ...) → 0; (0, now-1h, ...) → 0; (1, None, ...) → 1
def test_decisions_count_latest_finished_job_per_folder(env):  # RF3
    folder analysed twice (3 photos each, latest: 2 keep 1 reject); override one keep → reject
    effective: keep 1, reject 2; auto: keep 2, reject 1; corrections{from_label="keep",to_label="reject"} == 1; overrides{label="reject"} == 1
def test_override_matching_auto_is_not_a_correction(env)
def test_jobs_by_status_and_stuck(env): a queued job backdated 11 min, no other jobs → cull_jobs_stuck 1   # RF4
def test_redis_down_keeps_scrape_alive(env): queue_lengths raises → 200, cull_metrics_source_up{source="redis"} 0, postgres gauges present   # RF1
def test_postgres_down_keeps_scrape_alive(): sessions factory raising OperationalError → 200, source_up{postgres} 0
def test_http_metrics_use_route_templates(env): GET /photos/<uuid> twice → requests_total{route="/photos/{photo_id}",status="200"} == 2; /metrics not counted
def test_access_log_is_json(env, capsys)
```

- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** pass + lint.
- [ ] **Step 5:** `git commit -m "feat: expose api /metrics with HTTP and application gauges"`

### Task 4: Observability stack in compose, dashboards, alert, end-to-end

**Files:**
- Create:
  - `deploy/compose/prometheus/prometheus.yml`
  - `deploy/compose/loki/config.yaml`
  - `deploy/compose/alloy/config.alloy`
  - `deploy/compose/grafana/provisioning/datasources/datasources.yaml`
  - `deploy/compose/grafana/provisioning/dashboards/dashboards.yaml`
  - `deploy/compose/grafana/provisioning/alerting/stuck.yaml`
  - `deploy/compose/grafana/dashboards/{przetwarzanie,decyzje,logi}.json`
- Modify:
  - `deploy/compose/compose.yaml`: services `prometheus`, `grafana` (`127.0.0.1:${GRAFANA_PORT:-3000}:3000`), `loki`, `alloy` (Docker socket mounted read-only), named volumes, `restart: unless-stopped`; worker env `dramatiq_prom_port=9191`; api command `--no-access-log`; `CULL_STUCK_AFTER_MINUTES`.
  - `.env.example` (`GRAFANA_PORT`, `CULL_STUCK_AFTER_MINUTES`).
  - `Makefile` (`up` prints the Grafana URL).

**Decisions:**
- Pin current stable tags at implementation time; record them in the compose file.
- Prometheus: scrape interval 15s, jobs `api` and `worker`, `--storage.tsdb.retention.time=15d`.
- Loki: single-binary filesystem config, `retention_period: 168h`.
- Alloy: `discovery.docker` → relabel the compose service label to `service` → `loki.source.docker` → `loki.write`.
- Grafana:
  - `GF_AUTH_ANONYMOUS_ENABLED=true`, `GF_AUTH_ANONYMOUS_ORG_ROLE=Admin`, `GF_AUTH_DISABLE_LOGIN_FORM=true`, analytics/update checks off.
  - Dashboards and the alert rule (uid `cull-stuck`, title `Zawieszona analiza`, for `5m`) provisioned, with no contact point.
  - The logs panel uses `| json` with a fallback so plain lines still show.

- [ ] **Step 1:** `docker run --rm -v ...prometheus.yml prom/prometheus:<tag> promtool check config` passes. `alloy fmt` on the config passes.
- [ ] **Step 2: End to end**
  - `make up` → all healthy.
  - Grafana API `/api/search` lists the 3 dashboards, and `/api/v1/provisioning/alert-rules` has `cull-stuck`.
  - Analyse a folder (the scratch copy approach from M3, or `~/Desktop` read-only analysis).
  - Prometheus `/api/v1/query`:
    - `sum(cull_photos_processed_total)` equals the photos analysed (RF2, with 2 worker processes);
    - `cull_stage_seconds_count` has all six stages;
    - `cull_photo_decisions` matches the UI counts.
  - Loki `query_range` `{service="worker"} |= "photo_analyzed"` returns lines, and `{service="worker"}` also returns plain MediaPipe lines (RF5).
  - Stop the worker, `POST /jobs`, and with `CULL_STUCK_AFTER_MINUTES=1` see `cull_jobs_stuck` ≥ 1 and the alert pending, then firing (RF4).
  - Restore and `make down`.
- [ ] **Step 3:** `git commit -m "build: add Prometheus, Grafana, Loki and Alloy with provisioned dashboards and alert"`

### Task 5: CI checks and docs

**Files:**
- Modify:
  - `.github/workflows/ci.yml`: new job `observability-config` runs `promtool check config` and `alloy fmt` in their pinned images, and `python -m json.tool` on each dashboard.
  - `README.md`: an "Observability" section with Grafana URL, dashboards, alert and how to find a job's logs.
  - `CLAUDE.md`: metrics and labels rules, where configs live.
- Create: `docs/adr/0009-self-instrumented-metrics.md` (app-computed gauges vs exporters; the system-wide stuck rule; no per-photo labels).

- [ ] **Step 1:** write; push; CI green on all jobs (observed on the PR).
- [ ] **Step 2:** `git commit -m "ci: validate observability configs; docs: observability and ADR 0009"`
