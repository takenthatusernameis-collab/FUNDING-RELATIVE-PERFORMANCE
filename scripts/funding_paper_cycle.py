from __future__ import annotations

import json
import os
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from typing import Any

from funding_relative_performance.mexc_api import MEXCPublicClient
from funding_relative_performance.execution import BookLevel, simulate_orderbook_fill
from funding_relative_performance.mexc_portfolio import (
    initial_portfolio_state, portfolio_nav, open_paper_position,
    close_paper_position, apply_confirmed_funding, append_equity_snapshot,
    stop_is_triggered,
)
from funding_relative_performance.mexc_paper import (
    base_quantity_rules, simulate_mexc_fill,
)
from funding_relative_performance.volatility import (
    DAY_MS, DEFAULT_LOOKBACK_DAYS, inverse_volatility_targets,
    paired_inverse_volatility_profile,
)

D = Decimal
ZERO = D("0")
INITIAL_CAPITAL = D("100")
LEVERAGE = D("2")
DRAWDOWN_LIMIT = D("0.25")
MIN_GROSS_LEVERAGE = D("0.5")
MAX_GROSS_LEVERAGE = D("5")
MAX_MARK_AGE_MS = 300_000
ROOT = Path(os.environ.get("PAPER_STATE_DIR", "state"))
DATA = Path(os.environ.get("MARKET_DATA_DIR", "market-data"))
STATE_FILE = ROOT / "funding_accounts.json"
REPORT_FILE = DATA / "data/reports/latest_cycle.json"
SNAPSHOT_DIR = DATA / "data/snapshots"
ACCOUNTS = {
    "direct": {
        "account_id": "mexc-funding-direct-100usdt-v1",
        "strategy_id": "long-max-positive-short-max-negative-v1",
        "long": "highest_positive",
        "short": "most_negative",
    },
    "inverse": {
        "account_id": "mexc-funding-inverse-100usdt-v1",
        "strategy_id": "long-most-negative-short-highest-positive-v1",
        "long": "most_negative",
        "short": "highest_positive",
    },
}
SHADOW_ACCOUNTS = {
    "direct_inverse_volatility": {
        "account_id": "mexc-funding-direct-inverse-vol-100usdt-v1",
        "strategy_id": "direct-funding-extremes-inverse-volatility-sizing-v1",
        "long": "highest_positive",
        "short": "most_negative",
        "baseline": "direct",
    },
    "inverse_inverse_volatility": {
        "account_id": "mexc-funding-inverse-inverse-vol-100usdt-v1",
        "strategy_id": "inverse-funding-extremes-inverse-volatility-sizing-v1",
        "long": "most_negative",
        "short": "highest_positive",
        "baseline": "inverse",
    },
}
ALL_ACCOUNT_CONFIGS = {**ACCOUNTS, **SHADOW_ACCOUNTS}


def decimal(value: object, field: str) -> Decimal:
    try:
        result = D(str(value))
    except Exception as exc:
        raise ValueError(f"Invalid {field}") from exc
    if not result.is_finite():
        raise ValueError(f"Non-finite {field}")
    return result


def initial_state() -> dict[str, Any]:
    keys = set(ALL_ACCOUNT_CONFIGS)
    return {
        "schema_version": 2,
        "accounts": {
            key: initial_portfolio_state(
                INITIAL_CAPITAL,
                account_id=cfg["account_id"],
                strategy_id=cfg["strategy_id"],
            )
            for key, cfg in ALL_ACCOUNT_CONFIGS.items()
        },
        "last_decision_date": None,
        "last_processed_settlements": {key: {} for key in keys},
        "funding_ledger": {key: [] for key in keys},
        "selection_history": [],
        "cycle_history": [],
        "halted": {key: False for key in keys},
        "inverse_volatility_status": {
            key: {"status": "NOT_INITIALIZED"} for key in SHADOW_ACCOUNTS
        },
    }


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return initial_state()
    value = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    expected_primary = set(ACCOUNTS)
    expected_all = set(ALL_ACCOUNT_CONFIGS)
    if value.get("schema_version") not in {1, 2}:
        raise RuntimeError("Unsupported paper state schema; refusing reset")
    existing = frozenset(value.get("accounts", {}))
    if existing not in {frozenset(expected_primary), frozenset(expected_all)}:
        raise RuntimeError("State account identity mismatch; refusing reset")
    # Non-destructive v1 -> v2 migration. Existing primary positions, cash,
    # funding ledgers and equity points are retained byte-for-byte in meaning.
    value.setdefault("last_processed_settlements", {})
    value.setdefault("funding_ledger", {})
    value.setdefault("halted", {})
    for key, cfg in SHADOW_ACCOUNTS.items():
        value["accounts"].setdefault(
            key,
            initial_portfolio_state(
                INITIAL_CAPITAL,
                account_id=cfg["account_id"],
                strategy_id=cfg["strategy_id"],
            ),
        )
    for key in expected_all:
        value["last_processed_settlements"].setdefault(key, {})
        value["funding_ledger"].setdefault(key, [])
        value["halted"].setdefault(key, False)
    value.setdefault("inverse_volatility_status", {
        key: {"status": "NOT_INITIALIZED"} for key in SHADOW_ACCOUNTS
    })
    for key in SHADOW_ACCOUNTS:
        value["inverse_volatility_status"].setdefault(
            key, {"status": "NOT_INITIALIZED"}
        )
    value.setdefault("selection_history", [])
    value.setdefault("cycle_history", [])
    value["schema_version"] = 2
    return value


