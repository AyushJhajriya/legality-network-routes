import pytest

from routing.graph.sync import GraphSync
from routing.routes import services


@pytest.fixture(autouse=True)
def isolated_graph(monkeypatch):
    # Versions restart in every rolled-back test, so a process-wide graph must not leak between tests.
    monkeypatch.setattr(services, "graph_sync", GraphSync())
