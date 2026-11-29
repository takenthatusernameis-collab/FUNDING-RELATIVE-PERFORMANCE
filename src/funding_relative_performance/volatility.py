"""Causal trailing realized volatility and inverse-volatility pair allocation."""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

DAY_MS = 86_400_000
DEFAULT_LOOKBACK_DAYS = 30
ONE = Decimal("1")
TWO = Decimal("2")
ZERO = Decimal("0")


def trailing_realized_volatility(
    candles: Iterable[dict[str, Any]],
    *,
    as_of_timestamp_ms: int,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
) -> Decimal:
    """Sample standard deviation of the last N completed daily close returns.

    Daily bars whose open timestamp is at/after the current UTC day boundary
    are excluded, so no incomplete candle or future information enters sizing.
    """
    if as_of_timestamp_ms <= 0 or lookback_days < 2:
        raise ValueError("Invalid as-of timestamp or volatility lookback")
    completed_day_boundary = (as_of_timestamp_ms // DAY_MS) * DAY_MS
    closes_by_timestamp: dict[int, Decimal] = {}
    for row in candles:
        timestamp = row.get("timestamp_ms")
        if isinstance(timestamp, bool) or not isinstance(timestamp, int):
            continue
        if timestamp <= 0 or timestamp >= completed_day_boundary:
            continue
        try:
            close = Decimal(str(row["close"]))
        except Exception as exc:
            raise ValueError("Invalid daily close in volatility history") from exc
        if not close.is_finite() or close <= ZERO:
            raise ValueError("Daily closes must be finite and positive")
        closes_by_timestamp[timestamp] = close

    ordered = [closes_by_timestamp[key] for key in sorted(closes_by_timestamp)]
    if len(ordered) < lookback_days + 1:
        raise ValueError(
            f"Insufficient completed daily closes: need {lookback_days + 1}, "
            f"found {len(ordered)}"
        )
    closes = ordered[-(lookback_days + 1):]
    returns = [current / previous - ONE for previous, current in zip(closes, closes[1:])]
    mean_return = sum(returns, ZERO) / Decimal(len(returns))
    squared_deviations = sum(
        ((value - mean_return) ** 2 for value in returns), ZERO
    )
    variance = squared_deviations / Decimal(len(returns) - 1)
    volatility = variance.sqrt()
    if not volatility.is_finite() or volatility <= ZERO:
        raise ValueError("Realized volatility must be finite and strictly positive")
    return volatility


def inverse_volatility_weights(
    long_volatility: Decimal,
    short_volatility: Decimal,
) -> tuple[Decimal, Decimal]:
    """Normalize inverse realized volatility into long/short notional weights."""
    for value, name in (
        (long_volatility, "long volatility"),
        (short_volatility, "short volatility"),
    ):
        if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
            raise ValueError(f"{name} must be a finite positive Decimal")
    long_inverse = ONE / long_volatility
    short_inverse = ONE / short_volatility
    total = long_inverse + short_inverse
    long_weight = long_inverse / total
    short_weight = short_inverse / total
    if not (ZERO < long_weight < ONE and ZERO < short_weight < ONE):
        raise ValueError("Inverse-volatility weights must be strictly between zero and one")
    if abs(long_weight + short_weight - ONE) > Decimal("1e-24"):
        raise ValueError("Inverse-volatility weights do not sum to one")
    return long_weight, short_weight


def inverse_volatility_targets(
    nav: Decimal,
    long_volatility: Decimal,
    short_volatility: Decimal,
    *,
    gross_leverage: Decimal = TWO,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Return long/short target notionals and their normalized sizing weights.

    Total gross notional is held constant at NAV × gross_leverage, isolating
    the sizing allocation from a leverage or gross-exposure change.
    """
    if not isinstance(nav, Decimal) or not nav.is_finite() or nav <= ZERO:
        raise ValueError("NAV must be a finite positive Decimal")
    if (
        not isinstance(gross_leverage, Decimal)
        or not gross_leverage.is_finite()
        or gross_leverage <= ZERO
    ):
        raise ValueError("Gross leverage must be a finite positive Decimal")
    long_weight, short_weight = inverse_volatility_weights(
        long_volatility, short_volatility
    )
    gross = nav * gross_leverage
    return gross * long_weight, gross * short_weight, long_weight, short_weight


def matched_portfolio_volatility(
    baseline_curve: list[dict[str, Any]],
    shadow_curve: list[dict[str, Any]],
    *,
    as_of_timestamp_ms: int,
    lookback_returns: int = 30,
) -> tuple[Decimal, Decimal, int]:
    """Sample daily NAV-return volatilities over matched, completed UTC dates.

    Uses the last mark of each UTC date strictly before the current date. This
    prevents a partial current-day return from affecting the leverage decision.
    """
    if as_of_timestamp_ms <= 0 or lookback_returns < 2:
        raise ValueError("Invalid as-of timestamp or portfolio-volatility lookback")
    cutoff_day = as_of_timestamp_ms // DAY_MS
    def daily_nav(curve: list[dict[str, Any]]) -> dict[int, tuple[int, Decimal]]:
        result: dict[int, Decimal] = {}
        for point in curve:
            stamp = int(point["timestamp_ms"])
            day = stamp // DAY_MS
            if day >= cutoff_day or stamp <= 0:
                continue
            nav = Decimal(str(point["nav"]))
            if not nav.is_finite() or nav <= ZERO:
                raise ValueError("Portfolio NAV history must be finite and positive")
            if day not in result or stamp > result[day][0]:
                result[day] = (stamp, nav)
        return {day: value[1] for day, value in result.items()}
    baseline = daily_nav(baseline_curve)
    shadow = daily_nav(shadow_curve)
    dates = sorted(set(baseline) & set(shadow))
    if len(dates) < lookback_returns + 1:
        raise ValueError(
            f"Insufficient matched completed portfolio days: need {lookback_returns + 1}, found {len(dates)}"
        )
    dates = dates[-(lookback_returns + 1):]
    if any(current != previous + 1 for previous, current in zip(dates, dates[1:])):
        raise ValueError("Matched portfolio history contains missing UTC days")
    def volatility(values: dict[int, Decimal]) -> Decimal:
        returns = [values[b] / values[a] - ONE for a, b in zip(dates, dates[1:])]
        mean = sum(returns, ZERO) / Decimal(len(returns))
        variance = sum(((x - mean) ** 2 for x in returns), ZERO) / Decimal(len(returns) - 1)
        result = variance.sqrt()
        if not result.is_finite() or result <= ZERO:
            raise ValueError("Matched portfolio volatility must be finite and positive")
        return result
    return volatility(baseline), volatility(shadow), len(dates) - 1


def risk_matched_gross_leverage(
    baseline_volatility: Decimal,
    shadow_volatility: Decimal,
    *,
    base_gross_leverage: Decimal = TWO,
    min_gross_leverage: Decimal = Decimal("0.5"),
    max_gross_leverage: Decimal = Decimal("5"),
) -> tuple[Decimal, Decimal]:
    """Scale shadow gross exposure to match baseline realized portfolio risk.

    Exposure may move both up and down to match baseline risk, within a
    0.5x–5x NAV gross band. Invalid inputs fail closed.
    """
    for value, name in (
        (baseline_volatility, "baseline volatility"),
        (shadow_volatility, "shadow volatility"),
        (base_gross_leverage, "base gross leverage"),
        (min_gross_leverage, "minimum gross leverage"),
        (max_gross_leverage, "maximum gross leverage"),
    ):
        if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
            raise ValueError(f"{name} must be a finite positive Decimal")
    if min_gross_leverage > base_gross_leverage or max_gross_leverage < base_gross_leverage:
        raise ValueError("Gross leverage bounds must contain the baseline")
    if min_gross_leverage > max_gross_leverage:
        raise ValueError("Minimum gross leverage exceeds maximum gross leverage")
    requested = base_gross_leverage * baseline_volatility / shadow_volatility
    actual = min(max_gross_leverage, max(min_gross_leverage, requested))
    return actual, requested