def save_state(state: dict[str, Any]) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, STATE_FILE)


def select_extremes(instruments: list[dict[str, Any]], tickers: list[dict[str, Any]]) -> dict[str, Any]:
    by_symbol = {str(row["symbol"]): row for row in tickers}
    candidates = []
    excluded = []
    for instrument in instruments:
        if not instrument.get("usdt_account_eligible"):
            continue
        ticker = by_symbol.get(str(instrument["symbol"]))
        if ticker is None:
            excluded.append(f'{instrument["symbol"]}:MISSING_TICKER')
            continue
        try:
            rate = decimal(ticker["funding_rate"], "funding rate")
            mark = decimal(ticker["mark_price"], "mark price")
            stamp = int(ticker["timestamp_ms"])
            # The ticker stream may omit nextSettleTime. Settlement timing is
            # confirmed from the exchange funding-history endpoint, not inferred.
            if mark <= 0 or stamp <= 0:
                raise ValueError("invalid mark or ticker timestamp")
            if abs(int(time.time() * 1000) - stamp) > MAX_MARK_AGE_MS:
                raise ValueError("stale ticker")
            candidates.append({
                "instrument": instrument, "ticker": ticker, "rate": rate,
                "mark": mark, "timestamp_ms": stamp,
            })
        except Exception as exc:
            excluded.append(f'{instrument["symbol"]}:INVALID_TICKER:{type(exc).__name__}')
    positive = sorted((x for x in candidates if x["rate"] > 0),
                      key=lambda x: (-x["rate"], x["instrument"]["symbol"]))
    negative = sorted((x for x in candidates if x["rate"] < 0),
                      key=lambda x: (x["rate"], x["instrument"]["symbol"]))
    if not positive or not negative:
        raise RuntimeError(
            f"Both positive and negative funding observations are required "
            f"(positive={len(positive)}, negative={len(negative)}, "
            f"eligible={len(candidates)}, excluded={len(excluded)}, "
            f"excluded_sample={excluded[:12]})"
        )
    high, low = positive[0], negative[0]
    if high["instrument"]["instrument_id"] == low["instrument"]["instrument_id"]:
        raise RuntimeError("Funding extremes resolved to the same instrument")
    return {
        "highest_positive": high, "most_negative": low,
        "eligible_count": len(candidates), "excluded_count": len(excluded),
        "excluded_sample": excluded[:100],
        "universe_symbols": sorted(x["instrument"]["symbol"] for x in candidates),
    }


def size_leg(instrument: dict[str, Any], nav: Decimal, mark: Decimal) -> Decimal:
    return size_leg_notional(instrument, nav, mark)


def size_leg_notional(
    instrument: dict[str, Any], target_notional: Decimal, mark: Decimal
) -> Decimal:
    step, minimum, maximum, _ = base_quantity_rules(instrument, mark)
    if target_notional <= ZERO or mark <= ZERO:
        raise ValueError("Target notional and mark must be positive")
    raw = target_notional / mark
    quantity = (raw / step).to_integral_value(rounding=ROUND_DOWN) * step
    if quantity < minimum or quantity > maximum:
        raise ValueError(
            f"Venue lot bounds reject {instrument['symbol']} "
            f"for target notional {target_notional}"
        )
    return quantity


def get_fill(client: MEXCPublicClient, instrument: dict[str, Any], side: str,
             quantity: Decimal, server_ms: int):
    book = client.orderbook(str(instrument["symbol"]), depth=50)
    reference = client.server_time_ms()
    return simulate_mexc_fill(book, instrument, side, quantity, reference)


def close_account(client: MEXCPublicClient, account: dict[str, Any], timestamp_ms: int) -> list[dict[str, Any]]:
    events = []
    for position in list(account.get("positions", [])):
        instrument = position.get("instrument")
        if not isinstance(instrument, dict):
            raise RuntimeError("Open position missing frozen instrument metadata")
        side = "sell" if position["side"] == "long" else "buy"
        fill = get_fill(client, instrument, side, decimal(position["quantity"], "quantity"),
                        client.server_time_ms())
        events.append(close_paper_position(account, position, fill, timestamp_ms))
    return events


