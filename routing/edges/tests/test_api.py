import pytest

from routing.models import Edge

pytestmark = pytest.mark.django_db


@pytest.fixture
def a(make_node):
    return make_node("ServerA")


@pytest.fixture
def b(make_node):
    return make_node("ServerB")


def post_edge(api, **overrides):
    body = {"source": "ServerA", "destination": "ServerB", "latency": 12.5, **overrides}
    return api.post("/edges", {k: v for k, v in body.items() if v is not ...}, format="json")


@pytest.mark.usefixtures("a", "b")
class TestCreateEdge:
    def test_returns_201_with_names_and_latency_in_ms(self, api):
        response = post_edge(api)

        assert response.status_code == 201
        assert response.json() == {
            "id": Edge.objects.get().id,
            "source": "ServerA",
            "destination": "ServerB",
            "latency": 12.5,
        }

    def test_stores_sub_microsecond_latency_exactly(self, api):
        response = post_edge(api, latency=12.3456)

        assert Edge.objects.get().latency_ns == 12_345_600
        assert response.json()["latency"] == 12.3456

    def test_rounds_sub_nanosecond_latency_instead_of_rejecting(self, api):
        response = post_edge(api, latency=1.0000016)

        assert response.status_code == 201
        assert Edge.objects.get().latency_ns == 1_000_002
        assert response.json()["latency"] == 1.000002

    def test_rejects_latency_that_rounds_to_zero(self, api):
        response = post_edge(api, latency=1e-10)

        assert response.status_code == 400
        assert response.json()["error"].startswith("latency:")

    def test_accepts_integer_latency(self, api):
        response = post_edge(api, latency=12)

        assert response.json()["latency"] == 12
        assert Edge.objects.get().latency_ns == 12_000_000

    def test_accepts_upper_latency_bound(self, api):
        assert post_edge(api, latency=60_000).status_code == 201

    @pytest.mark.parametrize("field", ["source", "destination", "latency"])
    def test_rejects_missing_field(self, api, field):
        response = post_edge(api, **{field: ...})

        assert response.status_code == 400
        assert response.json()["error"] == f"{field}: This field is required."

    @pytest.mark.parametrize(
        "latency",
        [0, -1, -0.5, 60_000.001, 1e308, "12.5", True, None, [12.5]],
        ids=["zero", "negative", "negative-fraction", "above-max", "huge",
             "string", "bool", "null", "list"],
    )
    def test_rejects_invalid_latency(self, api, latency):
        response = post_edge(api, latency=latency)

        assert response.status_code == 400
        assert response.json()["error"].startswith("latency:")
        assert not Edge.objects.exists()

    def test_rejects_nan_literal(self, api):
        body = '{"source": "ServerA", "destination": "ServerB", "latency": NaN}'
        response = api.post("/edges", data=body, content_type="application/json")

        assert response.status_code == 400

    def test_rejects_unknown_nodes(self, api):
        response = post_edge(api, source="Ghost", destination="Phantom")

        assert response.status_code == 400
        assert response.json()["error"] == "Node(s) not found: Ghost, Phantom"

    def test_rejects_self_loop(self, api):
        response = post_edge(api, destination="ServerA")

        assert response.status_code == 400
        assert response.json()["error"] == "Source and destination must be different nodes."

    def test_rejects_duplicate_direction(self, api):
        post_edge(api)

        response = post_edge(api, latency=99)

        assert response.status_code == 400
        assert response.json() == {"error": "An edge from 'ServerA' to 'ServerB' already exists."}

    def test_allows_reverse_direction(self, api):
        post_edge(api)

        assert post_edge(api, source="ServerB", destination="ServerA").status_code == 201


class TestListEdges:
    def test_returns_edges_with_names_and_ms(self, api, a, b, make_edge):
        edge = make_edge(a, b, latency_ns=10_100_000)

        response = api.get("/edges")

        assert response.status_code == 200
        assert response.json() == [
            {"id": edge.id, "source": "ServerA", "destination": "ServerB", "latency": 10.1}
        ]

    def test_query_count_does_not_grow_with_edges(self, api, make_node, make_edge, django_assert_num_queries):
        nodes = [make_node(f"S{i}") for i in range(6)]
        for src, dst in zip(nodes, nodes[1:]):
            make_edge(src, dst)

        with django_assert_num_queries(1):
            api.get("/edges")


class TestDeleteEdge:
    def test_deletes_edge_but_keeps_nodes(self, api, a, b, make_edge):
        edge = make_edge(a, b)

        response = api.delete(f"/edges/{edge.id}")

        assert response.status_code == 204
        assert not Edge.objects.exists()
        assert a.__class__.objects.count() == 2

    def test_unknown_id_returns_404(self, api):
        assert api.delete("/edges/999").status_code == 404



@pytest.mark.django_db(transaction=True)
def test_node_deleted_between_lookup_and_insert_returns_400(api, make_node, monkeypatch):
    from routing.nodes.dao import NodeDAO

    make_node("ServerA")
    b = make_node("ServerB")
    original_lookup = NodeDAO.get_by_names

    def lookup_then_concurrent_delete(names):
        found = original_lookup(names)
        b.delete()  # another request removes the node right after our lookup
        return found

    monkeypatch.setattr(NodeDAO, "get_by_names", staticmethod(lookup_then_concurrent_delete))

    response = post_edge(api, latency=1)

    assert response.status_code == 400
    assert response.json() == {"error": "Node(s) not found: ServerA, ServerB"}
