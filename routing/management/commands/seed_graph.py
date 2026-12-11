from django.core.management.base import BaseCommand, CommandError

from routing.graph.changes import REBUILD
from routing.graph.publisher import graph_write
from routing.graph.seed import random_network
from routing.models import Edge, Node
from routing.utils.units import ms_to_ns

BATCH = 5000


class Command(BaseCommand):
    help = "Replace the graph with a random network (for load tests). Route history is kept."

    def add_arguments(self, parser):
        parser.add_argument("--nodes", type=int, default=10_000)
        parser.add_argument("--out-degree", type=int, default=5)
        parser.add_argument("--min-latency-ms", type=float, default=0.5)
        parser.add_argument("--max-latency-ms", type=float, default=50.0)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--clear", action="store_true", help="delete the existing nodes and edges first")

    def handle(self, *args, nodes, out_degree, min_latency_ms, max_latency_ms, seed, clear, **options):
        if not 0 < out_degree < nodes:
            raise CommandError("out-degree must be between 1 and nodes - 1.")
        names, edges = random_network(nodes, out_degree, ms_to_ns(min_latency_ms), ms_to_ns(max_latency_ms), seed)

        with graph_write() as record:
            if Node.objects.exists():
                if not clear:
                    raise CommandError("The graph is not empty; pass --clear to replace it.")
                Edge.objects.all().delete()
                Node.objects.all().delete()
            created = Node.objects.bulk_create([Node(name=name) for name in names], batch_size=BATCH)
            ids = [node.pk for node in created]
            Edge.objects.bulk_create(
                [Edge(source_id=ids[s], destination_id=ids[d], latency_ns=ns) for s, d, ns in edges], batch_size=BATCH
            )
            record(REBUILD)

        self.stdout.write(f"Seeded {len(names)} nodes and {len(edges)} edges (seed {seed}).")
