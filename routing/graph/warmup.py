import logging

from django.db import DatabaseError

from routing.graph.sync import graph_sync

logger = logging.getLogger(__name__)


def warm_up():
    """Build this worker's graph at boot so the first request doesn't pay for it."""
    try:
        graph_sync.current()
        logger.info("Graph warmed up at version %s", graph_sync.version)
    except DatabaseError:
        logger.exception("Graph warm-up failed; the first request will build it")
