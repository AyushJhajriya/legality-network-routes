"""Shortest-route results cached in Redis, keyed by graph version so any graph write retires old entries."""
import json

from django.conf import settings

from routing.graph.engine import Route
from routing.utils.redis import default_redis

MISS = object()  # distinct from None, which is a cached "no path" answer


class RouteCache:
    def __init__(self, redis, ttl_seconds=None):
        self._redis = redis
        self._ttl = settings.ROUTE_CACHE_TTL_SECONDS if ttl_seconds is None else ttl_seconds

    def get(self, version, source, destination):
        raw = self._redis.call("get", self._key(version, source, destination))
        if raw is None:
            return MISS
        data = json.loads(raw)
        return None if data is None else Route(data[0], tuple(data[1]))

    def set(self, version, source, destination, route):
        value = None if route is None else [route.total_ns, list(route.path)]
        self._redis.call("set", self._key(version, source, destination), json.dumps(value), ex=self._ttl)

    @staticmethod
    def _key(version, source, destination):
        # JSON-encode the pair: "a:b"→"c" and "a"→"b:c" must not collide.
        return f"route:{version}:{json.dumps([source, destination])}"


def default_route_cache():
    return RouteCache(default_redis())
