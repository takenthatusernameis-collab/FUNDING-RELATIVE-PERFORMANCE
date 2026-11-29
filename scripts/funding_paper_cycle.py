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

D = Decimal
ZERO = D("0")
INITIAL_CAPITAL = D("100")
LEVERAGE = D("2")
DRAWDOWN_LIMIT = D("0.25")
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


def decimal(value: object, field: str) -> Decimal:
    try:
        result = D(str(value))
    except Exception as exc:
        raise ValueError(f"Invalid {field}") from exc
    if not result.is_finite():
        raise ValueError(f"Non-finite {field}")
    return result


def initial_state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "accounts": {
            key: initial_portfolio_state(
                INITIAL_CAPITAL,
                account_id=cfg["account_id"],
                strategy_id=cfg["strategy_id"],
            )
            for key, cfg in ACCOUNTS.items()
        },
        "last_decision_date": None,
        "last_processed_settlements": {"direct": {}, "inverse": {}},
        "funding_ledger": {"direct": [], "inverse": []},
        "selection_history": [],
        "cycle_history": [],
        "halted": {"direct": False, "inverse": False},
    }


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return initial_state()
    value = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    if value.get("schema_version") != 1 or set(value.get("accounts", {})) != set(ACCOUNTS):
        raise RuntimeError("State schema/account identity mismatch; refusing reset")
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
    step, minimum, maximum, _ = base_quantity_rules(instrument, mark)
    raw = nav / mark
    quantity = (raw / step).to_integral_value(rounding=ROUND_DOWN) * step
    if quantity < minimum or quantity > maximum:
        raise ValueError(f"Venue lot bounds reject {instrument['symbol']}")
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


def persist_market_snapshot(tickers: list[dict[str, Any]], snapshot_ms: int) -> None:
    stamp = datetime.fromtimestamp(snapshot_ms / 1000, tz=UTC)
    directory = SNAPSHOT_DIR / stamp.strftime("%Y-%m-%d")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stamp:%H}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        for ticker in tickers:
            handle.write(json.dumps({"snapshot_timestamp_ms": snapshot_ms, **ticker},
                                    sort_keys=True, separators=(",", ":")) + "\n")


def mark_and_settle(client: MEXCPublicClient, state: dict[str, Any],
                    tickers: list[dict[str, Any]], server_ms: int) -> list[dict[str, Any]]:
    ticker_by_symbol = {str(x["symbol"]): x for x in tickers}
    events = []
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
                    mark = find_settlement_mark(DATA, int(position["instrument_id"]), ts)
                    if mark is None:
                        raise RuntimeError(f"Unresolved settlement mark: {position['symbol']} at {ts}")
                    event = apply_confirmed_funding(
                        account, position, decimal(item["funding_rate"], "rate"),
                        decimal(mark[1], "settlement mark"), ts,
                    )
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


def find_settlement_mark(data_root: Path, instrument_id: int, settlement_ms: int):
    from datetime import timedelta
    start_ms = settlement_ms - MAX_MARK_AGE_MS
    current = datetime.fromtimestamp(start_ms / 1000, tz=UTC).replace(minute=0, second=0, microsecond=0)
    end = datetime.fromtimestamp(settlement_ms / 1000, tz=UTC)
    best = None
    while current <= end:
        path = data_root / "data/snapshots" / current.strftime("%Y-%m-%d") / f"{current:%H}.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                ts = int(row.get("snapshot_timestamp_ms", 0))
                if int(row.get("instrument_id", -1)) == instrument_id and start_ms <= ts <= settlement_ms:
                    mark = row.get("mark_price")
                    if mark and decimal(mark, "mark") > 0 and (best is None or ts > best[0]):
                        best = (ts, str(mark))
        current += timedelta(hours=1)
    return best


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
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
    state = load_state()
    # Persist a valid genesis account file before any market-data gate can fail.
    # A failed first cycle therefore remains recoverable and auditable.
    if not STATE_FILE.exists():
        save_state(state)
    settlement_events = mark_and_settle(client, state, tickers, server_ms)
    decision_date = datetime.fromtimestamp(server_ms / 1000, tz=UTC).date().isoformat()
    selection = None
    entry_events = []
    if state["last_decision_date"] != decision_date:
        selection = select_extremes(instruments, tickers)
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
            marks = {
                int(p["instrument_id"]): next(
                    x for x in tickers if x["symbol"] == p["symbol"]
                )
                for p in account.get("positions", [])
            }
            nav = portfolio_nav(account, marks)
            long_notional = sum(
                (decimal(p["quantity"], "quantity") * decimal(marks[int(p["instrument_id"])]["mark_price"], "mark")
                 for p in account.get("positions", []) if p["side"] == "long"), ZERO
            )
            short_notional = sum(
                (decimal(p["quantity"], "quantity") * decimal(marks[int(p["instrument_id"])]["mark_price"], "mark")
                 for p in account.get("positions", []) if p["side"] == "short"), ZERO
            )
            append_equity_snapshot(account, server_ms, nav, long_notional, short_notional)
        state["last_decision_date"] = decision_date
        state["selection_history"].append({
            "timestamp_ms": server_ms,
            "highest_positive": {"symbol": selection["highest_positive"]["instrument"]["symbol"],
                                 "rate": str(selection["highest_positive"]["rate"])},
            "most_negative": {"symbol": selection["most_negative"]["instrument"]["symbol"],
                              "rate": str(selection["most_negative"]["rate"])},
            "eligible_count": selection["eligible_count"],
        })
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
