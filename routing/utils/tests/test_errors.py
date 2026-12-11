import pytest

pytestmark = pytest.mark.django_db


def test_unknown_url_returns_json_404(api):
    response = api.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"error": "Not found."}


def test_malformed_json_returns_400_envelope(api):
    response = api.post("/nodes", data="{bad json", content_type="application/json")

    assert response.status_code == 400
    assert "JSON parse error" in response.json()["error"]


def test_wrong_method_returns_405_envelope(api):
    response = api.put("/nodes", {"name": "A"}, format="json")

    assert response.status_code == 405
    assert response.json() == {"error": 'Method "PUT" not allowed.'}