def open_pair(client: MEXCPublicClient, account: dict[str, Any],
              long_row: dict[str, Any], short_row: dict[str, Any],
              timestamp_ms: int) -> list[dict[str, Any]]:
    nav = portfolio_nav(account, {})
    proposals = []
    for row, side in ((long_row, "long"), (short_row, "short")):
        instrument, ticker = row["instrument"], row["ticker"]
        mark = row["mark"]
        quantity = size_leg(instrument, nav, mark)
        fill = get_fill(client, instrument, "buy" if side == "long" else "sell",
                        quantity, timestamp_ms)
        proposals.append((instrument, ticker, side, fill))
    # Do not mutate account until both independent fills have passed all checks.
    events = []
    for instrument, ticker, side, fill in proposals:
        position = open_paper_position(
            account, instrument, ticker, side, fill.average_price / D("10"), fill, timestamp_ms,
            leverage=LEVERAGE,
        )
        position["instrument"] = instrument
        events.append({
            "event": "OPEN", "symbol": instrument["symbol"], "side": side,
            "quantity": str(fill.filled_quantity), "fill_price": str(fill.average_price),
            "fee": str(fill.fee), "funding_rate_at_selection": str(
                long_row["rate"] if side == "long" and instrument["instrument_id"] == long_row["instrument"]["instrument_id"]
                else short_row["rate"] if side == "short" else
                (long_row["rate"] if instrument["instrument_id"] == long_row["instrument"]["instrument_id"] else short_row["rate"])
            ),
        })
    return events


