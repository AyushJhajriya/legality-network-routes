"""Latest graph version cached in Redis: a fast "has anything changed?" signal, never the source of truth."""
from routing.utils.redis import SafeRedis, default_redis

KEY = "graph:version"

# Concurrent commits may publish out of order; the hint must never move backwards.
SET_IF_HIGHER = """
local current = redis.call('GET', KEYS[1])
if not current or tonumber(ARGV[1]) > tonumber(current) then redis.call('SET', KEYS[1], ARGV[1]) end
"""


REPLACE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    redis.call('SET', KEYS[1], ARGV[2])
end
"""


class VersionHint:
    def __init__(self, redis):
        self._redis = redis
        self._set_if_higher = redis.client.register_script(SET_IF_HIGHER)
        self._replace = redis.client.register_script(REPLACE)

    @classmethod
    def from_url(cls, url):
        return cls(SafeRedis.from_url(url))

    def read(self):
        value = self._redis.call("get", KEY)
        return int(value) if value is not None else None

    def publish(self, version):
        self._redis.call(self._set_if_higher, keys=[KEY], args=[version])

    def replace(self, stale, version):
        """Correct a hint that is ahead of the database, unless a newer version was published meanwhile."""
        self._redis.call(self._replace, keys=[KEY], args=[stale, version])

    def clear(self):
        self._redis.call("delete", KEY)


_default_hint = None


def default_hint():
    global _default_hint
    if _default_hint is None:
        _default_hint = VersionHint(default_redis())
    return _default_hint
