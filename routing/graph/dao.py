from django.db import connection, transaction

from routing.models import Edge, GraphChange, GraphState, Node


class GraphDAO:
    @staticmethod
    def next_version():
        """Bump the version and hold its row lock until commit. Call first in a graph write."""
        with connection.cursor() as cursor:
            cursor.execute("UPDATE graph_state SET version = version + 1 WHERE id = 1 RETURNING version")
            row = cursor.fetchone()
        if row is None:  # row missing (fresh or flushed table): recreate, then bump
            GraphState.objects.get_or_create(pk=1)
            return GraphDAO.next_version()
        return row[0]

    @staticmethod
    def record_change(version, op, args):
        GraphChange.objects.create(version=version, op=op, args=args)

    @staticmethod
    def current_version():
        return GraphState.objects.filter(pk=1).values_list("version", flat=True).first() or 0

    @staticmethod
    def changes_after(version):
        return list(
            GraphChange.objects.filter(version__gt=version)
            .order_by("version")
            .values_list("version", "op", "args")
        )

    @staticmethod
    def snapshot():
        """Version, node names and edges read from one consistent point in time."""
        nested = connection.in_atomic_block
        with transaction.atomic():
            if not nested:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            version = GraphDAO.current_version()
            names = list(Node.objects.values_list("name", flat=True))
            edges = list(Edge.objects.values_list("source__name", "destination__name", "latency_ns"))
        return version, names, edges

    @staticmethod
    def prune(keep):
        cutoff = GraphDAO.current_version() - keep
        deleted, _ = GraphChange.objects.filter(version__lte=cutoff).delete()
        return deleted
