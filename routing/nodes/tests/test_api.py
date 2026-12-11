import pytest

from routing.models import Edge, Node

pytestmark = pytest.mark.django_db


class TestCreateNode:
    def test_returns_201_with_id_and_name(self, api):
        response = api.post("/nodes", {"name": "ServerA"}, format="json")

        assert response.status_code == 201
        assert response.json() == {"id": Node.objects.get().id, "name": "ServerA"}

    def test_trims_surrounding_whitespace(self, api):
        response = api.post("/nodes", {"name": "  ServerA  "}, format="json")

        assert response.json()["name"] == "ServerA"

    def test_names_differing_only_in_case_are_distinct(self, api, make_node):
        make_node("ServerA")

        assert api.post("/nodes", {"name": "servera"}, format="json").status_code == 201

    @pytest.mark.parametrize(
        "body",
        [{}, {"name": ""}, {"name": "   "}, {"name": None}, {"name": 123}, {"name": "x" * 256}],
        ids=["missing", "empty", "whitespace", "null", "number", "too-long"],
    )
    def test_rejects_invalid_name(self, api, body):
        response = api.post("/nodes", body, format="json")

        assert response.status_code == 400
        assert response.json()["error"].startswith("name:")
        assert not Node.objects.exists()

    def test_rejects_duplicate_name(self, api, make_node):
        make_node("ServerA")

        response = api.post("/nodes", {"name": "ServerA"}, format="json")

        assert response.status_code == 400
        assert response.json()["error"] == "name: A node named 'ServerA' already exists."


class TestListNodes:
    def test_returns_all_nodes_in_creation_order(self, api, make_node):
        b, a = make_node("ServerB"), make_node("ServerA")

        response = api.get("/nodes")

        assert response.status_code == 200
        assert response.json() == [
            {"id": b.id, "name": "ServerB"},
            {"id": a.id, "name": "ServerA"},
        ]


class TestDeleteNode:
    def test_deletes_node_and_its_edges(self, api, make_node, make_edge):
        a, b = make_node("ServerA"), make_node("ServerB")
        make_edge(a, b)

        response = api.delete(f"/nodes/{a.id}")

        assert response.status_code == 204
        assert list(Node.objects.values_list("name", flat=True)) == ["ServerB"]
        assert not Edge.objects.exists()

    def test_unknown_id_returns_404(self, api):
        response = api.delete("/nodes/999")

        assert response.status_code == 404
        assert "error" in response.json()
