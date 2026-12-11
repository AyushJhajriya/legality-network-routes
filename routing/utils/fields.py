import math
from datetime import datetime, time, timezone

from rest_framework import serializers

from routing.utils.constants import MAX_LATENCY_MS
from routing.utils.units import ms_to_ns, ns_to_ms


class StrictCharField(serializers.CharField):
    """DRF's CharField silently turns 123 into "123"; names must arrive as strings."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class LatencyField(serializers.Field):
    """Milliseconds on the wire, integer nanoseconds everywhere else."""

    default_error_messages = {
        "invalid": "Must be a number of milliseconds.",
        "not_positive": "Must be greater than 0.",
        "too_small": "Too small: rounds to 0 nanoseconds.",
        "too_large": f"Must be at most {MAX_LATENCY_MS} ms.",
    }

    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, (int, float)) or not math.isfinite(data):
            self.fail("invalid")
        if data <= 0:
            self.fail("not_positive")
        if data > MAX_LATENCY_MS:
            self.fail("too_large")
        ns = ms_to_ns(data)
        if ns == 0:
            self.fail("too_small")
        return ns

    def to_representation(self, value):
        return ns_to_ms(value)


class IsoDateTimeField(serializers.Field):
    """ISO-8601 date or datetime; naive values are UTC. A bare date means start of day, or end of day if end_of_day."""

    default_error_messages = {"invalid": "Must be an ISO-8601 date (2026-02-20) or datetime (2026-02-20T14:32:00Z)."}

    def __init__(self, end_of_day=False, **kwargs):
        self.end_of_day = end_of_day
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        try:
            value = datetime.fromisoformat(data)
        except ValueError:
            self.fail("invalid")
        if len(data) == len("YYYY-MM-DD") and self.end_of_day:
            value = datetime.combine(value.date(), time.max)
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value
