import pytest
from rest_framework.test import APIClient

from routing.models import Edge, Node


@pytest.fixture
def api():
    return APIClient()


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
    # Real hashers are slow on purpose; admin_client creates a user in every test.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
