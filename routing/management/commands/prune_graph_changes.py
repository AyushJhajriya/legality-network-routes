from django.conf import settings
from django.core.management.base import BaseCommand

from routing.graph.dao import GraphDAO


class Command(BaseCommand):
    help = "Delete old graph change-log rows. Workers further behind than this rebuild from the database."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=settings.GRAPH_CHANGES_KEEP)

    def handle(self, *args, keep, **options):
        deleted = GraphDAO.prune(keep)
        self.stdout.write(f"Pruned {deleted} change(s); kept the latest {keep}.")
