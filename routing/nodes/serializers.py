from rest_framework import serializers

from routing.models import Node
from routing.utils.constants import MAX_NAME_LENGTH
from routing.utils.fields import StrictCharField


class NodeInputSerializer(serializers.Serializer):
    name = StrictCharField(max_length=MAX_NAME_LENGTH)


class NodeOutputSerializer(serializers.ModelSerializer):
    class Meta:
        model = Node
        fields = ["id", "name"]
