from __future__ import annotations

import os
from functools import cache
from typing import Any

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.brokers.stub import StubBroker


def setup_broker(redis_url: str | None) -> dramatiq.Broker:
    """Redis in compose; an in-memory broker when no URL is set (tests, local tooling)."""
    broker: dramatiq.Broker = (
        RedisBroker(url=redis_url)  # type: ignore[no-untyped-call]
        if redis_url
        else StubBroker()
    )
    dramatiq.set_broker(broker)
    return broker


@cache
def shared_broker() -> dramatiq.Broker:
    """One broker per process, shared by the analysis and the vision actors."""
    return setup_broker(os.environ.get("CULL_REDIS_URL"))


def last_error(message_data: dict[str, Any]) -> str:
    """The final exception line of the last attempt (Retries middleware stores the traceback)."""
    tb = (message_data.get("options") or {}).get("traceback") or ""
    lines = [line for line in tb.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "failed after retries"
