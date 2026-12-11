import logging
import time

import redis
from django.conf import settings

logger = logging.getLogger(__name__)


class SafeRedis:
    """Redis access that degrades to None on failure, then skips Redis for a cooldown so a dead Redis costs one timeout, not one per request."""

    def __init__(self, client, cooldown_seconds=5.0, clock=time.monotonic):
        self.client = client
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._skip_until = 0.0

    @classmethod
    def from_url(cls, url):
        timeout = settings.REDIS_SOCKET_TIMEOUT
        return cls(redis.Redis.from_url(url, socket_timeout=timeout, socket_connect_timeout=timeout))

    def call(self, command, *args, **kwargs):
        if self._clock() < self._skip_until:
            return None
        function = getattr(self.client, command) if isinstance(command, str) else command
        try:
            return function(*args, **kwargs)
        except redis.RedisError as exc:
            self._skip_until = self._clock() + self._cooldown
            logger.warning("Redis unavailable, continuing without it: %s", exc)
            return None


_default_redis = None


def default_redis():
    global _default_redis
    if _default_redis is None:
        _default_redis = SafeRedis.from_url(settings.REDIS_URL)
    return _default_redis
