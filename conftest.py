import pytest
import redis
from django.conf import settings
from rest_framework.test import APIClient

from routing.models import Edge, Node


TEST_API_KEY = "test-key"


@pytest.fixture
def api():
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=TEST_API_KEY)
    return client


@pytest.fixture
def make_node(db):
    def make(name):
        return Node.objects.create(name=name)
    return make


@pytest.fixture
def make_edge(db):
    def make(source, destination, latency_ns=1_000_000):
        return Edge.objects.create(source=source, destination=destination, latency_ns=latency_ns)
    return make


@pytest.fixture(autouse=True)
def test_only_settings(settings):
    # collectstatic (hashed manifest, staticfiles/) only runs in the production image build.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.STATIC_ROOT = None
    settings.API_KEYS = [TEST_API_KEY]
    # Real hashers are slow on purpose; admin_client creates a user in every test.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def empty_test_redis():
    # Hints and cached routes would otherwise leak between tests and even between runs.
    assert settings.REDIS_URL.endswith("/1"), "tests only ever flush Redis db 1"
    redis.Redis.from_url(settings.REDIS_URL).flushdb()
