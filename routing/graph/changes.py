"""The change-log vocabulary: what a recorded change is and how a worker applies it."""
from routing.graph.engine import Graph

ADD_NODE = "add_node"
REMOVE_NODE = "remove_node"
SET_EDGE = "set_edge"
REMOVE_EDGE = "remove_edge"
# Bulk loads record this instead of one change per row; workers reload from the database.
REBUILD = "rebuild"

APPLY = {
    ADD_NODE: Graph.add_node,
    REMOVE_NODE: Graph.remove_node,
    SET_EDGE: Graph.set_edge,
    REMOVE_EDGE: Graph.remove_edge,
}
