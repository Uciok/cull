"""The vision worker's sign of life, so the api can say "not running" instead of waiting."""

import pytest

from cull.vision import VisionUnavailable
from cull.worker.alive import KEY, TTL_S, beat, require_alive


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, tuple[str, int]] = {}

    def set(self, key: str, value: str, ex: int) -> None:
        self.data[key] = (value, ex)

    def exists(self, key: str) -> int:
        return int(key in self.data)


def test_no_sign_of_life_names_the_fix() -> None:
    with pytest.raises(VisionUnavailable, match="COMPOSE_PROFILES=gpu"):
        require_alive(FakeRedis())


def test_beat_is_seen_and_expires() -> None:
    r = FakeRedis()
    beat(r)
    require_alive(r)
    assert r.data[KEY][1] == TTL_S


def test_redis_down_is_unavailable() -> None:
    class Down(FakeRedis):
        def exists(self, key: str) -> int:
            raise ConnectionError("refused")

    with pytest.raises(VisionUnavailable, match="queue"):
        require_alive(Down())
