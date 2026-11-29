from decimal import Decimal as D

import pytest

from funding_relative_performance.volatility import (
    inverse_volatility_targets,
    inverse_volatility_weights,
    trailing_realized_volatility,
)

DAY = 86_400_000
AS_OF = 200 * DAY + 12 * 60 * 60 * 1000


def candle(day: int, close: str) -> dict:
    return {"timestamp_ms": day * DAY, "close": close}


def test_lower_volatility_asset_receives_larger_weight():
    long_weight, short_weight = inverse_volatility_weights(D("0.01"), D("0.03"))
    assert long_weight == D("0.75")
    assert short_weight == D("0.25")


def test_inverse_volatility_targets_preserve_total_gross_exposure():
    long_notional, short_notional, long_weight, short_weight = inverse_volatility_targets(
        D("100"), D("0.01"), D("0.03")
    )
    assert long_notional == D("150")
    assert short_notional == D("50")
    assert long_notional + short_notional == D("200")
    assert long_weight + short_weight == D("1")


def test_realized_volatility_uses_only_completed_daily_closes():
    candles = [candle(i, str(100 + i)) for i in range(1, 32)]
    # The current UTC-day candle is deliberately extreme and must be excluded.
    candles.append(candle(AS_OF // DAY, "1000000"))
    volatility = trailing_realized_volatility(
        candles, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    expected_rows = [candle(i, str(100 + i)) for i in range(1, 32)]
    assert volatility == trailing_realized_volatility(
        expected_rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    assert volatility > 0


def test_duplicate_timestamps_are_deduplicated():
    rows = [candle(i, str(100 + i)) for i in range(1, 32)]
    rows.append(candle(31, "131"))
    assert trailing_realized_volatility(
        rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    ) > 0


def test_insufficient_completed_closes_fail_closed():
    rows = [candle(i, str(100 + i)) for i in range(1, 31)]
    with pytest.raises(ValueError, match="Insufficient completed"):
        trailing_realized_volatility(
            rows, as_of_timestamp_ms=AS_OF, lookback_days=30
        )


@pytest.mark.parametrize("long_vol,short_vol", [
    (D("0"), D("0.01")),
    (D("-0.01"), D("0.01")),
    (D("NaN"), D("0.01")),
])
def test_invalid_volatility_fails_closed(long_vol, short_vol):
    with pytest.raises(ValueError):
        inverse_volatility_weights(long_vol, short_vol)


def test_same_volatility_produces_equal_weights():
    assert inverse_volatility_weights(D("0.02"), D("0.02")) == (D("0.5"), D("0.5"))
