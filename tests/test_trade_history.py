from __future__ import annotations

from decimal import Decimal

from funding_relative_performance.trade_history import (
    build_trade_history,
    render_trade_history,
)


def test_reconstructs_trade_funding_and_reconciles_account_state():
    report_open = {
        "timestamp_ms": 1_700_000_000_000,
        "run_id": "open-1",
        "entry_events": [{
            "account": "direct", "event": "OPEN", "symbol": "BTC_USDT",
            "side": "long", "fill_price": "100", "fee": "0.1", "quantity": "2",
        }],
        "settlement_events": [],
        "accounts": {"direct": {"positions": [{
            "instrument_id": 7, "symbol": "BTC_USDT", "side": "long",
            "quantity": "2", "entry_price": "100",
            "entry_timestamp_ms": 1_700_000_000_000, "entry_fee": "0.1",
            "leverage": "2", "last_mark_price": "100", "stop_price": "70",
        }]}},
    }
    report_close = {
        "timestamp_ms": 1_700_000_100_000,
        "run_id": "close-1",
        "settlement_events": [{
            "account": "direct", "instrument_id": 7,
            "funding_timestamp_ms": 1_700_000_050_000,
            "funding_rate": "0.001", "settlement_mark_price": "101",
            "settlement_mark_timestamp_ms": 1_700_000_050_000,
            "settlement_mark_source": "STORED_TICKER_SNAPSHOT",
            "cashflow_usdt": "-0.202",
        }],
        "entry_events": [{
            "account": "direct", "instrument_id": 7,
            "symbol": "BTC_USDT", "side": "long",
            "entry_price": "100", "exit_price": "110", "quantity": "2",
            "entry_fee": "0.1", "exit_fee": "0.1",
            "realized_gross_pnl": "20", "net_trade_pnl": "19.8",
            "exit_timestamp_ms": 1_700_000_100_000,
        }],
        "accounts": {"direct": {"positions": []}},
    }
    state = {"accounts": {"direct": {
        "account_id": "acct-direct", "strategy_id": "strategy-direct",
        "positions": [], "closed_trade_net_pnls": ["19.8"],
        "confirmed_funding": "-0.202",
    }}}

    history = build_trade_history([report_close, report_open, report_open], state)

    assert history["source_report_count"] == 2
    assert history["trade_count"] == 1
    trade = history["trades"][0]
    assert trade["status"] == "CLOSED"
    assert trade["entry_timestamp_ms"] == 1_700_000_000_000
    assert trade["exit_price"] == "110"
    assert trade["net_trade_pnl_usdt"] == "19.8"
    assert trade["funding_pnl_usdt"] == "-0.202"
    assert trade["total_realized_pnl_including_funding_usdt"] == "19.598"
    assert history["funding_event_count"] == 1
    assert history["reconciliation"]["direct"]["closed_trade_reconciled"] is True
    assert history["reconciliation"]["direct"]["funding_reconciled"] is True
    assert history["unmatched_events"] == []
    assert "BTC_USDT" in render_trade_history(history)


def test_does_not_invent_close_for_missing_exit_event():
    report = {
        "timestamp_ms": 1_700_000_000_000,
        "run_id": "open-1",
        "entry_events": [],
        "settlement_events": [],
        "accounts": {"direct": {"positions": [{
            "instrument_id": 7, "symbol": "BTC_USDT", "side": "long",
            "quantity": "2", "entry_price": "100",
            "entry_timestamp_ms": 1_700_000_000_000, "entry_fee": "0.1",
            "leverage": "2", "last_mark_price": "105", "stop_price": "70",
        }]}},
    }
    state = {"accounts": {"direct": {
        "account_id": "acct-direct", "strategy_id": "strategy-direct",
        "positions": [{"instrument_id": 7, "symbol": "BTC_USDT", "side": "long",
                       "quantity": "2", "entry_price": "100",
                       "entry_timestamp_ms": 1_700_000_000_000,
                       "entry_fee": "0.1", "leverage": "2",
                       "last_mark_price": "105", "stop_price": "70"}],
        "closed_trade_net_pnls": [], "confirmed_funding": "0",
    }}}

    history = build_trade_history([report], state)
    trade = history["trades"][0]
    assert trade["status"] == "OPEN"
    assert trade["unrealized_gross_pnl_usdt"] == "10"
    assert trade["mark_to_market_after_entry_fee_and_funding_usdt"] == "9.9"
    assert not trade.get("exit_price")


def test_legacy_close_event_inside_settlement_events_is_not_treated_as_funding():
    opened_at = 1_700_000_000_000
    closed_at = 1_700_000_060_000
    report_open = {
        "timestamp_ms": opened_at,
        "run_id": "legacy-open",
        "entry_events": [{
            "account": "direct", "event": "OPEN", "instrument_id": 7,
            "symbol": "BTC_USDT", "side": "long", "fill_price": "100",
            "fee": "0.1", "quantity": "2",
        }],
        "settlement_events": [],
        "accounts": {"direct": {"positions": [{
            "instrument_id": 7, "symbol": "BTC_USDT", "side": "long",
            "quantity": "2", "entry_price": "100",
            "entry_timestamp_ms": opened_at, "entry_fee": "0.1",
            "leverage": "2", "last_mark_price": "100", "stop_price": "70",
        }]}},
    }
    # Legacy cycle schema placed close records in settlement_events.
    report_legacy_close = {
        "timestamp_ms": closed_at,
        "run_id": "legacy-close",
        "entry_events": [],
        "settlement_events": [
            {
                "account": "direct", "event": "CLOSE",
                "symbol": "BTC_USDT", "side": "long",
                "entry_price": "100", "exit_price": "110", "quantity": "2",
                "entry_fee": "0.1", "exit_fee": "0.1",
                "realized_gross_pnl": "20", "net_trade_pnl": "19.8",
                "exit_timestamp_ms": closed_at,
            },
            {
                "account": "direct", "instrument_id": 7,
                "funding_timestamp_ms": opened_at + 30_000,
                "funding_rate": "0.001", "settlement_mark_price": "101",
                "settlement_mark_timestamp_ms": opened_at + 30_000,
                "settlement_mark_source": "HISTORICAL_FAIR_PRICE_CANDLE",
                "cashflow_usdt": "-0.202",
            },
        ],
        "accounts": {"direct": {"positions": []}},
    }
    state = {"accounts": {"direct": {
        "account_id": "acct-direct", "strategy_id": "strategy-direct",
        "positions": [], "closed_trade_net_pnls": ["19.8"],
        "confirmed_funding": "-0.202",
    }}}

    history = build_trade_history([report_open, report_legacy_close], state)

    assert history["trade_count"] == 1
    assert history["closed_trade_count"] == 1
    trade = history["trades"][0]
    assert trade["status"] == "CLOSED"
    assert trade["exit_timestamp_ms"] == closed_at
    assert trade["exit_price"] == "110"
    assert trade["net_trade_pnl_usdt"] == "19.8"
    assert history["funding_event_count"] == 1
    assert trade["funding_pnl_usdt"] == "-0.202"
    assert history["reconciliation"]["direct"]["closed_trade_reconciled"] is True
    assert history["reconciliation"]["direct"]["funding_reconciled"] is True
    assert history["unmatched_events"] == []
