from contextlib import contextmanager

from django.db import transaction

from routing.graph.dao import GraphDAO
from routing.graph.hint import default_hint


class ChangeRecorder:
    def __init__(self, version):
        self.version = version
        self.recorded = 0

    def __call__(self, op, *args):
        GraphDAO.record_change(self.version, op, list(args))
        self.recorded += 1


@contextmanager
def graph_write():
    """One transaction per graph mutation: version lock first (fixed lock order, no deadlocks), outbox row in the same commit."""
    with transaction.atomic():
        recorder = ChangeRecorder(GraphDAO.next_version())
        yield recorder
        if recorder.recorded != 1:
            raise RuntimeError("graph_write must record exactly one change")
        transaction.on_commit(lambda: default_hint().publish(recorder.version))
