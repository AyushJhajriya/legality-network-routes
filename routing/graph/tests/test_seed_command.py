import pytest
from django.core.management import CommandError, call_command
from django.db.models import F

from routing.graph.changes import REBUILD
from routing.graph.dao import GraphDAO
from routing.graph.sync import GraphSync
from routing.models import Edge, Node, RouteQuery
from routing.nodes.services import NodeService

pytestmark = pytest.mark.django_db


def seed(*args):
    call_command("seed_graph", *args)


def edge_set():
    return set(Edge.objects.values_list("source__name", "destination__name", "latency_ns"))


def test_creates_the_requested_shape():
    seed("--nodes", "200", "--out-degree", "4")

    assert Node.objects.count() == 200
    assert Edge.objects.count() == 800
    assert not Edge.objects.filter(source=F("destination")).exists()


def test_latencies_are_within_the_requested_range():
    seed("--nodes", "100", "--out-degree", "3", "--min-latency-ms", "0.5", "--max-latency-ms", "50")

    latencies = Edge.objects.values_list("latency_ns", flat=True)
    assert min(latencies) >= 500_000 and max(latencies) <= 50_000_000


def test_same_seed_gives_the_same_graph():
    seed("--nodes", "50", "--out-degree", "3", "--seed", "7")
    first = edge_set()
    seed("--nodes", "50", "--out-degree", "3", "--seed", "7", "--clear")

    assert edge_set() == first


def test_records_one_rebuild_change_that_running_workers_pick_up(django_capture_on_commit_callbacks):
    NodeService.create_node("Existing")
    worker = GraphSync()
    worker.current()

    with django_capture_on_commit_callbacks(execute=True):  # publish the version hint, as a real commit does
        seed("--nodes", "30", "--out-degree", "2", "--clear")

    assert [op for _v, op, _a in GraphDAO.changes_after(1)] == [REBUILD]
    graph = worker.current()
    assert graph.has_node("node-00001") and not graph.has_node("Existing")
    assert sorted(graph.edges()) == sorted(edge_set())


def test_refuses_to_overwrite_an_existing_graph():
    NodeService.create_node("Existing")

    with pytest.raises(CommandError, match="--clear"):
        seed("--nodes", "10", "--out-degree", "2")

    assert Node.objects.count() == 1


def test_clear_keeps_route_history():
    RouteQuery.objects.create(source="A", destination="B", total_latency_ns=1, path=["A", "B"])

    seed("--nodes", "10", "--out-degree", "2", "--clear")

    assert RouteQuery.objects.count() == 1


def test_out_degree_must_fit_the_node_count():
    with pytest.raises(CommandError, match="out-degree"):
        seed("--nodes", "3", "--out-degree", "3")
