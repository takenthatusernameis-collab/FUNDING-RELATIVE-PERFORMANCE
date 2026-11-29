from decimal import Decimal as D

import pytest

from funding_relative_performance.volatility import (
    inverse_volatility_targets,
    inverse_volatility_weights,
    paired_daily_returns,
    paired_inverse_volatility_profile,
    trailing_realized_volatility,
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
    candles.append(candle(AS_OF // DAY, "1000000"))
    volatility = trailing_realized_volatility(
        candles, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    expected_rows = [candle(i, str(100 + i)) for i in range(1, 32)]
    assert volatility == trailing_realized_volatility(
        expected_rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    assert volatility > 0


def test_paired_returns_use_common_completed_daily_closes():
    long_rows = [candle(i, str(100 + i)) for i in range(1, 33)]
    short_rows = [candle(i, str(200 + i * 2)) for i in range(1, 33)]
    long_rows.append(candle(AS_OF // DAY, "999999"))
    short_rows.append(candle(AS_OF // DAY, "1"))
    result = paired_daily_returns(
        long_rows, short_rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    assert len(result) == 30
    assert result == paired_daily_returns(
        long_rows[:-1], short_rows[:-1],
        as_of_timestamp_ms=AS_OF, lookback_days=30
    )


def test_trend_quality_formula_matches_inverse_volatility_and_risk_overlay():
    long_rows = [candle(i, str(100 * (1.01 ** i))) for i in range(1, 40)]
    short_rows = [
        candle(i, str(100 * (1.0 + (0.03 if i % 2 else -0.02))))
        for i in range(1, 40)
    ]
    profile = paired_inverse_volatility_profile(
        long_rows, short_rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    assert profile["observations"] == 30
    assert profile["status"] == "RISK_MATCHED_INVERSE_VOLATILITY"
    expected_long_weight = profile["short_volatility"] / (
        profile["long_volatility"] + profile["short_volatility"]
    )
    assert abs(profile["long_weight"] - expected_long_weight) < D("1e-24")
    assert abs(profile["short_weight"] - (D("1") - profile["long_weight"])) < D("1e-24")
    assert profile["leverage_multiplier"] >= D("1")
    if profile["alternative_base_volatility"] > 0:
        expected = max(
            D("1"),
            profile["equal_exposure_volatility"] / profile["alternative_base_volatility"],
        )
        assert profile["leverage_multiplier"] == expected


def test_pair_orientation_swap_preserves_volatility_multiplier():
    first = [candle(i, str(100 * (1.01 ** i))) for i in range(1, 40)]
    second = [
        candle(i, str(100 * (1.0 + (0.03 if i % 2 else -0.02))))
        for i in range(1, 40)
    ]
    direct = paired_inverse_volatility_profile(
        first, second, as_of_timestamp_ms=AS_OF
    )
    inverse = paired_inverse_volatility_profile(
        second, first, as_of_timestamp_ms=AS_OF
    )
    multiplier_scale = max(D("1"), direct["leverage_multiplier"], inverse["leverage_multiplier"])
    assert abs(direct["leverage_multiplier"] - inverse["leverage_multiplier"]) / multiplier_scale < D("1e-12")
    assert abs(direct["long_weight"] - inverse["short_weight"]) < D("1e-24")


def test_insufficient_pair_history_falls_back_to_equal_weights_and_no_overlay():
    rows = [candle(i, str(100 + i)) for i in range(1, 20)]
    profile = paired_inverse_volatility_profile(
        rows, rows, as_of_timestamp_ms=AS_OF, lookback_days=30
    )
    assert profile["status"] == "INSUFFICIENT_30_DAY_HISTORY_EQUAL_WEIGHTS_FALLBACK"
    assert profile["long_weight"] == D("0.5")
    assert profile["short_weight"] == D("0.5")
    assert profile["leverage_multiplier"] == D("1")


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
    old["accounts"] = {key: old["accounts"][key] for key in ("direct", "inverse")}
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
