from django.db import IntegrityError

from routing.edges.dao import EdgeDAO
from routing.edges.helpers import is_foreign_key_violation, missing_names
from routing.graph.changes import REMOVE_EDGE, SET_EDGE
from routing.graph.publisher import graph_write
from routing.nodes.dao import NodeDAO
from routing.utils.exceptions import ResourceNotFound, ValidationFailed
from routing.utils.helpers import violated_constraint


class EdgeService:
    @staticmethod
    def create_edge(source, destination, latency_ns):
        if source == destination:
            raise ValidationFailed("Source and destination must be different nodes.")

        try:
            with graph_write() as record:
                nodes = NodeDAO.get_by_names((source, destination))
                missing = missing_names((source, destination), nodes)
                if missing:
                    raise ValidationFailed(f"Node(s) not found: {', '.join(missing)}")
                edge = EdgeDAO.create(nodes[source], nodes[destination], latency_ns)
                record(SET_EDGE, source, destination, latency_ns)
                return edge
        except IntegrityError as exc:
            constraint = violated_constraint(exc)
            if constraint == "edge_unique_direction":
                raise ValidationFailed(f"An edge from '{source}' to '{destination}' already exists.")
            if is_foreign_key_violation(constraint):  # node deleted between lookup and commit
                raise ValidationFailed(f"Node(s) not found: {source}, {destination}")
            raise

    @staticmethod
    def list_edges():
        return EdgeDAO.list_all()

    @staticmethod
    def delete_edge(edge_id):
        with graph_write() as record:
            edge = EdgeDAO.get_by_id(edge_id)
            if edge is None:
                raise ResourceNotFound(f"Edge {edge_id} not found.")
            EdgeDAO.delete(edge)
            record(REMOVE_EDGE, edge.source.name, edge.destination.name)
