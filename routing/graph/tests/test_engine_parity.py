"""The engine must return exactly what plain one-directional Dijkstra returns, ties included, while doing far less work."""
import random
from heapq import heappop, heappush

import pytest

from routing.graph import engine
from routing.graph.engine import Graph, Route
from routing.graph.seed import random_network

MS = 1_000_000


def reference_shortest_path(names, edges, source, destination):
    """Textbook Dijkstra on (latency, hops); full ties keep the alphabetically smallest predecessor."""
    if source == destination:
        return Route(0, (source,))
    out = {name: {} for name in names}
    for u, v, latency in edges:
        out[u][v] = latency
    best, previous, settled, heap = {source: (0, 0)}, {}, set(), [(0, 0, source)]
    while heap:
        latency, hops, u = heappop(heap)
        if u in settled:
            continue
        if u == destination:
            path = [u]
            while path[-1] != source:
                path.append(previous[path[-1]])
            return Route(latency, tuple(reversed(path)))
        settled.add(u)
        for v, weight in out[u].items():
            if v in settled:
                continue
            candidate = (latency + weight, hops + 1)
            if v not in best or candidate < best[v]:
                best[v], previous[v] = candidate, u
                heappush(heap, (*candidate, v))
            elif candidate == best[v] and u < previous[v]:
                previous[v] = u
    return None


def tie_heavy_graph(rng, size, density):
    """Few distinct latencies, so many equal-cost routes exist."""
    names = [f"N{i:03d}" for i in range(size)]
    rng.shuffle(names)  # insertion order must not matter
    edges = [(u, v, rng.choice((1, 2, 3)) * MS) for u in names for v in names if u != v and rng.random() < density]
    return names, edges


@pytest.mark.parametrize("seed", range(120))
def test_matches_reference_on_every_pair_of_tie_heavy_graphs(seed):
    rng = random.Random(seed)
    names, edges = tie_heavy_graph(rng, size=rng.randint(2, 25), density=rng.choice((0.05, 0.15, 0.3, 0.6)))
    graph = Graph.from_edges(names, edges)

    for source in names:
        for destination in names:
            assert graph.shortest_path(source, destination) == reference_shortest_path(names, edges, source, destination)


@pytest.mark.parametrize("seed", range(5))
def test_matches_reference_on_larger_random_networks(seed):
    names, indexed = random_network(2_000, 3, MS, 4 * MS, seed)  # 4 distinct latencies → frequent ties
    edges = [(names[s], names[d], ns) for s, d, ns in indexed]
    graph = Graph.from_edges(names, edges)
    rng = random.Random(seed)

    for _ in range(60):
        source, destination = rng.sample(names, 2)
        assert graph.shortest_path(source, destination) == reference_shortest_path(names, edges, source, destination)


class TestDirection:
    def test_one_way_ring_must_go_the_long_way_round(self):
        graph = Graph.from_edges("ABCD", [("A", "B", MS), ("B", "C", MS), ("C", "D", MS), ("D", "A", MS)])

        assert graph.shortest_path("D", "C") == Route(3 * MS, ("D", "A", "B", "C"))

    def test_reverse_of_a_one_way_chain_has_no_path(self):
        graph = Graph.from_edges("ABC", [("A", "B", MS), ("B", "C", MS)])

        assert graph.shortest_path("C", "A") is None
        assert graph.shortest_path("B", "A") is None

    def test_a_cheap_edge_pointing_the_wrong_way_is_ignored(self):
        graph = Graph.from_edges("ABC", [("A", "C", 10 * MS), ("C", "B", MS), ("B", "A", MS)])

        assert graph.shortest_path("A", "C") == Route(10 * MS, ("A", "C"))

    def test_target_with_no_incoming_edges_is_unreachable(self):
        graph = Graph.from_edges("ABC", [("A", "B", MS), ("C", "A", MS)])

        assert graph.shortest_path("A", "C") is None


def test_searches_a_small_fraction_of_the_graph(monkeypatch):
    names, indexed = random_network(5_000, 5, MS // 2, 50 * MS, 42)
    graph = Graph.from_edges(names, ((names[s], names[d], ns) for s, d, ns in indexed))
    pops = 0

    def counting_heappop(heap):
        nonlocal pops
        pops += 1
        return heappop(heap)

    monkeypatch.setattr(engine, "heappop", counting_heappop)
    rng = random.Random(1)
    for _ in range(100):
        graph.shortest_path(*rng.sample(names, 2))

    # One-directional Dijkstra pops ~2,500 entries per query here.
    assert pops / 100 < 800
