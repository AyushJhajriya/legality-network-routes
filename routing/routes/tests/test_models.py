import pytest

from routing.models import Node, RouteQuery

pytestmark = pytest.mark.django_db


@pytest.fixture
def a():
    return Node.objects.create(name="ServerA")


@pytest.fixture
def b():
    return Node.objects.create(name="ServerB")


class TestRouteQuery:
    @pytest.mark.usefixtures("a", "b")
    def test_history_survives_node_deletion(self):
        RouteQuery.objects.create(
            source="ServerA", destination="ServerB",
            total_latency_ns=12_500_000, path=["ServerA", "ServerB"],
        )
        Node.objects.all().delete()

        record = RouteQuery.objects.get()
        assert record.path == ["ServerA", "ServerB"]
        assert record.total_latency_ns == 12_500_000

    def test_records_creation_time(self):
        record = RouteQuery.objects.create(
            source="X", destination="X", total_latency_ns=0, path=["X"],
        )
        assert record.created_at is not None
