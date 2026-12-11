import time

from django.conf import settings

from routing.graph.changes import APPLY, REBUILD
from routing.graph.dao import GraphDAO
from routing.graph.engine import Graph, UnknownNode
from routing.graph.hint import default_hint


class ChangeGap(Exception):
    """A needed change was pruned from the log."""


class GraphSync:
    """Keeps this process's in-memory graph in step with the database change log.

    Updates the graph in place, so it assumes one request at a time per process (gunicorn sync workers).
    """

    def __init__(self, hint=None, poll_seconds=None, clock=time.monotonic):
        self._hint = hint
        self._poll_seconds = settings.GRAPH_SYNC_POLL_SECONDS if poll_seconds is None else poll_seconds
        self._clock = clock
        self._last_db_check = float("-inf")
        self.graph = None
        self.version = 0
        self.rebuilds = 0

    def current(self):
        if self.graph is None:
            self._rebuild()
        else:
            latest = self._latest_version()
            if latest > self.version:
                self._catch_up(latest)
        return self.graph

    def _latest_version(self):
        hint = self._hint or default_hint()
        hinted = hint.read()
        now = self._clock()
        # The database is checked when the hint is unavailable, and periodically in case a hint publish was lost.
        if hinted is None or now - self._last_db_check >= self._poll_seconds:
            self._last_db_check = now
            latest = GraphDAO.current_version()
            if hinted is None:
                hint.publish(latest)  # re-seed after a Redis restart so later requests skip the DB
            elif hinted > latest:
                hint.replace(hinted, latest)  # hints follow commits, so one ahead of the DB is stale
            return latest
        return hinted

    def _catch_up(self, latest):
        try:
            for version, op, args in GraphDAO.changes_after(self.version):
                if version != self.version + 1 or op == REBUILD:
                    raise ChangeGap(version)
                APPLY[op](self.graph, *args)
                self.version = version
            if self.version < latest:
                database_version = GraphDAO.current_version()
                if self.version < database_version:  # the needed changes were pruned entirely
                    raise ChangeGap(latest)
                (self._hint or default_hint()).replace(latest, database_version)
        except (ChangeGap, UnknownNode, KeyError):
            self._rebuild()

    def _rebuild(self):
        version, names, edges = GraphDAO.snapshot()
        self.graph = Graph.from_edges(names, edges)
        self.version = version
        self.rebuilds += 1
        self._last_db_check = self._clock()
        (self._hint or default_hint()).publish(version)


graph_sync = GraphSync()
