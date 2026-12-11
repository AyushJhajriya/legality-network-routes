import pytest
from django.db import IntegrityError, transaction

from routing.models import Edge, Node

pytestmark = pytest.mark.django_db


def violates_constraint(**create_kwargs):
    model = create_kwargs.pop("model")
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(**create_kwargs)
    return True


@pytest.fixture
def a():
    return Node.objects.create(name="ServerA")


@pytest.fixture
def b():
    return Node.objects.create(name="ServerB")


class TestEdge:
    def test_stores_latency_as_integer_nanoseconds(self, a, b):
        edge = Edge.objects.create(source=a, destination=b, latency_ns=12_500_000)
        edge.refresh_from_db()
        assert edge.latency_ns == 12_500_000
        assert type(edge.latency_ns) is int

    @pytest.mark.parametrize("latency_ns", [0, -1])
    def test_latency_must_be_positive(self, a, b, latency_ns):
        assert violates_constraint(model=Edge, source=a, destination=b, latency_ns=latency_ns)

    def test_cannot_loop_to_same_node(self, a):
        assert violates_constraint(model=Edge, source=a, destination=a, latency_ns=1_000_000)

    def test_duplicate_direction_is_rejected(self, a, b):
        Edge.objects.create(source=a, destination=b, latency_ns=1_000_000)
        assert violates_constraint(model=Edge, source=a, destination=b, latency_ns=2_000_000)

    def test_reverse_direction_is_a_separate_edge(self, a, b):
        Edge.objects.create(source=a, destination=b, latency_ns=1_000_000)
        Edge.objects.create(source=b, destination=a, latency_ns=3_000_000)
        assert Edge.objects.count() == 2

    def test_deleting_node_removes_its_edges_in_both_directions(self, a, b):
        c = Node.objects.create(name="ServerC")
        Edge.objects.create(source=a, destination=b, latency_ns=1_000_000)
        Edge.objects.create(source=c, destination=a, latency_ns=1_000_000)
        Edge.objects.create(source=b, destination=c, latency_ns=1_000_000)

        a.delete()

        assert list(Edge.objects.values_list("source__name", "destination__name")) == [
            ("ServerB", "ServerC")
        ]
