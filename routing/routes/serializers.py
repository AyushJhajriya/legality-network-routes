from rest_framework import serializers

from routing.utils.constants import DEFAULT_HISTORY_LIMIT, MAX_HISTORY_LIMIT, MAX_NAME_LENGTH
from routing.utils.fields import IsoDateTimeField, LatencyField, StrictCharField


class ShortestRouteInputSerializer(serializers.Serializer):
    source = StrictCharField(max_length=MAX_NAME_LENGTH)
    destination = StrictCharField(max_length=MAX_NAME_LENGTH)


class ShortestRouteOutputSerializer(serializers.Serializer):
    total_latency = LatencyField(source="total_ns")
    path = serializers.ListField(child=serializers.CharField())


class RouteHistoryQuerySerializer(serializers.Serializer):
    source = StrictCharField(max_length=MAX_NAME_LENGTH, required=False)
    destination = StrictCharField(max_length=MAX_NAME_LENGTH, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=MAX_HISTORY_LIMIT, default=DEFAULT_HISTORY_LIMIT)
    date_from = IsoDateTimeField(required=False)
    date_to = IsoDateTimeField(required=False, end_of_day=True)

    def validate(self, attrs):
        date_from, date_to = attrs.get("date_from"), attrs.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError("date_from must not be after date_to.")
        return attrs


class RouteHistoryOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    source = serializers.CharField()
    destination = serializers.CharField()
    total_latency = LatencyField(source="total_latency_ns")
    path = serializers.ListField(child=serializers.CharField())
    created_at = serializers.DateTimeField(format="%Y-%m-%dT%H:%M:%SZ")  # spec format, always UTC
