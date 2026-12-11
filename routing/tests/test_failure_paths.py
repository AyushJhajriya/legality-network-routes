import importlib

import pytest
from django.db import IntegrityError
from django.urls import clear_url_caches

from routing.edges.dao import EdgeDAO
from routing.graph.dao import GraphDAO
from routing.graph.publisher import graph_write
from routing.models import GraphChange
from routing.nodes.dao import NodeDAO
from routing.utils.fields import IsoDateTimeField

pytestmark = pytest.mark.django_db


class UnexpectedIntegrityError(IntegrityError):
    """An IntegrityError whose constraint the services do not know how to explain."""


@pytest.fixture
def server(api):
    api.raise_request_exception = False
    return api


def raise_unexpected(*args, **kwargs):
    raise UnexpectedIntegrityError("some_other_constraint")


class TestUnexpectedDatabaseErrors:
    def test_unknown_node_constraint_is_a_500_not_a_duplicate_message(self, server, monkeypatch):
        monkeypatch.setattr(NodeDAO, "create", raise_unexpected)

        response = server.post("/nodes", {"name": "ServerA"}, format="json")

        assert response.status_code == 500
        assert response.json() == {"error": "Internal server error."}

    def test_unknown_edge_constraint_is_a_500_not_a_duplicate_message(self, server, monkeypatch, make_node):
        make_node("ServerA"), make_node("ServerB")
        monkeypatch.setattr(EdgeDAO, "create", raise_unexpected)

        response = server.post("/edges", {"source": "ServerA", "destination": "ServerB", "latency": 1}, format="json")

        assert response.status_code == 500
        assert response.json() == {"error": "Internal server error."}


class TestGraphWriteContract:
    def test_a_write_that_records_nothing_fails_and_rolls_back(self):
        with pytest.raises(RuntimeError, match="exactly one change"):
            with graph_write():
                NodeDAO.create("Orphan")

        assert not NodeDAO.get_by_names(["Orphan"])
        assert GraphDAO.current_version() == 0

    def test_a_write_that_records_twice_fails_and_rolls_back(self):
        with pytest.raises(IntegrityError):  # the second row reuses the version: primary key stops it first
            with graph_write() as record:
                record("add_node", "A")
                record("add_node", "B")

        assert GraphChange.objects.count() == 0


class TestAdminToggle:
    @pytest.fixture
    def reload_urls(self, settings):
        import config.urls

        def reload(enabled):
            settings.ADMIN_ENABLED = enabled
            importlib.reload(config.urls)
            clear_url_caches()

        yield reload
        reload(True)

    def test_admin_can_be_switched_off(self, client, reload_urls):
        reload_urls(False)

        assert client.get("/admin/").status_code == 404
        assert client.get("/health").status_code == 200


def test_date_filter_rejects_non_strings():
    field = IsoDateTimeField()

    with pytest.raises(Exception, match="ISO-8601"):
        field.run_validation(20260220)
