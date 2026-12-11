"""Real threads, each with its own DB connection, committing for real (transaction=True)."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection

from routing.edges.services import EdgeService
from routing.graph.dao import GraphDAO
from routing.graph.engine import Graph
from routing.graph.changes import APPLY
from routing.graph.sync import GraphSync
from routing.models import Edge, Node
from routing.nodes.services import NodeService
from routing.utils.exceptions import AppError

pytestmark = pytest.mark.django_db(transaction=True)

THREADS = 8


def run_together(tasks):
    """Start every task at the same instant to maximise contention; return results or the AppError raised."""
    barrier = Barrier(len(tasks))

    def run(task):
        try:
            barrier.wait()
            return task()
        except AppError as exc:
            return exc
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        return list(pool.map(run, tasks))


def replayed_graph():
    graph = Graph()
    for _version, op, args in GraphDAO.changes_after(0):
        APPLY[op](graph, *args)
    return graph


def database_graph():
    return Graph.from_edges(
        Node.objects.values_list("name", flat=True),
        Edge.objects.values_list("source__name", "destination__name", "latency_ns"),
    )


def test_racing_creates_of_one_name_make_exactly_one_node():
    results = run_together([lambda: NodeService.create_node("ServerA")] * THREADS)

    errors = [r for r in results if isinstance(r, AppError)]
    assert len(errors) == THREADS - 1
    assert all("already exists" in e.message for e in errors)
    assert Node.objects.count() == 1
    assert GraphDAO.current_version() == 1  # failed attempts roll back their version too


def test_racing_creates_of_one_edge_make_exactly_one_edge():
    NodeService.create_node("A"), NodeService.create_node("B")

    results = run_together([lambda: EdgeService.create_edge("A", "B", 1_000_000)] * THREADS)

    assert sum(not isinstance(r, AppError) for r in results) == 1
    assert Edge.objects.count() == 1


def test_mixed_concurrent_writes_keep_the_change_log_gapless_and_replayable():
    names = [f"S{i}" for i in range(THREADS)]
    run_together([lambda n=n: NodeService.create_node(n) for n in names])
    pairs = [(a, b) for a in names for b in names if a != b][:THREADS * 3]
    run_together([lambda a=a, b=b: EdgeService.create_edge(a, b, 1_000_000) for a, b in pairs])
    run_together([lambda n=n: NodeService.delete_node(Node.objects.get(name=n).pk) for n in names[:3]]
                 + [lambda a=a, b=b: EdgeService.create_edge(b, a, 2_000_000) for a, b in pairs[-5:]])

    versions = [v for v, _op, _args in GraphDAO.changes_after(0)]
    assert versions == list(range(1, GraphDAO.current_version() + 1))
    assert sorted(replayed_graph().edges()) == sorted(database_graph().edges())


def test_a_worker_catches_up_on_writes_committed_by_others():
    worker = GraphSync()
    worker.current()

    run_together([lambda i=i: NodeService.create_node(f"N{i}") for i in range(THREADS)])

    graph = worker.current()
    assert all(graph.has_node(f"N{i}") for i in range(THREADS))
    assert worker.rebuilds == 1  # caught up by replay, not by rebuilding


def test_snapshot_runs_repeatable_read_outside_a_transaction():
    # Production path: tests normally run inside a transaction, which skips the isolation-level switch.
    NodeService.create_node("A")
    assert not connection.in_atomic_block

    version, names, edges = GraphDAO.snapshot()

    assert (version, list(names), list(edges)) == (1, ["A"], [])
