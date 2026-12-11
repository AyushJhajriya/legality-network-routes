import redis

from routing.utils.redis import SafeRedis


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FlakyClient:
    def __init__(self):
        self.calls = 0

    def get(self, key):
        self.calls += 1
        raise redis.ConnectionError("down")


def test_failure_returns_none():
    assert SafeRedis(FlakyClient()).call("get", "k") is None


def test_skips_redis_during_cooldown_then_retries():
    client, clock = FlakyClient(), FakeClock()
    safe = SafeRedis(client, cooldown_seconds=5, clock=clock)

    safe.call("get", "k")
    safe.call("get", "k")
    assert client.calls == 1

    clock.now = 5.1
    safe.call("get", "k")
    assert client.calls == 2
