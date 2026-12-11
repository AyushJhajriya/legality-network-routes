import itertools
import random

import pytest

from routing.graph.engine import Graph, Route, UnknownNode


def build(edges, nodes=()):
    graph = Graph()
    for name in nodes:
        graph.add_node(name)
    for src, dst, latency_ns in edges:
        graph.add_node(src)
        graph.add_node(dst)
        graph.set_edge(src, dst, latency_ns)
    return graph


class TestShortestPath:
    def test_direct_edge(self):
        assert build([("A", "B", 10)]).shortest_path("A", "B") == Route(10, ("A", "B"))

    def test_cheaper_multi_hop_beats_direct_edge(self):
        graph = build([("A", "D", 50), ("A", "B", 10), ("B", "D", 13)])

        assert graph.shortest_path("A", "D") == Route(23, ("A", "B", "D"))

    def test_edges_are_one_way(self):
        assert build([("B", "A", 5)]).shortest_path("A", "B") is None

    def test_disconnected_nodes_have_no_path(self):
        assert build([("A", "B", 1)], nodes=["C"]).shortest_path("A", "C") is None

    def test_same_source_and_destination_costs_nothing(self):
        assert build([], nodes=["A"]).shortest_path("A", "A") == Route(0, ("A",))

    @pytest.mark.parametrize("src, dst", [("Ghost", "A"), ("A", "Ghost")])
    def test_unknown_node_raises(self, src, dst):
        with pytest.raises(UnknownNode) as exc_info:
            build([], nodes=["A"]).shortest_path(src, dst)
        assert exc_info.value.name == "Ghost"


class TestTieBreaking:
    def test_equal_latency_prefers_fewer_hops(self):
        graph = build([("A", "B", 5), ("B", "C", 5), ("A", "C", 10)])

        assert graph.shortest_path("A", "C") == Route(10, ("A", "C"))

    def test_equal_latency_and_hops_prefers_smaller_predecessor_name(self):
        graph = build([("A", "Y", 5), ("Y", "D", 5), ("A", "X", 5), ("X", "D", 5)])

        assert graph.shortest_path("A", "D").path == ("A", "X", "D")

    def test_result_does_not_depend_on_insertion_order(self):
        edges = [("S", "M1", 3), ("S", "M2", 3), ("M1", "T", 4), ("M2", "T", 4), ("S", "M3", 3), ("M3", "T", 4)]
        paths = {build(order).shortest_path("S", "T") for order in itertools.permutations(edges)}

        assert paths == {Route(7, ("S", "M1", "T"))}


class TestMutations:
    def test_set_edge_updates_existing_latency(self):
        graph = build([("A", "B", 50), ("A", "C", 10), ("C", "B", 10)])
        graph.set_edge("A", "B", 5)

        assert graph.shortest_path("A", "B") == Route(5, ("A", "B"))

    def test_remove_edge_drops_the_route(self):
        graph = build([("A", "B", 1)])
        graph.remove_edge("A", "B")

        assert graph.shortest_path("A", "B") is None

    def test_remove_node_drops_its_edges_in_both_directions(self):
        graph = build([("A", "B", 1), ("B", "C", 1), ("A", "C", 9), ("C", "B", 1)])
        graph.remove_node("B")

        assert graph.shortest_path("A", "C") == Route(9, ("A", "C"))
        assert not graph.has_node("B")
        with pytest.raises(UnknownNode):
            graph.shortest_path("A", "B")

    def test_re_added_node_starts_without_edges(self):
        graph = build([("A", "B", 1)])
        graph.remove_node("B")
        graph.add_node("B")

        assert graph.shortest_path("A", "B") is None

    def test_mutations_are_idempotent(self):
        graph = build([("A", "B", 1)])
        graph.add_node("A")
        graph.remove_edge("B", "A")
        graph.remove_node("Ghost")

        assert graph.shortest_path("A", "B") == Route(1, ("A", "B"))

    def test_set_edge_with_unknown_node_raises(self):
        with pytest.raises(UnknownNode):
            build([], nodes=["A"]).set_edge("A", "Ghost", 1)

    def test_edges_lists_current_edges(self):
        graph = build([("A", "B", 1), ("B", "C", 2)])
        graph.remove_edge("A", "B")

        assert sorted(graph.edges()) == [("B", "C", 2)]


class TestBulkBuild:
    def test_from_edges_matches_incremental_build(self):
        edges = [("A", "B", 4), ("B", "C", 4), ("A", "C", 9), ("C", "A", 1)]
        bulk = Graph.from_edges(["A", "B", "C", "D"], edges)
        incremental = build(edges, nodes=["D"])

        for src, dst in itertools.product("ABCD", repeat=2):
            assert bulk.shortest_path(src, dst) == incremental.shortest_path(src, dst)


def floyd_warshall(names, edges):
    """Reference: best (latency, hops) for every pair, O(V^3)."""
    inf = (float("inf"), float("inf"))
    best = {(a, b): ((0, 0) if a == b else inf) for a in names for b in names}
    for src, dst, w in edges:
        best[src, dst] = min(best[src, dst], (w, 1))
    for k in names:
        for i in names:
            for j in names:
                via = (best[i, k][0] + best[k, j][0], best[i, k][1] + best[k, j][1])
                if via < best[i, j]:
                    best[i, j] = via
    return best


@pytest.mark.parametrize("seed", range(200))
def test_matches_floyd_warshall_reference_on_random_graphs(seed):
    rnd = random.Random(seed)
    names = [f"N{i}" for i in range(rnd.randint(2, 9))]
    pairs = [(a, b) for a in names for b in names if a != b]
    edges = [(a, b, rnd.randint(1, 5)) for a, b in rnd.sample(pairs, rnd.randint(0, len(pairs)))]
    graph = Graph.from_edges(names, edges)
    reference = floyd_warshall(names, edges)

    for src, dst in itertools.product(names, repeat=2):
        route = graph.shortest_path(src, dst)
        expected = reference[src, dst]
        if expected[0] == float("inf"):
            assert route is None
        else:
            assert (route.total_ns, len(route.path) - 1) == expected
            assert sum(dict(((s, d), w) for s, d, w in edges)[hop] for hop in zip(route.path, route.path[1:])) == route.total_ns
