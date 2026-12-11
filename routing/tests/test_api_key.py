import pytest
from rest_framework.test import APIClient

from routing.models import Node

PROTECTED = [
    ("get", "/nodes"),
    ("post", "/nodes"),
    ("delete", "/nodes/1"),
    ("get", "/edges"),
    ("post", "/edges"),
    ("delete", "/edges/1"),
    ("post", "/routes/shortest"),
    ("get", "/routes/history"),
    ("put", "/nodes"),  # authentication runs before the method check
]


@pytest.fixture
def anonymous():
    return APIClient()


def with_key(key):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=key)
    return client


@pytest.mark.django_db
class TestMissingKey:
    @pytest.mark.parametrize("method,path", PROTECTED)
    def test_every_api_endpoint_needs_a_key(self, anonymous, method, path):
        response = getattr(anonymous, method)(path, {}, format="json")

        assert response.status_code == 401
        assert response.json() == {"error": "Missing X-API-Key header."}
        assert response["WWW-Authenticate"] == "X-API-Key"

    def test_rejected_write_changes_nothing(self, anonymous):
        anonymous.post("/nodes", {"name": "ServerA"}, format="json")

        assert not Node.objects.exists()


@pytest.mark.django_db
class TestWrongKey:
    @pytest.mark.parametrize("key", ["wrong", "", "test-key ", "TEST-KEY"])
    def test_unknown_key_is_rejected(self, key):
        response = with_key(key).get("/nodes")

        assert response.status_code == 401
        assert response.json() == {"error": "Invalid API key."}
        assert response["WWW-Authenticate"] == "X-API-Key"

    def test_non_ascii_key_is_rejected_not_a_crash(self):
        assert with_key("clé").get("/nodes").status_code == 401

    def test_no_configured_keys_rejects_everything(self, settings):
        settings.API_KEYS = []

        assert with_key("test-key").get("/nodes").status_code == 401


@pytest.mark.django_db
class TestValidKey:
    def test_valid_key_is_accepted(self):
        assert with_key("test-key").get("/nodes").status_code == 200

    def test_any_configured_key_works_so_keys_can_be_rotated(self, settings):
        settings.API_KEYS = ["old-key", "new-key"]

        assert with_key("old-key").get("/nodes").status_code == 200
        assert with_key("new-key").get("/nodes").status_code == 200


@pytest.mark.django_db
class TestOpenPaths:
    def test_health_needs_no_key(self, anonymous):
        assert anonymous.get("/health").status_code == 200

    def test_admin_uses_its_own_login_not_the_api_key(self, client):
        assert client.get("/admin/login/").status_code == 200

    def test_unknown_url_is_still_a_404(self, anonymous):
        assert anonymous.get("/does-not-exist").status_code == 404
