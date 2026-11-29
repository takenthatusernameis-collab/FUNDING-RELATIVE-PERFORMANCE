from decimal import Decimal as D

import pytest

from funding_relative_performance.volatility import (
    inverse_volatility_targets,
    inverse_volatility_weights,
    trailing_realized_volatility,
    matched_portfolio_volatility,
    risk_matched_gross_leverage,
)

DAY = 86_400_000
AS_OF = 200 * DAY + 12 * 60 * 60 * 1000


def candle(day: int, close: str) -> dict:
    return {"timestamp_ms": day * DAY, "close": close}


def test_lower_volatility_asset_receives_larger_weight():
    long_weight, short_weight = inverse_volatility_weights(D("0.01"), D("0.03"))
    assert float(long_weight) == pytest.approx(0.75, abs=1e-12)
    assert float(short_weight) == pytest.approx(0.25, abs=1e-12)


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


def test_new_paper_state_contains_two_independent_shadow_accounts():
    from scripts.funding_paper_cycle import initial_state

    state = initial_state()
    assert set(state["accounts"]) == {
        "direct", "inverse",
        "direct_inverse_volatility", "inverse_inverse_volatility",
    }
    assert state["accounts"]["direct"]["initial_capital"] == "100"
    assert state["accounts"]["direct_inverse_volatility"]["initial_capital"] == "100"
    assert state["accounts"]["direct"]["account_id"] != (
        state["accounts"]["direct_inverse_volatility"]["account_id"]
    )


def test_existing_v1_state_migrates_without_replacing_primary_accounts(tmp_path, monkeypatch):
    import json
    from scripts import funding_paper_cycle as cycle

    old = cycle.initial_state()
    old["schema_version"] = 1
    old["accounts"] = {
        key: old["accounts"][key] for key in ("direct", "inverse")
    }
    old["last_processed_settlements"] = {
        key: old["last_processed_settlements"][key] for key in ("direct", "inverse")
    }
    old["funding_ledger"] = {
        key: old["funding_ledger"][key] for key in ("direct", "inverse")
    }
    old["halted"] = {key: old["halted"][key] for key in ("direct", "inverse")}
    old["accounts"]["direct"]["cash"] = "94.125"
    state_path = tmp_path / "funding_accounts.json"
    state_path.write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.setattr(cycle, "STATE_FILE", state_path)

    migrated = cycle.load_state()
    assert migrated["schema_version"] == 2
    assert migrated["accounts"]["direct"]["cash"] == "94.125"
    assert set(migrated["accounts"]) == {
        "direct", "inverse",
        "direct_inverse_volatility", "inverse_inverse_volatility",
    }
    assert migrated["accounts"]["direct_inverse_volatility"]["cash"] == "100"


def test_risk_matched_leverage_scales_only_when_shadow_risk_is_lower():
    leverage, requested = risk_matched_gross_leverage(D("0.04"), D("0.02"))
    assert leverage == D("4")
    assert requested == D("4")
    assert risk_matched_gross_leverage(D("0.02"), D("0.04"))[0] == D("1")


def test_risk_matched_leverage_is_capped():
    leverage, requested = risk_matched_gross_leverage(D("0.10"), D("0.01"))
    assert requested == D("20")
    assert leverage == D("5")


def test_matched_portfolio_volatility_uses_completed_common_days_only():
    baseline = []
    shadow = []
    for day in range(1, 34):
        baseline.append({"timestamp_ms": day * DAY + 1000, "nav": str(100 + day * (1 if day % 2 else -1))})
        shadow.append({"timestamp_ms": day * DAY + 2000, "nav": str(100 + day * (0.5 if day % 2 else -0.5))})
    # Current UTC day is excluded even if an extreme point is present.
    baseline.append({"timestamp_ms": AS_OF, "nav": "1"})
    shadow.append({"timestamp_ms": AS_OF, "nav": "100000"})
    base_vol, shadow_vol, count = matched_portfolio_volatility(
        baseline, shadow, as_of_timestamp_ms=AS_OF, lookback_returns=20
    )
    assert count == 20
    assert base_vol > 0 and shadow_vol > 0


def test_matched_portfolio_volatility_fails_closed_on_short_history():
    points = [{"timestamp_ms": day * DAY, "nav": str(100 + day)} for day in range(1, 8)]
    with pytest.raises(ValueError, match="Insufficient matched"):
        matched_portfolio_volatility(
            points, points, as_of_timestamp_ms=AS_OF, lookback_returns=20
        )


def test_risk_matched_leverage_has_a_lower_safety_floor():
    leverage, requested = risk_matched_gross_leverage(D("0.01"), D("0.10"))
    assert requested == D("0.2")
    assert leverage == D("0.5")


def test_matched_portfolio_volatility_rejects_missing_utc_days():
    days = [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22]
    points = [{"timestamp_ms": day * DAY, "nav": str(100 + day * (1 if day % 2 else -1))} for day in days]
    with pytest.raises(ValueError, match="missing UTC days"):
        matched_portfolio_volatility(
            points, points, as_of_timestamp_ms=AS_OF, lookback_returns=20
        )
