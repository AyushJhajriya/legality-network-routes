from rest_framework import serializers

from routing.utils.constants import MAX_NAME_LENGTH
from routing.utils.fields import LatencyField, StrictCharField


class EdgeInputSerializer(serializers.Serializer):
    source = StrictCharField(max_length=MAX_NAME_LENGTH)
    destination = StrictCharField(max_length=MAX_NAME_LENGTH)
    latency = LatencyField()


class EdgeOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    source = serializers.CharField(source="source.name")
    destination = serializers.CharField(source="destination.name")
    latency = LatencyField(source="latency_ns")
