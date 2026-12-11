# pytest-django blocks DB access for unmarked tests, so this also proves /health never queries the DB.
def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_answers_load_balancer_probes_sent_to_the_task_ip(client):
    # AWS ALB health checks use the target's private IP as Host, which ALLOWED_HOSTS does not list.
    response = client.get("/health", HTTP_HOST="10.0.3.17:8000")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_other_paths_still_reject_unknown_hosts(client):
    assert client.get("/nodes", HTTP_HOST="10.0.3.17:8000").status_code == 400


def test_only_get_skips_host_validation(client):
    assert client.post("/health", HTTP_HOST="10.0.3.17:8000").status_code == 400
    assert client.post("/health").status_code == 404


def test_body_is_compact_like_every_other_response(client):
    assert client.get("/health").content == b'{"status":"ok"}'
