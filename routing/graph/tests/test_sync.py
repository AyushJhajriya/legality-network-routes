import pytest
from django.conf import settings

from routing.edges.services import EdgeService
from routing.graph.dao import GraphDAO
from routing.graph.engine import Route
from routing.graph.hint import VersionHint
from routing.graph.sync import GraphSync
from routing.models import Edge, GraphChange, GraphState
from routing.nodes.services import NodeService
from routing.utils.exceptions import ValidationFailed

pytestmark = pytest.mark.django_db

MS = 1_000_000


@pytest.fixture
def hint():
    version_hint = VersionHint.from_url(settings.REDIS_URL)
    version_hint.clear()
    yield version_hint
    version_hint.clear()


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Run a write and execute its on_commit hooks, as a real commit would."""
    def run(write, *args):
        with django_capture_on_commit_callbacks(execute=True):
            return write(*args)
    return run


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def changes():
    return list(GraphChange.objects.order_by("version").values_list("version", "op", "args"))


class TestChangeLog:
    def test_each_write_records_one_change_with_next_version(self):
        NodeService.create_node("A")
        NodeService.create_node("B")
        EdgeService.create_edge("A", "B", 5 * MS)

        assert changes() == [
            (1, "add_node", ["A"]),
            (2, "add_node", ["B"]),
            (3, "set_edge", ["A", "B", 5 * MS]),
        ]
        assert GraphState.objects.get().version == 3

    def test_deletes_are_recorded_by_name(self):
        a, b = NodeService.create_node("A"), NodeService.create_node("B")
        edge = EdgeService.create_edge("A", "B", MS)

        EdgeService.delete_edge(edge.id)
        NodeService.delete_node(a.id)

        assert changes()[-2:] == [(4, "remove_edge", ["A", "B"]), (5, "remove_node", ["A"])]

    def test_failed_write_leaves_no_change_and_no_version_bump(self):
        NodeService.create_node("A")

        with pytest.raises(ValidationFailed):
            NodeService.create_node("A")

        assert changes() == [(1, "add_node", ["A"])]
        assert GraphState.objects.get().version == 1

    def test_versions_stay_gapless_after_failures(self):
        NodeService.create_node("A")
        with pytest.raises(ValidationFailed):
            EdgeService.create_edge("A", "Ghost", MS)
        NodeService.create_node("B")

        assert [version for version, _, _ in changes()] == [1, 2]


class TestVersionHint:
    def test_published_after_commit(self, hint, commit):
        commit(NodeService.create_node, "A")

        assert hint.read() == 1

    def test_not_published_when_write_fails(self, hint, commit):
        commit(NodeService.create_node, "A")
        with pytest.raises(ValidationFailed):
            commit(NodeService.create_node, "A")

        assert hint.read() == 1

    def test_never_moves_backwards(self, hint):
        hint.publish(5)
        hint.publish(3)

        assert hint.read() == 5

    def test_publishing_version_zero_sets_a_missing_key(self, hint):
        hint.publish(0)

        assert hint.read() == 0

    def test_reads_none_when_redis_is_unreachable(self):
        assert VersionHint.from_url("redis://127.0.0.1:1/0").read() is None

    def test_replace_overwrites_only_the_expected_value(self, hint):
        hint.publish(50)

        hint.replace(stale=40, version=7)
        assert hint.read() == 50  # someone published meanwhile: keep theirs

        hint.replace(stale=50, version=7)
        assert hint.read() == 7


class TestGraphSync:
    def test_first_use_builds_graph_from_database(self, hint):
        NodeService.create_node("A")
        NodeService.create_node("B")
        EdgeService.create_edge("A", "B", 7 * MS)

        sync = GraphSync(hint=hint)

        assert sync.current().shortest_path("A", "B") == Route(7 * MS, ("A", "B"))
        assert sync.version == 3

    def test_second_worker_sees_write_by_replaying_not_rebuilding(self, hint, commit):
        commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        sync = GraphSync(hint=hint)
        sync.current()

        commit(EdgeService.create_edge, "A", "B", 4 * MS)

        assert sync.current().shortest_path("A", "B") == Route(4 * MS, ("A", "B"))
        assert sync.rebuilds == 1

    def test_replays_mixed_changes_in_order(self, hint, commit):
        a = commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        sync = GraphSync(hint=hint)
        sync.current()

        commit(NodeService.create_node, "C")
        commit(EdgeService.create_edge, "A", "C", 2 * MS)
        direct = commit(EdgeService.create_edge, "A", "B", 9 * MS)
        commit(EdgeService.create_edge, "C", "B", 3 * MS)
        commit(EdgeService.delete_edge, direct.id)
        commit(NodeService.delete_node, a.id)
        commit(NodeService.create_node, "A")
        commit(EdgeService.create_edge, "A", "B", 1 * MS)

        graph = sync.current()
        assert graph.shortest_path("A", "B") == Route(1 * MS, ("A", "B"))
        assert graph.shortest_path("C", "B") == Route(3 * MS, ("C", "B"))
        assert sorted(graph.edges()) == sorted(
            (e.source.name, e.destination.name, e.latency_ns) for e in Edge.objects.select_related("source", "destination")
        )
        assert sync.rebuilds == 1

    def test_rebuilds_when_needed_changes_were_pruned(self, hint, commit):
        commit(NodeService.create_node, "A")
        sync = GraphSync(hint=hint)
        sync.current()
        commit(NodeService.create_node, "B")
        commit(EdgeService.create_edge, "A", "B", 6 * MS)

        GraphDAO.prune(keep=1)

        assert sync.current().shortest_path("A", "B") == Route(6 * MS, ("A", "B"))
        assert sync.rebuilds == 2

    def test_rebuilds_instead_of_silently_skipping_pruned_changes(self, hint, commit):
        commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        old = commit(EdgeService.create_edge, "A", "B", 5 * MS)
        sync = GraphSync(hint=hint)
        sync.current()
        commit(EdgeService.delete_edge, old.id)
        commit(EdgeService.create_edge, "A", "B", 9 * MS)
        commit(NodeService.create_node, "C")  # only this change survives pruning

        GraphDAO.prune(keep=1)

        assert sync.current().shortest_path("A", "B") == Route(9 * MS, ("A", "B"))

    def test_stale_hint_ahead_of_database_is_corrected_without_rebuilding(self, hint, commit):
        # e.g. the database was restored from a backup while Redis kept a higher version
        commit(NodeService.create_node, "A")
        hint.publish(50)
        sync = GraphSync(hint=hint)

        for _ in range(3):
            assert sync.current().has_node("A")

        assert sync.rebuilds == 1
        assert hint.read() == 1

    def test_hint_going_stale_while_running_does_not_trigger_rebuilds(self, hint, commit):
        commit(NodeService.create_node, "A")
        sync = GraphSync(hint=hint)
        sync.current()

        hint.publish(50)
        for _ in range(3):
            sync.current()

        assert sync.rebuilds == 1
        assert hint.read() == 1

    def test_periodic_database_check_corrects_a_stale_hint(self, hint, commit):
        commit(NodeService.create_node, "A")
        clock = FakeClock()
        sync = GraphSync(hint=hint, poll_seconds=2, clock=clock)
        sync.current()
        hint.publish(50)

        clock.now += 3
        sync.current()

        assert hint.read() == 1
        assert sync.rebuilds == 1

    def test_rebuilds_when_the_whole_log_was_pruned(self, hint, commit):
        commit(NodeService.create_node, "A")
        sync = GraphSync(hint=hint)
        sync.current()
        commit(NodeService.create_node, "B")

        GraphDAO.prune(keep=0)

        assert sync.current().has_node("B")
        assert sync.version == 2

    def test_falls_back_to_database_when_redis_is_down(self, commit):
        commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        sync = GraphSync(hint=VersionHint.from_url("redis://127.0.0.1:1/0"))
        sync.current()

        commit(EdgeService.create_edge, "A", "B", 2 * MS)

        assert sync.current().shortest_path("A", "B") == Route(2 * MS, ("A", "B"))

    def test_falls_back_to_database_when_hint_is_missing(self, hint, commit):
        commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        sync = GraphSync(hint=hint)
        sync.current()
        commit(EdgeService.create_edge, "A", "B", 2 * MS)

        hint.clear()  # e.g. Redis restarted and lost the key

        assert sync.current().shortest_path("A", "B") == Route(2 * MS, ("A", "B"))

    def test_rebuild_seeds_missing_hint(self, hint):
        NodeService.create_node("A")  # no commit hooks: hint never published

        GraphSync(hint=hint).current()

        assert hint.read() == 1

    def test_missing_hint_is_reseeded_from_database(self, hint, commit):
        commit(NodeService.create_node, "A")
        sync = GraphSync(hint=hint)
        sync.current()
        hint.clear()

        sync.current()

        assert hint.read() == 1

    def test_stale_hint_is_corrected_by_periodic_database_check(self, hint, commit):
        commit(NodeService.create_node, "A")
        commit(NodeService.create_node, "B")
        clock = FakeClock()
        sync = GraphSync(hint=hint, poll_seconds=2.0, clock=clock)
        sync.current()

        EdgeService.create_edge("A", "B", 2 * MS)  # committed, but the hint was never bumped (crash)

        assert sync.current().shortest_path("A", "B") is None
        clock.now = 2.5
        assert sync.current().shortest_path("A", "B") == Route(2 * MS, ("A", "B"))


@pytest.mark.django_db(transaction=True)
def test_hint_not_published_when_commit_itself_fails(hint, monkeypatch):
    from routing.nodes.dao import NodeDAO

    NodeService.create_node("A")
    b = NodeService.create_node("B")
    original_lookup = NodeDAO.get_by_names

    def lookup_then_node_vanishes(names):
        found = original_lookup(names)
        b.delete()  # FK is checked at COMMIT, so the commit fails after the change was recorded
        return found

    monkeypatch.setattr(NodeDAO, "get_by_names", staticmethod(lookup_then_node_vanishes))

    with pytest.raises(ValidationFailed):
        EdgeService.create_edge("A", "B", MS)

    assert hint.read() == GraphDAO.current_version() == 2
