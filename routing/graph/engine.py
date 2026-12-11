"""In-memory directed graph with integer-nanosecond weights. Pure Python: no Django imports."""
from heapq import heappop, heappush
from typing import NamedTuple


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
        self._in = []        # id -> {predecessor_id}, makes node removal O(degree)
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
            self._in.append(set())
        self._ids[name] = node_id

    def remove_node(self, name):
        node_id = self._ids.pop(name, None)
        if node_id is None:
            return
        for neighbour in self._out[node_id]:
            self._in[neighbour].discard(node_id)
        for predecessor in self._in[node_id]:
            del self._out[predecessor][node_id]
        self._out[node_id] = {}
        self._in[node_id] = set()
        self._names[node_id] = None
        self._free.append(node_id)

    def set_edge(self, source, destination, latency_ns):
        u, v = self._id(source), self._id(destination)
        self._out[u][v] = latency_ns
        self._in[v].add(u)

    def remove_edge(self, source, destination):
        u, v = self._ids.get(source), self._ids.get(destination)
        if u is None or v is None or v not in self._out[u]:
            return
        del self._out[u][v]
        self._in[v].discard(u)

    def edges(self):
        for u, neighbours in enumerate(self._out):
            for v, latency_ns in neighbours.items():
                yield self._names[u], self._names[v], latency_ns

    def shortest_path(self, source, destination):
        """Dijkstra ordered by (latency, hops); full ties keep the alphabetically smallest predecessor."""
        start, target = self._id(source), self._id(destination)
        if start == target:
            return Route(0, (source,))

        names, out = self._names, self._out
        best = {start: (0, 0)}       # id -> (latency_ns, hops)
        previous = {}
        settled = set()
        heap = [(0, 0, start)]

        while heap:
            latency, hops, u = heappop(heap)
            if u in settled:
                continue
            if u == target:
                return Route(latency, self._walk_back(previous, start, target))
            settled.add(u)
            for v, weight in out[u].items():
                if v in settled:
                    continue
                candidate = (latency + weight, hops + 1)
                current = best.get(v)
                if current is None or candidate < current:
                    best[v] = candidate
                    previous[v] = u
                    heappush(heap, (candidate[0], candidate[1], v))
                elif candidate == current and names[u] < names[previous[v]]:
                    previous[v] = u
        return None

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
