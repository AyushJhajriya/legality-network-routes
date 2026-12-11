import pytest
import redis
from django.conf import settings

from routing.graph.sync import GraphSync
from routing.routes import services


@pytest.fixture(autouse=True)
def isolated_graph_and_cache(monkeypatch):
    # Versions restart in every rolled-back test, so neither a process-wide graph nor cached routes may leak between tests.
    redis.Redis.from_url(settings.REDIS_URL).flushdb()
    monkeypatch.setattr(services, "graph_sync", GraphSync())