def estimate_pair_risk_profiles(
    client: MEXCPublicClient,
    first_row: dict[str, Any],
    second_row: dict[str, Any],
    *,
    as_of_timestamp_ms: int,
) -> dict[str, dict[str, Decimal | int | str]]:
    """Build both strategy orientations from the same synchronized daily candles."""
    boundary = (as_of_timestamp_ms // DAY_MS) * DAY_MS
    start_ms = boundary - (DEFAULT_LOOKBACK_DAYS + 10) * DAY_MS
    candles_by_id: dict[int, list[dict[str, Any]]] = {}
    for row in (first_row, second_row):
        instrument = row["instrument"]
        instrument_id = int(instrument["instrument_id"])
        if instrument_id not in candles_by_id:
            candles_by_id[instrument_id] = client.candles(
                str(instrument["symbol"]),
                start_timestamp_ms=start_ms,
                end_timestamp_ms=boundary,
                interval="Day1",
            )
    first_id = int(first_row["instrument"]["instrument_id"])
    second_id = int(second_row["instrument"]["instrument_id"])
    return {
        "direct": paired_inverse_volatility_profile(
            candles_by_id[first_id], candles_by_id[second_id],
            as_of_timestamp_ms=as_of_timestamp_ms,
            lookback_days=DEFAULT_LOOKBACK_DAYS,
        ),
        "inverse": paired_inverse_volatility_profile(
            candles_by_id[second_id], candles_by_id[first_id],
            as_of_timestamp_ms=as_of_timestamp_ms,
            lookback_days=DEFAULT_LOOKBACK_DAYS,
        ),
    }


def append_current_snapshot(
    account: dict[str, Any],
    tickers: list[dict[str, Any]],
    timestamp_ms: int,
) -> Decimal:
    ticker_by_symbol = {str(row["symbol"]): row for row in tickers}
    marks = {
        int(position["instrument_id"]): ticker_by_symbol[position["symbol"]]
        for position in account.get("positions", [])
    }
    nav = portfolio_nav(account, marks)
    long_notional = sum(
        (
            decimal(position["quantity"], "quantity")
            * decimal(marks[int(position["instrument_id"])]["mark_price"], "mark")
            for position in account.get("positions", [])
            if position["side"] == "long"
        ),
        ZERO,
    )
    short_notional = sum(
        (
            decimal(position["quantity"], "quantity")
            * decimal(marks[int(position["instrument_id"])]["mark_price"], "mark")
            for position in account.get("positions", [])
            if position["side"] == "short"
        ),
        ZERO,
    )
    append_equity_snapshot(
        account, timestamp_ms, nav, long_notional, short_notional
    )
    return nav


def open_pair_inverse_volatility(
    client: MEXCPublicClient,
    account: dict[str, Any],
    long_row: dict[str, Any],
    short_row: dict[str, Any],
    long_volatility: Decimal,
    short_volatility: Decimal,
    timestamp_ms: int,
    *,
    gross_leverage: Decimal,
) -> list[dict[str, Any]]:
    """Open an inverse-vol pair at the risk-matched gross leverage."""
    nav = portfolio_nav(account, {})
    long_notional, short_notional, long_weight, short_weight = (
        inverse_volatility_targets(
            nav, long_volatility, short_volatility,
            gross_leverage=gross_leverage,
        )
    )
    instrument_leverage = min(
        decimal(long_row["instrument"].get("max_leverage", gross_leverage), "long max leverage"),
        decimal(short_row["instrument"].get("max_leverage", gross_leverage), "short max leverage"),
        gross_leverage,
    )
    if instrument_leverage < MIN_GROSS_LEVERAGE:
        raise ValueError("Selected contract leverage cap is below the minimum shadow leverage")
    proposals = []
    for row, side, target, vol, weight in (
        (long_row, "long", long_notional, long_volatility, long_weight),
        (short_row, "short", short_notional, short_volatility, short_weight),
    ):
        instrument, ticker = row["instrument"], row["ticker"]
        mark = row["mark"]
        quantity = size_leg_notional(instrument, target, mark)
        fill = get_fill(
            client, instrument,
            "buy" if side == "long" else "sell",
            quantity, timestamp_ms,
        )
        proposals.append((instrument, ticker, side, fill, target, vol, weight))

    # Do not mutate the shadow account until both fills pass depth and impact gates.
    events = []
    for instrument, ticker, side, fill, target, vol, weight in proposals:
        position = open_paper_position(
            account, instrument, ticker, side,
            fill.average_price / D("10"), fill, timestamp_ms,
            leverage=instrument_leverage,
        )
        position["instrument"] = instrument
        position["sizing_method"] = "INVERSE_30D_REALIZED_VOLATILITY_RISK_MATCHED_LEVERAGE"
        position["gross_leverage_target"] = str(gross_leverage)
        position["position_leverage"] = str(instrument_leverage)
        position["realized_volatility_30d"] = str(vol)
        position["inverse_volatility_weight"] = str(weight)
        position["target_notional_usdt"] = str(target)
        events.append({
            "event": "OPEN_INVERSE_VOLATILITY",
            "symbol": instrument["symbol"],
            "side": side,
            "quantity": str(fill.filled_quantity),
            "fill_price": str(fill.average_price),
            "fee": str(fill.fee),
            "target_notional_usdt": str(target),
            "realized_volatility_30d": str(vol),
            "inverse_volatility_weight": str(weight),
            "gross_leverage_target": str(gross_leverage),
            "position_leverage": str(instrument_leverage),
        })
    return events


def persist_market_snapshot(tickers: list[dict[str, Any]], snapshot_ms: int) -> None:
    """Persist each fair-price observation under its own exchange timestamp/hour.

    The all-market ticker response contains per-contract timestamps. Using the
    newest timestamp across the whole universe for every contract can falsely
    make a stale/old mark look fresh and can place it in the wrong hourly file.
    """
    rows_by_path: dict[Path, list[dict[str, Any]]] = {}
    for ticker in tickers:
        try:
            observation_ms = int(ticker["timestamp_ms"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"Ticker {ticker.get('symbol', '<unknown>')} has no valid observation timestamp"
            ) from exc
        if observation_ms <= 0:
            raise RuntimeError(
                f"Ticker {ticker.get('symbol', '<unknown>')} has a non-positive observation timestamp"
            )
        stamp = datetime.fromtimestamp(observation_ms / 1000, tz=UTC)
        path = SNAPSHOT_DIR / stamp.strftime("%Y-%m-%d") / f"{stamp:%H}.jsonl"
        rows_by_path.setdefault(path, []).append({
            "snapshot_timestamp_ms": observation_ms,
            **ticker,
        })

    for path, rows in rows_by_path.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(
                    row, sort_keys=True, separators=(",", ":")
                ) + "\n")


def mark_and_settle(client: MEXCPublicClient, state: dict[str, Any],
                    tickers: list[dict[str, Any]], server_ms: int) -> list[dict[str, Any]]:
    ticker_by_symbol = {str(x["symbol"]): x for x in tickers}
    events = []
    settlement_mark_cache: dict[tuple[int, int], tuple[int, str, str] | None] = {}
    for account_key, account in state["accounts"].items():
        marks = {}
        for position in account.get("positions", []):
            ticker = ticker_by_symbol.get(position["symbol"])
            if ticker is None or int(time.time() * 1000) - int(ticker["timestamp_ms"]) > MAX_MARK_AGE_MS:
                raise RuntimeError(f"Missing/stale mark for open position {position['symbol']}")
            marks[int(position["instrument_id"])] = ticker
        nav = portfolio_nav(account, marks)
        long_notional = sum((decimal(p["quantity"], "qty") * decimal(marks[int(p["instrument_id"])]["mark_price"], "mark")
                             for p in account.get("positions", []) if p["side"] == "long"), ZERO)
        short_notional = sum((decimal(p["quantity"], "qty") * decimal(marks[int(p["instrument_id"])]["mark_price"], "mark")
                              for p in account.get("positions", []) if p["side"] == "short"), ZERO)
        if account.get("positions"):
            for position in account["positions"]:
                start = int(position.get("last_funding_timestamp_ms", position["entry_timestamp_ms"])) + 1
                observations = client.funding_history(
                    position["symbol"], start_timestamp_ms=start,
                    end_timestamp_ms=server_ms + 1, page_size=1000,
                )
                for item in observations:
                    ts = int(item["timestamp_ms"])
                    key = f'{position["instrument_id"]}:{ts}'
                    if key in state["last_processed_settlements"][account_key]:
                        continue
                    mark_key = (int(position["instrument_id"]), ts)
                    if mark_key not in settlement_mark_cache:
                        settlement_mark_cache[mark_key] = find_settlement_mark(
                            DATA,
                            mark_key[0],
                            ts,
                            client=client,
                            symbol=str(position["symbol"]),
                        )
                    mark = settlement_mark_cache[mark_key]
                    if mark is None:
                        raise RuntimeError(
                            f"Unresolved settlement mark: {position['symbol']} "
                            f"(instrument_id={position['instrument_id']}) at {ts}; "
                            f"no stored snapshot or completed historical fair-price "
                            f"candle within {MAX_MARK_AGE_MS}ms before settlement"
                        )
                    event = apply_confirmed_funding(
                        account, position, decimal(item["funding_rate"], "rate"),
                        decimal(mark[1], "settlement mark"), ts,
                    )
                    event["settlement_mark_timestamp_ms"] = mark[0]
                    event["settlement_mark_source"] = mark[2]
                    state["last_processed_settlements"][account_key][key] = True
                    state["funding_ledger"][account_key].append(event)
                    events.append({"account": account_key, "event": "FUNDING", **event})
        # Any leg-level stop closes the paired book; no orphan leg is retained.
        stop_hit = any(
            stop_is_triggered(position, decimal(marks[int(position["instrument_id"])]["mark_price"], "mark"))
            for position in account.get("positions", [])
        )
        # Revalue after confirmed funding cashflows so the same cycle's NAV mark
        # includes every settlement just applied above.
        nav = portfolio_nav(account, marks)
        append_equity_snapshot(account, server_ms, nav, long_notional, short_notional)
        risk = account.get("daily_risk", {})
        if (risk.get("stop_triggered") or stop_hit) and not state["halted"][account_key]:
            # Flatten both legs on the first confirmed risk latch; failures abort
            # the cycle so the account remains halted and the flatten can retry.
            close_events = close_account(client, account, server_ms)
            events.extend({"account": account_key, "event": "RISK_FLATTEN", **x}
                          for x in close_events)
            state["halted"][account_key] = True
    return events


def find_settlement_mark(
    data_root: Path,
    instrument_id: int,
    settlement_ms: int,
    *,
    client: MEXCPublicClient | None = None,
    symbol: str | None = None,
):
    """Return the latest defensible mark at/before settlement.

    Stored ticker snapshots are preferred. If none meets the existing five-minute
    age limit, recover from MEXC historical fair-price Min1 candles. The returned
    tuple is (mark_timestamp_ms, mark_price, source). Future observations,
    trade candles and index-price candles are never accepted.
    """
    from datetime import timedelta

    start_ms = settlement_ms - MAX_MARK_AGE_MS
    current = datetime.fromtimestamp(start_ms / 1000, tz=UTC).replace(
        minute=0, second=0, microsecond=0
    )
    end = datetime.fromtimestamp(settlement_ms / 1000, tz=UTC)
    best = None
    while current <= end:
        path = (
            data_root / "data/snapshots" / current.strftime("%Y-%m-%d")
            / f"{current:%H}.jsonl"
        )
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                # Prefer the original per-contract ticker timestamp. Older
                # snapshots may have a universe-wide timestamp written by a
                # previous collector version; never let that mask stale marks.
                timestamp = int(row.get("timestamp_ms", row.get("snapshot_timestamp_ms", 0)))
                if (
                    int(row.get("instrument_id", -1)) == instrument_id
                    and start_ms <= timestamp <= settlement_ms
                ):
                    mark = row.get("mark_price")
                    if (
                        mark
                        and decimal(mark, "snapshot mark") > ZERO
                        and (best is None or timestamp > best[0])
                    ):
                        best = (timestamp, str(mark), "STORED_TICKER_SNAPSHOT")
        current += timedelta(hours=1)

    if best is not None:
        return best
    if client is None or not symbol:
        return None

    candles = client.fair_price_candles(
        symbol,
        start_timestamp_ms=start_ms,
        end_timestamp_ms=settlement_ms,
    )
    eligible = [
        candle for candle in candles
        if start_ms <= int(candle["timestamp_ms"]) <= settlement_ms
        and decimal(candle["close"], "historical fair mark") > ZERO
    ]
    if not eligible:
        return None
    latest = max(eligible, key=lambda candle: int(candle["timestamp_ms"]))
    return (
        int(latest["timestamp_ms"]),
        str(latest["close"]),
        "MEXC_HISTORICAL_FAIR_PRICE_MIN1_CLOSE",
    )


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    # Migrate and persist v1 state before any exchange call can fail.
    state = load_state()
    save_state(state)
    client = MEXCPublicClient()
    server_ms = client.server_time_ms()
    instruments = client.instruments(usdt_only=True)
    tickers = client.tickers_rest()
    # Full-universe snapshot, with a coverage gate before any ranking decision.
    ticker_ids = {str(row["symbol"]) for row in tickers}
    required_ids = {str(row["symbol"]) for row in instruments}
    coverage = len(required_ids & ticker_ids) / max(1, len(required_ids))
    if coverage < 0.98:
        raise RuntimeError(f"Ticker coverage below 98% ({coverage:.2%}); fail closed")
    snapshot_ms = max(int(x["timestamp_ms"]) for x in tickers)
    persist_market_snapshot(tickers, snapshot_ms)
    settlement_events = mark_and_settle(client, state, tickers, server_ms)
    decision_date = datetime.fromtimestamp(server_ms / 1000, tz=UTC).date().isoformat()
    selection = None
    entry_events = []
    if state["last_decision_date"] != decision_date:
        selection = select_extremes(instruments, tickers)
        selected_rows = {
            "highest_positive": selection["highest_positive"],
            "most_negative": selection["most_negative"],
        }
        pair_profiles = None
        volatility_error = None
        try:
            pair_profiles = estimate_pair_risk_profiles(
                client,
                selected_rows["highest_positive"],
                selected_rows["most_negative"],
                as_of_timestamp_ms=server_ms,
            )
        except Exception as exc:
            volatility_error = f"{type(exc).__name__}: {str(exc)[:240]}"
        for key, cfg in ACCOUNTS.items():
            account = state["accounts"][key]
            if state["halted"][key]:
                continue
            close_events = close_account(client, account, server_ms)
            entry_events.extend({"account": key, **x} for x in close_events)
            long_row = selection[cfg["long"]]
            short_row = selection[cfg["short"]]
            if long_row["instrument"]["instrument_id"] == short_row["instrument"]["instrument_id"]:
                raise RuntimeError(f"{key} pair resolves to one contract")
            opened = open_pair(client, account, long_row, short_row, server_ms)
            entry_events.extend({"account": key, **x} for x in opened)
            # Replace the pre-entry mark at this same timestamp with the actual
            # post-fee, post-fill NAV and exposures for a correct first point.
            append_current_snapshot(account, tickers, server_ms)

        for key, cfg in SHADOW_ACCOUNTS.items():
            account = state["accounts"][key]
            if state["halted"][key]:
                continue
            close_events = close_account(client, account, server_ms)
            entry_events.extend({"account": key, **x} for x in close_events)
            if pair_profiles is None:
                state["inverse_volatility_status"][key] = {
                    "status": "SKIPPED_INVALID_PAIRED_VOLATILITY_HISTORY",
                    "timestamp_ms": server_ms,
                    "reason": volatility_error,
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                }
                append_current_snapshot(account, tickers, server_ms)
                continue
            long_row = selection[cfg["long"]]
            short_row = selection[cfg["short"]]
            try:
                profile = pair_profiles[cfg["baseline"]]
                max_contract_leverage = min(
                    decimal(long_row["instrument"].get("max_leverage", "5"), "long max leverage"),
                    decimal(short_row["instrument"].get("max_leverage", "5"), "short max leverage"),
                )
                requested_gross_leverage = LEVERAGE * decimal(
                    profile["leverage_multiplier"], "volatility-matching multiplier"
                )
                # Match the equal-exposure pair's estimated volatility. The
                # reference implementation only scales upward; venue and
                # configured gross caps still constrain the paper notional.
                gross_leverage = min(
                    requested_gross_leverage,
                    MAX_GROSS_LEVERAGE,
                    max_contract_leverage,
                )
                opened = open_pair_inverse_volatility(
                    client, account, long_row, short_row,
                    decimal(profile["long_volatility"], "long pair volatility"),
                    decimal(profile["short_volatility"], "short pair volatility"),
                    server_ms,
                    gross_leverage=gross_leverage,
                )
                entry_events.extend({"account": key, **x} for x in opened)
                append_current_snapshot(account, tickers, server_ms)
                state["inverse_volatility_status"][key] = {
                    "status": "ACTIVE",
                    "timestamp_ms": server_ms,
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                    "long_volatility": str(profile["long_volatility"]),
                    "short_volatility": str(profile["short_volatility"]),
                    "long_weight": str(profile["long_weight"]),
                    "short_weight": str(profile["short_weight"]),
                    "equal_exposure_pair_volatility": str(profile["equal_exposure_volatility"]),
                    "inverse_volatility_pair_volatility": str(profile["alternative_base_volatility"]),
                    "estimated_volatility_reduction": str(profile["estimated_volatility_reduction"]),
                    "volatility_observations": int(profile["observations"]),
                    "leverage_multiplier": str(profile["leverage_multiplier"]),
                    "leverage_status": str(profile["status"]),
                    "requested_gross_leverage": str(requested_gross_leverage),
                    "gross_leverage": str(gross_leverage),
                }
            except Exception as exc:
                state["inverse_volatility_status"][key] = {
                    "status": "SKIPPED_EXECUTION_FAILURE",
                    "timestamp_ms": server_ms,
                    "reason": f"{type(exc).__name__}: {str(exc)[:240]}",
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                }
                append_current_snapshot(account, tickers, server_ms)

        state["last_decision_date"] = decision_date
        state["selection_history"].append({
            "timestamp_ms": server_ms,
            "highest_positive": {"symbol": selection["highest_positive"]["instrument"]["symbol"],
                                 "rate": str(selection["highest_positive"]["rate"])},
            "most_negative": {"symbol": selection["most_negative"]["instrument"]["symbol"],
                              "rate": str(selection["most_negative"]["rate"])},
            "eligible_count": selection["eligible_count"],
            "inverse_volatility": (
                {
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                    "direct_profile": {
                        name: str(value) for name, value in pair_profiles["direct"].items()
                    },
                    "inverse_profile": {
                        name: str(value) for name, value in pair_profiles["inverse"].items()
                    },
                }
                if pair_profiles is not None else {
                    "status": "UNAVAILABLE",
                    "reason": volatility_error,
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                }
            ),
        })
    else:
        # Bootstrap new shadow accounts once from the already-open baseline pair.
        # This preserves the existing baseline histories; shadow paths start at
        # their own first verified inverse-volatility execution.
        ticker_by_symbol = {str(row["symbol"]): row for row in tickers}
        for key, cfg in SHADOW_ACCOUNTS.items():
            account = state["accounts"][key]
            base_account = state["accounts"][cfg["baseline"]]
            current_shadow_status = state["inverse_volatility_status"].get(key, {}).get("status")
            if (
                state["halted"][key]
                or account.get("positions")
                or not base_account.get("positions")
                or current_shadow_status not in {"NOT_INITIALIZED", "WAITING_FOR_CURRENT_MARKS",
                                                  "WAITING_FOR_VALID_VOLATILITY_OR_EXECUTION"}
            ):
                continue
            base_long = next((p for p in base_account["positions"] if p["side"] == "long"), None)
            base_short = next((p for p in base_account["positions"] if p["side"] == "short"), None)
            if base_long is None or base_short is None:
                continue
            long_ticker = ticker_by_symbol.get(base_long["symbol"])
            short_ticker = ticker_by_symbol.get(base_short["symbol"])
            if long_ticker is None or short_ticker is None:
                state["inverse_volatility_status"][key] = {
                    "status": "WAITING_FOR_CURRENT_MARKS",
                    "timestamp_ms": server_ms,
                }
                continue
            long_row = {
                "instrument": base_long["instrument"], "ticker": long_ticker,
                "mark": decimal(long_ticker["mark_price"], "long mark"), "rate": ZERO,
            }
            short_row = {
                "instrument": base_short["instrument"], "ticker": short_ticker,
                "mark": decimal(short_ticker["mark_price"], "short mark"), "rate": ZERO,
            }
            try:
                profile = paired_inverse_volatility_profile(
                    client.candles(
                        str(long_row["instrument"]["symbol"]),
                        start_timestamp_ms=(server_ms // DAY_MS) * DAY_MS - (DEFAULT_LOOKBACK_DAYS + 10) * DAY_MS,
                        end_timestamp_ms=(server_ms // DAY_MS) * DAY_MS,
                        interval="Day1",
                    ),
                    client.candles(
                        str(short_row["instrument"]["symbol"]),
                        start_timestamp_ms=(server_ms // DAY_MS) * DAY_MS - (DEFAULT_LOOKBACK_DAYS + 10) * DAY_MS,
                        end_timestamp_ms=(server_ms // DAY_MS) * DAY_MS,
                        interval="Day1",
                    ),
                    as_of_timestamp_ms=server_ms,
                    lookback_days=DEFAULT_LOOKBACK_DAYS,
                )
                requested_gross_leverage = LEVERAGE * decimal(
                    profile["leverage_multiplier"], "bootstrap volatility-matching multiplier"
                )
                max_contract_leverage = min(
                    decimal(long_row["instrument"].get("max_leverage", "5"), "long max leverage"),
                    decimal(short_row["instrument"].get("max_leverage", "5"), "short max leverage"),
                )
                gross_leverage = min(requested_gross_leverage, MAX_GROSS_LEVERAGE, max_contract_leverage)
                opened = open_pair_inverse_volatility(
                    client, account, long_row, short_row,
                    decimal(profile["long_volatility"], "long pair volatility"),
                    decimal(profile["short_volatility"], "short pair volatility"),
                    server_ms,
                    gross_leverage=gross_leverage,
                )
                entry_events.extend({"account": key, **x} for x in opened)
                append_current_snapshot(account, tickers, server_ms)
                state["inverse_volatility_status"][key] = {
                    "status": "ACTIVE",
                    "timestamp_ms": server_ms,
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                    "long_volatility": str(profile["long_volatility"]),
                    "short_volatility": str(profile["short_volatility"]),
                    "long_weight": str(profile["long_weight"]),
                    "short_weight": str(profile["short_weight"]),
                    "equal_exposure_pair_volatility": str(profile["equal_exposure_volatility"]),
                    "inverse_volatility_pair_volatility": str(profile["alternative_base_volatility"]),
                    "estimated_volatility_reduction": str(profile["estimated_volatility_reduction"]),
                    "volatility_observations": int(profile["observations"]),
                    "leverage_multiplier": str(profile["leverage_multiplier"]),
                    "requested_gross_leverage": str(requested_gross_leverage),
                    "gross_leverage": str(gross_leverage),
                    "bootstrap_from_baseline": cfg["baseline"],
                }
            except Exception as exc:
                state["inverse_volatility_status"][key] = {
                    "status": "WAITING_FOR_VALID_VOLATILITY_OR_EXECUTION",
                    "timestamp_ms": server_ms,
                    "reason": f"{type(exc).__name__}: {str(exc)[:240]}",
                    "lookback_days": DEFAULT_LOOKBACK_DAYS,
                }
        # The original selection record predates deployment of the shadow
        # portfolios. Attach the successful bootstrap estimates without
        # rewriting any baseline trade or equity history.
        direct_shadow_status = state["inverse_volatility_status"].get(
            "direct_inverse_volatility", {}
        )
        if (
            direct_shadow_status.get("status") == "ACTIVE"
            and state.get("selection_history")
        ):
            state["selection_history"][-1]["inverse_volatility"] = {
                "lookback_days": DEFAULT_LOOKBACK_DAYS,
                "direct_profile": dict(direct_shadow_status),
                "status": "BOOTSTRAPPED_FROM_PRIMARY_PAIR",
            }
    report = {
        "timestamp_ms": server_ms, "mode": "FIVE_MINUTE_PAPER_MONITOR",
        "universe_count": len(instruments), "ticker_count": len(tickers),
        "ticker_coverage": coverage, "selection": selection and {
            "highest_positive": {"symbol": selection["highest_positive"]["instrument"]["symbol"],
                                 "rate": str(selection["highest_positive"]["rate"])},
            "most_negative": {"symbol": selection["most_negative"]["instrument"]["symbol"],
                              "rate": str(selection["most_negative"]["rate"])},
        },
        "settlement_events": settlement_events, "entry_events": entry_events,
        "inverse_volatility_status": state["inverse_volatility_status"],
        "accounts": {},
        "halted": state["halted"],
    }
    for key, account in state["accounts"].items():
        marks = {int(p["instrument_id"]): next(
            x for x in tickers if x["symbol"] == p["symbol"]
        ) for p in account.get("positions", [])}
        nav = portfolio_nav(account, marks)
        report["accounts"][key] = {
            "account_id": account["account_id"], "initial_capital": account["initial_capital"],
            "nav": str(nav), "cash": account["cash"], "fees_paid": account["fees_paid"],
            "confirmed_funding": account["confirmed_funding"],
            "positions": account["positions"], "equity_curve": account["equity_curve"],
            "halted": state["halted"][key],
        }
    ROOT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    state["cycle_history"].append({
        "timestamp_ms": server_ms,
        "decision_date": decision_date,
        "universe_count": len(instruments),
        "ticker_count": len(tickers),
        "ticker_coverage": str(coverage),
        "entry_event_count": len(entry_events),
        "settlement_event_count": len(settlement_events),
    })
    save_state(state)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, sort_keys=True, indent=2, default=str) + "\n",
                           encoding="utf-8")
    print(json.dumps(report, sort_keys=True, indent=2, default=str))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL_CLOSED: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
