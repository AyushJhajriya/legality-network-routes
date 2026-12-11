import pytest
from django.db import OperationalError

from routing.graph import warmup
from routing.graph.sync import GraphSync
from routing.nodes.services import NodeService

pytestmark = pytest.mark.django_db


def test_builds_the_graph_before_the_first_request(monkeypatch):
    NodeService.create_node("A")
    sync = GraphSync()
    monkeypatch.setattr(warmup, "graph_sync", sync)

    warmup.warm_up()

    assert sync.graph is not None and sync.graph.has_node("A")


def test_database_errors_do_not_crash_the_worker(monkeypatch):
    sync = GraphSync()

    def database_down():
        raise OperationalError("connection refused")

    monkeypatch.setattr(sync, "current", database_down)
    monkeypatch.setattr(warmup, "graph_sync", sync)

    warmup.warm_up()

    assert sync.graph is None
