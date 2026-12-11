# pytest-django blocks DB access for unmarked tests, so this also proves /health never queries the DB.
def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
