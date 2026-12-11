import pytest

from routing.models import Edge, GraphChange, GraphState, Node, RouteQuery
from routing.nodes.services import NodeService

pytestmark = pytest.mark.django_db

MODELS = ["node", "edge", "routequery", "graphchange", "graphstate"]


@pytest.fixture
def records(make_node, make_edge):
    a, b = make_node("ServerA"), make_node("ServerB")
    edge = make_edge(a, b, 12_500_000)
    route = RouteQuery.objects.create(source="ServerA", destination="ServerB", total_latency_ns=12_500_000, path=["ServerA", "ServerB"])
    NodeService.create_node("ServerC")  # produces a GraphChange
    return {"node": a, "edge": edge, "routequery": route, "graphchange": GraphChange.objects.get(), "graphstate": GraphState.objects.get()}


def test_requires_login(client):
    response = client.get("/admin/")

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


@pytest.mark.parametrize("model", MODELS)
def test_superuser_can_browse_every_model(admin_client, records, model):
    assert admin_client.get(f"/admin/routing/{model}/").status_code == 200
    assert admin_client.get(f"/admin/routing/{model}/{records[model].pk}/change/").status_code == 200


def test_edge_list_shows_names_and_latency_in_ms(admin_client, records):
    body = admin_client.get("/admin/routing/edge/").content.decode()

    assert "ServerA" in body and "ServerB" in body and "12.5" in body


def test_edge_list_query_count_does_not_grow_with_rows(admin_client, make_node, make_edge, django_assert_max_num_queries):
    nodes = [make_node(f"S{i}") for i in range(30)]
    for src, dst in zip(nodes, nodes[1:]):
        make_edge(src, dst)

    with django_assert_max_num_queries(8):
        admin_client.get("/admin/routing/edge/")


@pytest.mark.parametrize("model", MODELS)
def test_records_cannot_be_added(admin_client, model):
    assert admin_client.get(f"/admin/routing/{model}/add/").status_code == 403


@pytest.mark.parametrize("model", MODELS)
def test_records_cannot_be_deleted(admin_client, records, model):
    assert admin_client.post(f"/admin/routing/{model}/{records[model].pk}/delete/", {"post": "yes"}).status_code == 403


def test_records_cannot_be_edited(admin_client, records):
    node = records["node"]

    admin_client.post(f"/admin/routing/node/{node.pk}/change/", {"name": "Renamed"})

    node.refresh_from_db()
    assert node.name == "ServerA"
    assert Node.objects.count() == 3 and Edge.objects.count() == 1


def test_superuser_can_log_in_through_the_login_form(client, django_user_model):
    django_user_model.objects.create_superuser("ajdaksh", password="s3cret-pass")

    response = client.post("/admin/login/?next=/admin/", {"username": "ajdaksh", "password": "s3cret-pass", "next": "/admin/"})

    assert response.status_code == 302
    assert response["Location"] == "/admin/"
    assert client.get("/admin/").status_code == 200


def test_login_with_csrf_checks_enforced(django_user_model):
    from django.test import Client

    django_user_model.objects.create_superuser("ajdaksh", password="s3cret-pass")
    browser = Client(enforce_csrf_checks=True)
    browser.get("/admin/login/")

    response = browser.post(
        "/admin/login/?next=/admin/",
        {"username": "ajdaksh", "password": "s3cret-pass", "next": "/admin/", "csrfmiddlewaretoken": browser.cookies["csrftoken"].value},
    )

    assert response.status_code == 302
