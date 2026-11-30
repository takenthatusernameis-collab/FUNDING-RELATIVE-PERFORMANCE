from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from funding_relative_performance.mexc_api import MEXCAPIError, MEXCPublicClient
import scripts.funding_paper_cycle as cycle


def test_fair_price_candles_use_completed_close_timestamp_and_filter_future():
    settlement_ms = 1_700_000_040_000
    settlement_seconds = settlement_ms // 1000
    candle_start = settlement_seconds - 60
    requested = {}

    def transport(path, params):
        requested["path"] = path
        requested["params"] = params
        return 200, {
            "success": True,
            "code": 0,
            "data": {
                "time": [candle_start, settlement_seconds],
                "open": ["99", "100"],
                "high": ["101", "102"],
                "low": ["98", "99"],
                "close": ["100.5", "101.5"],
            },
        }

    client = MEXCPublicClient(
        transport=transport, minimum_interval_seconds=0, retries=0
    )
    candles = client.fair_price_candles(
        "BTC_USDT",
        start_timestamp_ms=settlement_ms - 300_000,
        end_timestamp_ms=settlement_ms,
    )

    assert requested["path"] == "/api/v1/contract/kline/fair_price/BTC_USDT"
    assert requested["params"]["interval"] == "Min1"
    assert len(candles) == 1
    assert candles[0]["timestamp_ms"] == settlement_ms
    assert candles[0]["close"] == "100.5"


def test_fair_price_candles_reject_malformed_arrays():
    def transport(path, params):
        return 200, {
            "success": True,
            "code": 0,
            "data": {
                "time": [1_700_000_000],
                "open": ["1"],
                "high": ["1"],
                "low": [],
                "close": ["1"],
            },
        }

    client = MEXCPublicClient(
        transport=transport, minimum_interval_seconds=0, retries=0
    )
    with pytest.raises(MEXCAPIError, match="arrays have unequal lengths"):
        client.fair_price_candles(
            "BTC_USDT",
            start_timestamp_ms=1_700_000_000_000,
            end_timestamp_ms=1_700_000_300_000,
        )


class HistoricalClient:
    def __init__(self, candles):
        self.candles = candles
        self.calls = 0

    def fair_price_candles(self, symbol, *, start_timestamp_ms, end_timestamp_ms):
        self.calls += 1
        assert symbol == "BTC_USDT"
        assert start_timestamp_ms == end_timestamp_ms - cycle.MAX_MARK_AGE_MS
        return self.candles


def test_find_settlement_mark_recovers_from_historical_fair_price(tmp_path):
    settlement_ms = 1_700_000_040_000
    client = HistoricalClient([{
        "timestamp_ms": settlement_ms,
        "close": "123.45",
    }])

    mark = cycle.find_settlement_mark(
        tmp_path, 7, settlement_ms, client=client, symbol="BTC_USDT"
    )

    assert mark == (
        settlement_ms,
        "123.45",
        "MEXC_HISTORICAL_FAIR_PRICE_MIN1_CLOSE",
    )
    assert client.calls == 1


def test_find_settlement_mark_never_accepts_future_fair_price(tmp_path):
    settlement_ms = 1_700_000_040_000
    client = HistoricalClient([{
        "timestamp_ms": settlement_ms + 1,
        "close": "123.45",
    }])

    mark = cycle.find_settlement_mark(
        tmp_path, 7, settlement_ms, client=client, symbol="BTC_USDT"
    )

    assert mark is None


def test_find_settlement_mark_prefers_valid_stored_snapshot(tmp_path):
    settlement_ms = 1_700_000_040_000
    observed_ms = settlement_ms - 30_000
    path = (
        tmp_path / "data/snapshots"
        / datetime.fromtimestamp(observed_ms / 1000, tz=UTC).strftime("%Y-%m-%d")
        / f"{datetime.fromtimestamp(observed_ms / 1000, tz=UTC):%H}.jsonl"
    )
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "instrument_id": 7,
        "symbol": "BTC_USDT",
        "timestamp_ms": observed_ms,
        "snapshot_timestamp_ms": settlement_ms,
        "mark_price": "120.25",
    }) + "\n", encoding="utf-8")
    client = HistoricalClient([])

    mark = cycle.find_settlement_mark(
        tmp_path, 7, settlement_ms, client=client, symbol="BTC_USDT"
    )

    assert mark == (observed_ms, "120.25", "STORED_TICKER_SNAPSHOT")
    assert client.calls == 0


def test_legacy_universe_timestamp_cannot_make_stale_contract_mark_fresh(tmp_path):
    settlement_ms = 1_700_000_040_000
    observed_ms = settlement_ms - cycle.MAX_MARK_AGE_MS - 1
    path = (
        tmp_path / "data/snapshots"
        / datetime.fromtimestamp(observed_ms / 1000, tz=UTC).strftime("%Y-%m-%d")
        / f"{datetime.fromtimestamp(observed_ms / 1000, tz=UTC):%H}.jsonl"
    )
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "instrument_id": 7,
        "symbol": "BTC_USDT",
        "timestamp_ms": observed_ms,
        "snapshot_timestamp_ms": settlement_ms,
        "mark_price": "120.25",
    }) + "\n", encoding="utf-8")
    client = HistoricalClient([])

    mark = cycle.find_settlement_mark(
        tmp_path, 7, settlement_ms, client=client, symbol="BTC_USDT"
    )

    assert mark is None
    assert client.calls == 1


def test_persist_market_snapshot_groups_by_each_contract_timestamp(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "SNAPSHOT_DIR", tmp_path / "data/snapshots")
    first_ms = 1_700_000_040_000
    second_ms = first_ms + 3_600_000

    cycle.persist_market_snapshot([
        {
            "instrument_id": 1, "symbol": "A_USDT",
            "timestamp_ms": first_ms, "mark_price": "10",
        },
        {
            "instrument_id": 2, "symbol": "B_USDT",
            "timestamp_ms": second_ms, "mark_price": "20",
        },
    ], second_ms)

    first_dt = datetime.fromtimestamp(first_ms / 1000, tz=UTC)
    second_dt = datetime.fromtimestamp(second_ms / 1000, tz=UTC)
    first_path = (
        tmp_path / "data/snapshots" / first_dt.strftime("%Y-%m-%d")
        / f"{first_dt:%H}.jsonl"
    )
    second_path = (
        tmp_path / "data/snapshots" / second_dt.strftime("%Y-%m-%d")
        / f"{second_dt:%H}.jsonl"
    )
    assert first_path.exists()
    assert second_path.exists()
    first_row = json.loads(first_path.read_text(encoding="utf-8").splitlines()[0])
    second_row = json.loads(second_path.read_text(encoding="utf-8").splitlines()[0])
    assert first_row["snapshot_timestamp_ms"] == first_ms
    assert second_row["snapshot_timestamp_ms"] == second_ms
