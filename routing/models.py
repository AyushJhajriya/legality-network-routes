from django.db import models
from django.db.models import F, Q

from routing.utils.constants import MAX_NAME_LENGTH


class Node(models.Model):
    name = models.CharField(max_length=MAX_NAME_LENGTH)

    class Meta:
        db_table = "nodes"
        # UniqueConstraint (not unique=True) skips Postgres' unused LIKE index.
        constraints = [
            models.UniqueConstraint(fields=["name"], name="node_name_unique"),
            models.CheckConstraint(condition=~Q(name=""), name="node_name_not_empty"),
        ]

    def __str__(self):
        return self.name


class Edge(models.Model):
    # The (source, destination) unique index already serves lookups by source.
    source = models.ForeignKey(
        Node, on_delete=models.CASCADE, related_name="outgoing", db_index=False
    )
    destination = models.ForeignKey(Node, on_delete=models.CASCADE, related_name="incoming")
    latency_ns = models.BigIntegerField()  # nanoseconds; integer sums are exact

    class Meta:
        db_table = "edges"
        constraints = [
            models.UniqueConstraint(fields=["source", "destination"], name="edge_unique_direction"),
            models.CheckConstraint(condition=Q(latency_ns__gt=0), name="edge_latency_positive"),
            models.CheckConstraint(condition=~Q(source=F("destination")), name="edge_no_self_loop"),
        ]

    def __str__(self):
        return f"{self.source_id}->{self.destination_id} ({self.latency_ns}ns)"


class RouteQuery(models.Model):
    # Names, not FKs: history must stay readable after nodes are deleted.
    source = models.CharField(max_length=MAX_NAME_LENGTH)
    destination = models.CharField(max_length=MAX_NAME_LENGTH)
    total_latency_ns = models.BigIntegerField()
    path = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "route_queries"
        # One index per filter shape, each ending in the sort key, so history reads are index scans with LIMIT.
        indexes = [
            models.Index(fields=["-created_at", "-id"], name="routequery_created_idx"),
            models.Index(fields=["source", "-created_at", "-id"], name="routequery_src_idx"),
            models.Index(fields=["source", "destination", "-created_at", "-id"], name="routequery_src_dst_idx"),
            models.Index(fields=["destination", "-created_at", "-id"], name="routequery_dst_idx"),
        ]


class GraphState(models.Model):
    """Single row; its row lock serialises graph writes so versions commit in order, gap-free."""

    version = models.BigIntegerField(default=0)

    class Meta:
        db_table = "graph_state"


class GraphChange(models.Model):
    """Transactional outbox: written in the same transaction as the node/edge change it describes."""

    version = models.BigIntegerField(primary_key=True)
    op = models.CharField(max_length=16)
    args = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "graph_changes"
