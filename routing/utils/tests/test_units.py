import math

import pytest

from routing.utils.units import ms_to_ns, ns_to_ms


class TestMsToNs:
    @pytest.mark.parametrize(
        "ms, expected",
        [(12.5, 12_500_000), (1, 1_000_000), (0.001, 1_000), (12.3456, 12_345_600), (0.000001, 1)],
    )
    def test_converts_up_to_six_decimals_exactly(self, ms, expected):
        assert ms_to_ns(ms) == expected

    def test_returns_int(self):
        assert type(ms_to_ns(12.5)) is int

    @pytest.mark.parametrize(
        "ms, expected",
        [(1.0000005, 1_000_000), (1.0000015, 1_000_002), (1.0000016, 1_000_002)],
        ids=["half-to-even-down", "half-to-even-up", "nearest"],
    )
    def test_rounds_finer_than_nanosecond_half_to_even(self, ms, expected):
        assert ms_to_ns(ms) == expected

    @pytest.mark.parametrize("ms", [math.nan, math.inf, -math.inf])
    def test_rejects_non_finite(self, ms):
        with pytest.raises(ValueError):
            ms_to_ns(ms)

    @pytest.mark.parametrize("ms", [1e308, -1e308, 1e30])
    def test_rejects_values_beyond_decimal_precision(self, ms):
        with pytest.raises(ValueError):
            ms_to_ns(ms)


class TestNsToMs:
    def test_converts_back_to_milliseconds(self):
        assert ns_to_ms(23_400_000) == 23.4
        assert ns_to_ms(12_345_600) == 12.3456

    @pytest.mark.parametrize(
        "a, b, expected", [(0.1, 0.2, 0.3), (0.1, 0.7, 0.8), (1.1, 0.1, 1.2)]
    )
    def test_integer_sum_avoids_float_drift(self, a, b, expected):
        assert a + b != expected
        assert ns_to_ms(ms_to_ns(a) + ms_to_ns(b)) == expected
