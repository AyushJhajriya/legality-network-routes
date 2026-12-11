"""In-memory directed graph with integer-nanosecond weights. Pure Python: no Django imports."""
from heapq import heappop, heappush
from typing import NamedTuple

UNREACHABLE = (float("inf"), 0)


class Route(NamedTuple):
    total_ns: int
    path: tuple


class UnknownNode(KeyError):
    def __init__(self, name):
        super().__init__(name)
        self.name = name


class Graph:
    def __init__(self):
        self._ids = {}       # name -> dense int id
        self._names = []     # id -> name (None for a freed slot)
        self._out = []       # id -> {neighbour_id: latency_ns}
        self._in = []        # id -> {predecessor_id: latency_ns}: backward search + O(degree) node removal
        self._free = []      # freed ids, reused so arrays don't grow under churn

    @classmethod
    def from_edges(cls, node_names, edges):
        graph = cls()
        for name in node_names:
            graph.add_node(name)
        for source, destination, latency_ns in edges:
            graph.set_edge(source, destination, latency_ns)
        return graph

    def has_node(self, name):
        return name in self._ids

    def add_node(self, name):
        if name in self._ids:
            return
        if self._free:
            node_id = self._free.pop()
            self._names[node_id] = name
        else:
            node_id = len(self._names)
            self._names.append(name)
            self._out.append({})
            self._in.append({})
        self._ids[name] = node_id

    def remove_node(self, name):
        node_id = self._ids.pop(name, None)
        if node_id is None:
            return
        for neighbour in self._out[node_id]:
            del self._in[neighbour][node_id]
        for predecessor in self._in[node_id]:
            del self._out[predecessor][node_id]
        self._out[node_id] = {}
        self._in[node_id] = {}
        self._names[node_id] = None
        self._free.append(node_id)

    def set_edge(self, source, destination, latency_ns):
        u, v = self._id(source), self._id(destination)
        self._out[u][v] = latency_ns
        self._in[v][u] = latency_ns

    def remove_edge(self, source, destination):
        u, v = self._ids.get(source), self._ids.get(destination)
        if u is None or v is None or v not in self._out[u]:
            return
        del self._out[u][v]
        del self._in[v][u]

    def edges(self):
        for u, neighbours in enumerate(self._out):
            for v, latency_ns in neighbours.items():
                yield self._names[u], self._names[v], latency_ns

    def shortest_path(self, source, destination):
        """Cheapest route by (latency, hops); full ties keep the alphabetically smallest predecessor.

        Same answer as one-directional Dijkstra, ties included, in two cheaper phases:
        1. bidirectional search finds the best cost and exact distances-to-target near the target;
        2. A* guided by those distances explores only nodes that can lie on a best route.
        """
        start, target = self._id(source), self._id(destination)
        if start == target:
            return Route(0, (source,))
        found = self._bidirectional_cost(start, target)
        if found is None:
            return None
        cost, to_target, horizon = found
        return Route(cost[0], self._canonical_path(start, target, cost, to_target, horizon))

    def _bidirectional_cost(self, start, target):
        """Best (latency, hops) from start to target, plus exact backward distances and the backward frontier."""
        forward, backward = {start: (0, 0)}, {target: (0, 0)}
        forward_heap, backward_heap = [(0, 0, start)], [(0, 0, target)]
        forward_done, backward_done = set(), set()
        best = None
        while forward_heap and backward_heap:
            forward_top, backward_top = forward_heap[0][:2], backward_heap[0][:2]
            if best is not None and add(forward_top, backward_top) >= best:
                break
            if forward_top <= backward_top:
                heap, dist, done, other, edges = forward_heap, forward, forward_done, backward, self._out
            else:
                heap, dist, done, other, edges = backward_heap, backward, backward_done, forward, self._in
            latency, hops, u = heappop(heap)
            if u in done:
                continue
            done.add(u)
            for v, weight in edges[u].items():
                candidate = (latency + weight, hops + 1)
                if v not in dist or candidate < dist[v]:
                    dist[v] = candidate
                    heappush(heap, (candidate[0], candidate[1], v))
                if v in other:
                    total = add(candidate, other[v])
                    if best is None or total < best:
                        best = total
        if best is None:
            return None
        horizon = backward_heap[0][:2] if backward_heap else UNREACHABLE
        return best, {node: backward[node] for node in backward_done}, horizon

    def _canonical_path(self, start, target, cost, to_target, horizon):
        """A* with a consistent heuristic; keeps going past the target until every node that could tie is settled."""
        names, out = self._names, self._out

        def estimate(node):  # exact if the backward search settled it, else a lower bound
            return to_target.get(node, horizon)

        best = {start: (0, 0)}
        previous = {}
        settled = set()
        first = estimate(start)
        heap = [(first[0], first[1], start)]
        while heap:
            latency, hops, u = heappop(heap)
            if (latency, hops) > cost:
                break
            if u in settled:
                continue
            settled.add(u)
            reached = best[u]
            for v, weight in out[u].items():
                candidate = (reached[0] + weight, reached[1] + 1)
                current = best.get(v)
                if current is None or candidate < current:
                    best[v] = candidate
                    previous[v] = u
                    priority = add(candidate, estimate(v))
                    if priority <= cost:
                        heappush(heap, (priority[0], priority[1], v))
                elif candidate == current and names[u] < names[previous[v]]:
                    previous[v] = u
        return self._walk_back(previous, start, target)

    def _walk_back(self, previous, start, target):
        path = [target]
        while path[-1] != start:
            path.append(previous[path[-1]])
        return tuple(self._names[node_id] for node_id in reversed(path))

    def _id(self, name):
        try:
            return self._ids[name]
        except KeyError:
            raise UnknownNode(name) from None


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])
