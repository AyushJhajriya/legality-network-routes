import pytest

from routing.graph.engine import Graph
from routing.graph.hint import VersionHint
from routing.graph.sync import GraphSync
from routing.models import RouteQuery
from routing.routes import services
from routing.routes.cache import RouteCache
from routing.utils.redis import SafeRedis

pytestmark = pytest.mark.django_db

UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"


@pytest.fixture
def network(make_node, make_edge):
    a, b, c, d = (make_node(n) for n in ("ServerA", "ServerB", "ServerC", "ServerD"))
    make_edge(a, b, 12_500_000)
    make_edge(b, d, 10_900_000)
    make_edge(a, d, 30_000_000)
    make_edge(d, c, 1_000_000)
    return a, b, c, d


@pytest.fixture
def dijkstra_calls(monkeypatch):
    calls = []
    original = Graph.shortest_path

    def counting(self, source, destination):
        calls.append((source, destination))
        return original(self, source, destination)

    monkeypatch.setattr(Graph, "shortest_path", counting)
    return calls


def shortest(api, source="ServerA", destination="ServerD"):
    return api.post("/routes/shortest", {"source": source, "destination": destination}, format="json")


@pytest.mark.usefixtures("network")
class TestShortestRoute:
    def test_returns_total_latency_in_ms_and_path(self, api):
        response = shortest(api)

        assert response.status_code == 200
        assert response.json() == {"total_latency": 23.4, "path": ["ServerA", "ServerB", "ServerD"]}

    def test_same_source_and_destination(self, api):
        assert shortest(api, "ServerA", "ServerA").json() == {"total_latency": 0, "path": ["ServerA"]}

    def test_no_path_returns_404(self, api):
        response = shortest(api, "ServerC", "ServerA")

        assert response.status_code == 404
        assert response.json() == {"error": "No path exists between ServerC and ServerA"}

    @pytest.mark.parametrize(
        "source, destination, missing",
        [("Ghost", "ServerD", "Ghost"), ("ServerA", "Ghost", "Ghost"), ("Ghost", "Phantom", "Ghost, Phantom")],
    )
    def test_unknown_nodes_return_400(self, api, source, destination, missing):
        response = shortest(api, source, destination)

        assert response.status_code == 400
        assert response.json() == {"error": f"Node(s) not found: {missing}"}

    @pytest.mark.parametrize(
        "body, error",
        [({"destination": "ServerD"}, "source: This field is required."),
         ({"source": "ServerA"}, "destination: This field is required."),
         ({"source": 1, "destination": "ServerD"}, "source: Not a valid string.")],
    )
    def test_invalid_body_returns_400(self, api, body, error):
        response = api.post("/routes/shortest", body, format="json")

        assert response.status_code == 400
        assert response.json()["error"] == error


@pytest.mark.usefixtures("network")
class TestHistoryRecording:
    def test_successful_query_records_one_history_row(self, api):
        shortest(api)

        record = RouteQuery.objects.get()
        assert (record.source, record.destination, record.total_latency_ns, record.path) == (
            "ServerA", "ServerD", 23_400_000, ["ServerA", "ServerB", "ServerD"],
        )

    def test_failed_queries_record_nothing(self, api):
        shortest(api, "ServerC", "ServerA")
        shortest(api, "Ghost", "ServerA")

        assert not RouteQuery.objects.exists()


@pytest.mark.usefixtures("network")
class TestResultCache:
    def test_repeated_query_skips_dijkstra(self, api, dijkstra_calls):
        first, second = shortest(api), shortest(api)

        assert first.json() == second.json()
        assert len(dijkstra_calls) == 1
        assert RouteQuery.objects.count() == 2

    def test_no_path_answers_are_cached_too(self, api, dijkstra_calls):
        shortest(api, "ServerC", "ServerA")
        response = shortest(api, "ServerC", "ServerA")

        assert response.status_code == 404
        assert len(dijkstra_calls) == 1

    def test_graph_write_makes_next_query_see_new_route(self, api, django_capture_on_commit_callbacks):
        assert shortest(api).json()["total_latency"] == 23.4

        with django_capture_on_commit_callbacks(execute=True):
            api.post("/edges", {"source": "ServerA", "destination": "ServerC", "latency": 1}, format="json")
            api.post("/edges", {"source": "ServerC", "destination": "ServerD", "latency": 2}, format="json")

        assert shortest(api).json() == {"total_latency": 3, "path": ["ServerA", "ServerC", "ServerD"]}

    def test_names_with_colons_do_not_share_cache_keys(self, api, make_node, make_edge):
        x, y = make_node("a:b"), make_node("c")
        p, q = make_node("a"), make_node("b:c")
        make_edge(x, y, 1_000_000)
        make_edge(p, q, 2_000_000)

        assert shortest(api, "a:b", "c").json()["total_latency"] == 1
        assert shortest(api, "a", "b:c").json()["total_latency"] == 2

    def test_cache_hit_costs_one_query_the_history_insert(self, api, django_assert_num_queries):
        shortest(api)

        with django_assert_num_queries(1):
            shortest(api)


@pytest.mark.usefixtures("network")
def test_works_with_redis_down(api, monkeypatch):
    monkeypatch.setattr(services, "graph_sync", GraphSync(hint=VersionHint.from_url(UNREACHABLE_REDIS)))
    monkeypatch.setattr(services, "default_route_cache", lambda: RouteCache(SafeRedis.from_url(UNREACHABLE_REDIS)))

    first, second = shortest(api), shortest(api)

    assert first.json() == second.json() == {"total_latency": 23.4, "path": ["ServerA", "ServerB", "ServerD"]}
