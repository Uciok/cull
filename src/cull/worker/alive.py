"""The vision worker's sign of life in Redis.

The service is optional (compose profile `gpu`). Without this, a configured model and no worker
would look available, and every photo would wait forever.
"""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Any

from cull.vision import VisionUnavailable

KEY = "cull:vision:alive"
TTL_S, BEAT_S = 30, 10


def beat(client: Any) -> None:
    client.set(KEY, "1", ex=TTL_S)


def start_beating(client: Any) -> None:
    """Beat from a daemon thread: the worker's own thread is busy for minutes at a time."""

    def loop() -> None:
        while True:
            with contextlib.suppress(Exception):  # Redis is away: the next beat tries again
                beat(client)
            time.sleep(BEAT_S)

    threading.Thread(target=loop, name="vision-alive", daemon=True).start()


def require_alive(client: Any) -> None:
    try:
        alive = bool(client.exists(KEY))
    except Exception as e:
        raise VisionUnavailable("the task queue is not available") from e
    if not alive:
        raise VisionUnavailable("the vision service is not running (COMPOSE_PROFILES=gpu)")
