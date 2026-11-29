"""Causal paired-return volatility allocation and risk-matching overlay."""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

DAY_MS = 86_400_000
DEFAULT_LOOKBACK_DAYS = 30
ONE = Decimal("1")
TWO = Decimal("2")
ZERO = Decimal("0")


def _stddev(values: list[Decimal]) -> Decimal:
    if len(values) < 2:
        return ZERO
    mean = sum(values, ZERO) / Decimal(len(values))
    variance = sum(((value - mean) ** 2 for value in values), ZERO)
    return (variance / Decimal(len(values) - 1)).sqrt()


def paired_daily_returns(
    long_candles: Iterable[dict[str, Any]],
    short_candles: Iterable[dict[str, Any]],
    *,
    as_of_timestamp_ms: int,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
) -> list[tuple[Decimal, Decimal]]:
    """Return synchronized long/short daily close returns from completed UTC bars."""
    if as_of_timestamp_ms <= 0 or lookback_days < 2:
        raise ValueError("Invalid as-of timestamp or volatility lookback")
    cutoff_ms = (as_of_timestamp_ms // DAY_MS) * DAY_MS

    def closes(rows: Iterable[dict[str, Any]]) -> dict[int, Decimal]:
        result: dict[int, Decimal] = {}
        for row in rows:
            stamp = row.get("timestamp_ms")
            if isinstance(stamp, bool) or not isinstance(stamp, int):
                continue
            if stamp <= 0 or stamp >= cutoff_ms:
                continue
            try:
                close = Decimal(str(row["close"]))
            except Exception as exc:
                raise ValueError("Invalid daily close in paired volatility history") from exc
            if not close.is_finite() or close <= ZERO:
                raise ValueError("Paired daily closes must be finite and positive")
            result[stamp] = close
        return result

    long_by_stamp = closes(long_candles)
    short_by_stamp = closes(short_candles)
    common = sorted(set(long_by_stamp) & set(short_by_stamp))[-(lookback_days + 1):]
    if len(common) < lookback_days + 1:
        return []
    return [
        (
            long_by_stamp[current] / long_by_stamp[previous] - ONE,
            short_by_stamp[current] / short_by_stamp[previous] - ONE,
        )
        for previous, current in zip(common, common[1:])
    ][-lookback_days:]


def paired_inverse_volatility_profile(
    long_candles: Iterable[dict[str, Any]],
    short_candles: Iterable[dict[str, Any]],
    *,
    as_of_timestamp_ms: int,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
) -> dict[str, Decimal | int | str]:
    """Copy Trend-Quality's inverse-vol allocation plus equal-risk leverage overlay.

    The pair's exact same 30 synchronized completed daily returns are used for:
    (1) inverse-vol leg weights; (2) equal-exposure pair volatility; and
    (3) inverse-volatility pair volatility. Gross leverage only increases when
    the alternative pair is less volatile than the equal-exposure pair.
    """
    returns = paired_daily_returns(
        long_candles, short_candles,
        as_of_timestamp_ms=as_of_timestamp_ms,
        lookback_days=lookback_days,
    )
    if len(returns) < lookback_days:
        return {
            "long_volatility": ONE,
            "short_volatility": ONE,
            "long_weight": Decimal("0.5"),
            "short_weight": Decimal("0.5"),
            "equal_exposure_volatility": ZERO,
            "alternative_base_volatility": ZERO,
            "leverage_multiplier": ONE,
            "estimated_volatility_reduction": ZERO,
            "observations": len(returns),
            "status": "INSUFFICIENT_30_DAY_HISTORY_EQUAL_WEIGHTS_FALLBACK",
        }

    long_returns = [row[0] for row in returns]
    short_returns = [row[1] for row in returns]
    long_vol = _stddev(long_returns)
    short_vol = _stddev(short_returns)
    if long_vol <= ZERO or short_vol <= ZERO:
        long_weight = short_weight = Decimal("0.5")
    else:
        long_weight = short_vol / (long_vol + short_vol)
        short_weight = ONE - long_weight

    equal_returns = [
        long_return - short_return
        for long_return, short_return in returns
    ]
    alternative_returns = [
        TWO * (long_weight * long_return - short_weight * short_return)
        for long_return, short_return in returns
    ]
    equal_vol = _stddev(equal_returns)
    alternative_vol = _stddev(alternative_returns)
    multiplier = (
        max(ONE, equal_vol / alternative_vol)
        if equal_vol > ZERO and alternative_vol > ZERO
        else ONE
    )
    reduction = (
        max(ZERO, ONE - alternative_vol / equal_vol)
        if equal_vol > ZERO
        else ZERO
    )
    return {
        "long_volatility": long_vol,
        "short_volatility": short_vol,
        "long_weight": long_weight,
        "short_weight": short_weight,
        "equal_exposure_volatility": equal_vol,
        "alternative_base_volatility": alternative_vol,
        "leverage_multiplier": multiplier,
        "estimated_volatility_reduction": reduction,
        "observations": len(returns),
        "status": "RISK_MATCHED_INVERSE_VOLATILITY",
    }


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
    """Return target notionals from NAV × total gross leverage and inverse-vol weights."""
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


def trailing_realized_volatility(
    candles: Iterable[dict[str, Any]],
    *,
    as_of_timestamp_ms: int,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
) -> Decimal:
    """Sample standard deviation of the last N completed daily close returns."""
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
            f"Insufficient completed daily closes: need {lookback_days + 1}, found {len(ordered)}"
        )
    closes = ordered[-(lookback_days + 1):]
    returns = [
        current / previous - ONE
        for previous, current in zip(closes, closes[1:])
    ]
    volatility = _stddev(returns)
    if not volatility.is_finite() or volatility <= ZERO:
        raise ValueError("Realized volatility must be finite and strictly positive")
    return volatility
