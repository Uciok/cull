from __future__ import annotations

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
