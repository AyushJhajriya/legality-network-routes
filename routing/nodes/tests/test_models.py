import pytest
from django.db import IntegrityError, transaction

from routing.models import Node

pytestmark = pytest.mark.django_db


def violates_constraint(**create_kwargs):
    model = create_kwargs.pop("model")
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(**create_kwargs)
    return True


@pytest.fixture
def a():
    return Node.objects.create(name="ServerA")


@pytest.fixture
def b():
    return Node.objects.create(name="ServerB")


class TestNode:
    @pytest.mark.usefixtures("a")
    def test_names_are_unique(self):
        assert violates_constraint(model=Node, name="ServerA")

    def test_names_are_case_sensitive(self, a):
        assert Node.objects.create(name="servera").pk != a.pk

    def test_name_cannot_be_empty(self):
        assert violates_constraint(model=Node, name="")
