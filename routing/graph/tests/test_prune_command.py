import pytest
from django.core.management import call_command

from routing.models import GraphChange
from routing.nodes.services import NodeService

pytestmark = pytest.mark.django_db


def test_keeps_only_the_latest_changes(capsys):
    for name in "ABCDE":
        NodeService.create_node(name)

    call_command("prune_graph_changes", keep=2)

    assert list(GraphChange.objects.order_by("version").values_list("version", flat=True)) == [4, 5]
    assert "Pruned 3 change(s)" in capsys.readouterr().out
