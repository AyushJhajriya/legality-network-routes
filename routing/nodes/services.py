from django.db import IntegrityError

from routing.graph.changes import ADD_NODE, REMOVE_NODE
from routing.graph.publisher import graph_write
from routing.nodes.dao import NodeDAO
from routing.utils.exceptions import ResourceNotFound, ValidationFailed
from routing.utils.helpers import violated_constraint


class NodeService:
    @staticmethod
    def create_node(name):
        # No exists() pre-check: the unique constraint is the race-safe source of truth.
        try:
            with graph_write() as record:
                node = NodeDAO.create(name)
                record(ADD_NODE, name)
                return node
        except IntegrityError as exc:
            if violated_constraint(exc) != "node_name_unique":
                raise
            message = f"A node named '{name}' already exists."
            raise ValidationFailed(f"name: {message}", details={"name": [message]})

    @staticmethod
    def list_nodes():
        return NodeDAO.list_all()

    @staticmethod
    def delete_node(node_id):
        with graph_write() as record:
            node = NodeDAO.get_by_id(node_id)
            if node is None:
                raise ResourceNotFound(f"Node {node_id} not found.")
            NodeDAO.delete(node)
            record(REMOVE_NODE, node.name)  # the engine drops the node's edges itself
