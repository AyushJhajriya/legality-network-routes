"""Latency is stored and summed as integer nanoseconds; milliseconds exist only at the API edge."""
import math
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

from routing.utils.constants import NS_PER_MS


def ms_to_ns(ms):
    if not math.isfinite(ms):
        raise ValueError("latency must be a finite number")
    # repr() gives the shortest string that round-trips, so 12.3456 stays "12.3456", not 12.34559999...
    scaled = Decimal(repr(ms)) * NS_PER_MS
    try:
        return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    except InvalidOperation:
        raise ValueError("latency is out of range") from None


def ns_to_ms(ns):
    return ns / NS_PER_MS
