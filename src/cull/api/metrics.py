"""The api's /metrics: HTTP metrics plus application gauges computed on each scrape.

Business definitions live here as tested code (ADR 0009):
- stuck: work is waiting (an active job exists) but no job at all has made progress for the
  threshold. System-wide on purpose: retried photos of one job wait in the shared FIFO queue
  behind the next job's photos, and a dead worker leaves jobs `queued` forever.
- decisions and corrections: each file counted once, from its latest finished analysis, so
  re-analysing a folder (or a subfolder of one) never double-counts.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.exposition import generate_latest
from prometheus_client.registry import Collector
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from starlette.middleware.base import RequestResponseEndpoint

from cull.db import Job, Override, Photo
from cull.deps import Deps
from cull.logs import get_logger

ACTIVE = ("queued", "scanning", "analyzing", "finalizing")
SKIPPED_ROUTES = {"/metrics", "/healthz"}

log = get_logger("cull.api")


def stuck_jobs(active: int, last_progress: datetime | None, now: datetime, after: timedelta) -> int:
    """Active jobs count as stuck only when nothing anywhere progressed for `after`."""
    if active == 0:
        return 0
    if last_progress is None or now - last_progress > after:
        return active
    return 0


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AppCollector(Collector):
    def __init__(self, deps: Deps, now: Callable[[], datetime] = _utcnow) -> None:
        self.deps = deps
        self.now = now

    def collect(self) -> Iterator[Metric]:
        up = GaugeMetricFamily(
            "cull_metrics_source_up",
            "Whether a metrics source answered this scrape.",
            labels=["source"],
        )
        try:
            with self.deps.sessions() as s:
                families = list(self._from_postgres(s))
        except Exception as e:  # never fail the scrape: report the source as down instead
            log.warning("metrics_source_down", source="postgres", error=str(e))
            up.add_metric(["postgres"], 0)
        else:
            up.add_metric(["postgres"], 1)
            yield from families

        try:
            queues = self.deps.queue_lengths()
        except Exception as e:
            log.warning("metrics_source_down", source="redis", error=str(e))
            up.add_metric(["redis"], 0)
        else:
            up.add_metric(["redis"], 1)
            q = GaugeMetricFamily(
                "cull_queue_messages", "Messages waiting in the task queues.", labels=["queue"]
            )
            for name, length in sorted(queues.items()):
                q.add_metric([name], length)
            yield q
        yield up

    def _from_postgres(self, s: Session) -> Iterator[Metric]:
        jobs = GaugeMetricFamily("cull_jobs", "Jobs by status.", labels=["status"])
        by_status = dict(s.execute(select(Job.status, func.count()).group_by(Job.status)).all())
        for status in (*ACTIVE, "done", "failed"):
            jobs.add_metric([status], by_status.get(status, 0))
        yield jobs

        active = sum(by_status.get(st, 0) for st in ACTIVE)
        last = s.scalar(select(func.max(Job.updated_at)))
        stuck = GaugeMetricFamily(
            "cull_jobs_stuck", "Active jobs while the whole system has made no progress."
        )
        stuck.add_metric([], stuck_jobs(active, last, self.now(), self.deps.settings.stuck_after))
        yield stuck

        # Each file once, from its most recent finished analysis: re-running a folder, or
        # analysing "2024" and then "2024/trip", never counts the same photo twice.
        latest_per_file = (
            select(Photo.id)
            .join(Job, Job.id == Photo.job_id)
            .where(Job.status == "done", Photo.label.is_not(None))
            .ext(distinct_on(Photo.photo_path))
            .order_by(Photo.photo_path, Job.created_at.desc())
        )
        photos = (
            select(Photo.label.label("auto"), Override.label.label("manual"))
            .outerjoin(Override, Override.photo_path == Photo.photo_path)
            .where(Photo.id.in_(latest_per_file))
            .subquery()
        )
        decisions = GaugeMetricFamily(
            "cull_photo_decisions",
            "Decisions per file, from its latest finished analysis.",
            labels=["label", "source"],
        )
        auto: dict[str, int] = dict(
            s.execute(select(photos.c.auto, func.count()).group_by(photos.c.auto)).all()
        )
        effective_expr = func.coalesce(photos.c.manual, photos.c.auto)
        effective: dict[str, int] = dict(
            s.execute(select(effective_expr, func.count()).group_by(effective_expr)).all()
        )
        for label in ("keep", "maybe", "reject"):
            decisions.add_metric([label, "auto"], auto.get(label, 0))
            decisions.add_metric([label, "effective"], effective.get(label, 0))
        yield decisions

        corrections = GaugeMetricFamily(
            "cull_corrections",
            "Manual decisions that disagree with the automatic one.",
            labels=["from_label", "to_label"],
        )
        rows = s.execute(
            select(photos.c.auto, photos.c.manual, func.count())
            .where(photos.c.manual.is_not(None), photos.c.manual != photos.c.auto)
            .group_by(photos.c.auto, photos.c.manual)
        )
        for from_label, to_label, n in rows:
            corrections.add_metric([from_label, to_label], n)
        yield corrections

        overrides = GaugeMetricFamily(
            "cull_overrides", "Manual decisions stored, by label.", labels=["label"]
        )
        for label, n in s.execute(select(Override.label, func.count()).group_by(Override.label)):
            overrides.add_metric([label], n)
        yield overrides


def install(app: FastAPI, deps: Deps) -> None:
    """HTTP metrics + access log middleware and the /metrics endpoint, on a private registry."""
    registry = CollectorRegistry()
    requests = Counter(
        "cull_http_requests", "HTTP requests.", ["method", "route", "status"], registry=registry
    )
    latency = Histogram(
        "cull_http_request_seconds", "HTTP request latency.", ["method", "route"], registry=registry
    )
    registry.register(AppCollector(deps))

    @app.middleware("http")
    async def observe(request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = time.perf_counter()
        status = 500  # an unhandled exception is still a request, and the one that matters most
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if route not in SKIPPED_ROUTES:
                seconds = time.perf_counter() - start
                requests.labels(request.method, route, str(status)).inc()
                latency.labels(request.method, route).observe(seconds)
                log.info(
                    "request",
                    method=request.method,
                    route=route,
                    status=status,
                    ms=round(seconds * 1000, 1),
                )

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
