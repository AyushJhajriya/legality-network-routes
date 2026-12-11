"""Deterministic random networks for load testing."""
import random


def node_name(index):
    return f"node-{index:05d}"


def random_network(nodes, out_degree, min_latency_ns, max_latency_ns, seed):
    """Names, plus out_degree edges per node to distinct other nodes: (source index, destination index, latency_ns)."""
    rng = random.Random(seed)
    names = [node_name(i + 1) for i in range(nodes)]
    edges = []
    for source in range(nodes):
        for target in rng.sample(range(nodes - 1), out_degree):
            destination = target if target < source else target + 1  # skip self
            edges.append((source, destination, rng.randint(min_latency_ns, max_latency_ns)))
    return names, edges
