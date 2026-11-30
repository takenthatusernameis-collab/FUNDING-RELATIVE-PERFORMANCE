"""Reconstruct auditable per-trade history from immutable paper-cycle reports.

The source of truth remains the per-run reports on the state branch and the
current account state. This module creates a derived, read-only view; it never
changes portfolio accounting or infers missing execution prices.
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Iterable

D = Decimal
ZERO = D("0")


def _dec(value: object, default: str = "0") -> Decimal:
    try:
        result = D(str(value if value is not None else default))
    except Exception as exc:
        raise ValueError(f"Invalid decimal in trade history: {value!r}") from exc
    if not result.is_finite():
        raise ValueError("Non-finite decimal in trade history")
    return result


def _utc(timestamp_ms: int | None) -> str | None:
    if timestamp_ms is None:
        return None
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC).isoformat()


def _trade_id(account_id: str, strategy_id: str, instrument_id: int,
              entry_timestamp_ms: int, symbol: str, side: str) -> str:
    raw = "|".join((account_id, strategy_id, str(instrument_id),
                    str(entry_timestamp_ms), symbol, side))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _snapshot_position(report: dict[str, Any], account: str,
                       symbol: str, side: str) -> dict[str, Any] | None:
    snapshot = report.get("accounts", {}).get(account, {})
    for position in snapshot.get("positions", []):
        if position.get("symbol") == symbol and position.get("side") == side:
            return position
    return None


def _normalise_reports(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort reports and remove byte-equivalent duplicate cycle snapshots."""
    unique: dict[str, dict[str, Any]] = {}
    for report in reports:
        if not isinstance(report, dict):
            continue
        timestamp = report.get("timestamp_ms")
        if not isinstance(timestamp, int) or timestamp <= 0:
            continue
        canonical_row = {key: value for key, value in report.items() if key != "_source_file"}
        canonical = json.dumps(canonical_row, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        unique.setdefault(digest, report)
    return sorted(unique.values(), key=lambda row: (
        int(row["timestamp_ms"]), str(row.get("_source_file", row.get("run_id", "")))
    ))


def build_trade_history(reports: Iterable[dict[str, Any]],
                        account_state: dict[str, Any]) -> dict[str, Any]:
    """Build per-trade records, funding allocations and reconciliation checks."""
    ordered_reports = _normalise_reports(reports)
    account_states = account_state.get("accounts", {})
    active: dict[tuple[str, int], dict[str, Any]] = {}
    trades: dict[str, dict[str, Any]] = {}
    funding_events: list[dict[str, Any]] = []
    unmatched_events: list[dict[str, Any]] = []
    report_ids: list[str] = []

    def make_trade(account: str, position: dict[str, Any],
                   report: dict[str, Any], open_event: dict[str, Any] | None = None
                   ) -> dict[str, Any]:
        account_row = account_states.get(account, {})
        instrument_id = int(position.get("instrument_id", -1))
        symbol = str(position.get("symbol", (open_event or {}).get("symbol", "UNKNOWN")))
        side = str(position.get("side", (open_event or {}).get("side", "UNKNOWN")))
        entry_ts = int(position.get("entry_timestamp_ms") or report["timestamp_ms"])
        account_id = str(account_row.get("account_id", account))
        strategy_id = str(account_row.get("strategy_id", "unknown"))
        tid = _trade_id(account_id, strategy_id, instrument_id, entry_ts, symbol, side)
        row = {
            "trade_id": tid,
            "account": account,
            "account_id": account_id,
            "strategy_id": strategy_id,
            "instrument_id": instrument_id,
            "symbol": symbol,
            "side": side,
            "status": "OPEN",
            "entry_timestamp_ms": entry_ts,
            "entry_price": str(position.get("entry_price", (open_event or {}).get("fill_price", ""))),
            "quantity": str(position.get("quantity", (open_event or {}).get("quantity", ""))),
            "entry_fee_usdt": str(position.get("entry_fee", (open_event or {}).get("fee", "0"))),
            "leverage": str(position.get("leverage", (open_event or {}).get("position_leverage", ""))),
            "stop_price": str(position.get("stop_price", "")),
            "entry_notional_usdt": "",
            "funding_events": [],
            "funding_pnl_usdt": "0",
            "partial_realized_net_pnl_usdt": "0",
            "source_open_timestamp_ms": int(report["timestamp_ms"]),
            "source_open_report": report.get("_source_file", ""),
            "source_open_event": (open_event or {}).get("event", "POSITION_SNAPSHOT"),
        }
        if row["entry_price"] and row["quantity"]:
            row["entry_notional_usdt"] = str(
                _dec(row["entry_price"]) * _dec(row["quantity"])
            )
        return row

    def find_active(account: str, instrument_id: int,
                    symbol: str | None = None, side: str | None = None
                    ) -> dict[str, Any] | None:
        row = active.get((account, instrument_id))
        if row is not None:
            return row
        if symbol is not None:
            for (key_account, _), candidate in active.items():
                if key_account == account and candidate["symbol"] == symbol and (
                    side is None or candidate["side"] == side
                ):
                    return candidate
        return None

    def record_close_event(event: dict[str, Any], report: dict[str, Any],
                           timestamp_ms: int) -> bool:
        """Apply a full or partial close event from either historical event collection."""
        account = str(event.get("account", ""))
        symbol = str(event.get("symbol", ""))
        side = str(event.get("side", ""))
        snapshot_position = _snapshot_position(report, account, symbol, side)
        instrument_id = int(
            event.get("instrument_id")
            or (snapshot_position or {}).get("instrument_id", -1)
        )
        is_close = "net_trade_pnl" in event or "partial_realized_net_pnl" in event
        if not is_close:
            return False
        trade = find_active(account, instrument_id, symbol, side)
        if trade is None:
            unmatched_events.append({
                "type": "UNMATCHED_CLOSE_EVENT",
                "account": account,
                "symbol": symbol,
                "side": side,
                "instrument_id": instrument_id,
                "exit_timestamp_ms": event.get("exit_timestamp_ms", timestamp_ms),
                "source_report_timestamp_ms": timestamp_ms,
                "source_report": report.get("_source_file", ""),
            })
            return True
        if "partial_realized_net_pnl" in event:
            partial = _dec(event["partial_realized_net_pnl"])
            trade["partial_realized_net_pnl_usdt"] = str(
                _dec(trade["partial_realized_net_pnl_usdt"]) + partial
            )
            trade.setdefault("partial_exits", []).append({
                "timestamp_ms": int(event.get("exit_timestamp_ms", timestamp_ms)),
                "exit_price": str(event.get("exit_price", "")),
                "quantity": str(event.get("quantity_delta", "")),
                "realized_gross_pnl_usdt": str(event.get("realized_gross_pnl", "")),
                "allocated_entry_fee_usdt": str(event.get("allocated_entry_fee", "")),
                "exit_fee_usdt": str(event.get("exit_fee", "")),
                "net_pnl_usdt": str(partial),
            })
        if "net_trade_pnl" in event:
            trade.update({
                "status": "CLOSED",
                "exit_timestamp_ms": int(event.get("exit_timestamp_ms", timestamp_ms)),
                "exit_price": str(event.get("exit_price", "")),
                "realized_gross_pnl_usdt": str(event.get("realized_gross_pnl", "")),
                "entry_fee_usdt": str(event.get("entry_fee", trade["entry_fee_usdt"])),
                "exit_fee_usdt": str(event.get("exit_fee", "0")),
                "net_trade_pnl_usdt": str(event["net_trade_pnl"]),
                "close_reason": str(event.get("event", "")) or "DAILY_REBALANCE_OR_ROTATION",
                "exit_shortfall_bps": str(event.get("shortfall_bps", "")),
                "source_close_report_timestamp_ms": timestamp_ms,
                "source_close_report": report.get("_source_file", ""),
            })
            # Resolve through the matched trade, since some legacy close
            # payloads omit instrument_id and are matched by symbol/side.
            active.pop((account, int(trade["instrument_id"])), None)
        return True

    for report in ordered_reports:
        timestamp_ms = int(report["timestamp_ms"])
        report_ids.append(str(report.get("_source_file", report.get("run_id", timestamp_ms))))

        # Settlement events are processed before same-cycle exits/rebalances:
        # this matches the paper engine's funding-before-close execution order.
        settlement_rows = report.get("settlement_events", [])
        # First attribute all confirmed funding in the cycle while the positions
        # are still active; legacy close rows are applied only after this pass.
        for event in settlement_rows:
            if "net_trade_pnl" in event or "partial_realized_net_pnl" in event:
                continue
            if "funding_timestamp_ms" not in event or "cashflow_usdt" not in event:
                unmatched_events.append({
                    "type": "UNCLASSIFIED_SETTLEMENT_EVENT",
                    "account": str(event.get("account", "")),
                    "instrument_id": event.get("instrument_id", -1),
                    "event": event.get("event", ""),
                    "event_keys": sorted(str(key) for key in event),
                    "source_report_timestamp_ms": timestamp_ms,
                    "source_report": report.get("_source_file", ""),
                })
                continue
            account = str(event.get("account", ""))
            instrument_id = int(event.get("instrument_id", -1))
            trade = find_active(account, instrument_id)
            if trade is None:
                unmatched_events.append({
                    "type": "UNMATCHED_FUNDING_SETTLEMENT",
                    "account": account,
                    "instrument_id": instrument_id,
                    "timestamp_ms": event.get("funding_timestamp_ms"),
                    "source_report_timestamp_ms": timestamp_ms,
                    "source_report": report.get("_source_file", ""),
                })
                continue
            funding = {
                "account": account,
                "trade_id": trade["trade_id"],
                "symbol": trade["symbol"],
                "side": trade["side"],
                "instrument_id": instrument_id,
                "funding_timestamp_ms": int(event["funding_timestamp_ms"]),
                "funding_rate": str(event.get("funding_rate", "")),
                "settlement_mark_price": str(event.get("settlement_mark_price", "")),
                "settlement_mark_timestamp_ms": event.get("settlement_mark_timestamp_ms"),
                "settlement_mark_source": event.get("settlement_mark_source", "NOT_RECORDED"),
                "cashflow_usdt": str(event["cashflow_usdt"]),
                "source_report_timestamp_ms": timestamp_ms,
                "source_report": report.get("_source_file", ""),
            }
            trade["funding_events"].append(funding)
            trade["funding_pnl_usdt"] = str(
                _dec(trade["funding_pnl_usdt"]) + _dec(funding["cashflow_usdt"])
            )
            funding_events.append(funding)

        # Older reports stored close events in settlement_events. Process them
        # after funding regardless of array order to preserve engine chronology.
        for event in settlement_rows:
            if "net_trade_pnl" in event or "partial_realized_net_pnl" in event:
                record_close_event(event, report, timestamp_ms)

        for event in report.get("entry_events", []):
            account = str(event.get("account", ""))
            event_name = str(event.get("event", ""))
            symbol = str(event.get("symbol", ""))
            side = str(event.get("side", ""))
            snapshot_position = _snapshot_position(report, account, symbol, side)
            instrument_id = int(
                event.get("instrument_id")
                or (snapshot_position or {}).get("instrument_id", -1)
            )

            if record_close_event(event, report, timestamp_ms):
                continue

            # Opening event. Position snapshot is authoritative for timestamp,
            # leverage and entry fee; event payload retains fill-specific details.
            if event_name.startswith("OPEN"):
                if snapshot_position is None:
                    unmatched_events.append({
                        "type": "OPEN_EVENT_WITHOUT_POSITION_SNAPSHOT",
                        "account": account, "symbol": symbol, "side": side,
                        "source_report_timestamp_ms": timestamp_ms,
                    })
                    continue
                trade = make_trade(account, snapshot_position, report, event)
                active[(account, int(trade["instrument_id"]))] = trade
                trades[trade["trade_id"]] = trade
                trade["entry_fill_price"] = str(event.get("fill_price", trade["entry_price"]))
                trade["entry_fee_usdt"] = str(event.get("fee", trade["entry_fee_usdt"]))
                trade["funding_rate_at_selection"] = str(
                    event.get("funding_rate_at_selection", "")
                )
                for key in ("target_notional_usdt", "gross_leverage_target",
                            "position_leverage", "inverse_volatility_weight",
                            "realized_volatility_30d"):
                    if key in event:
                        trade[key] = str(event[key])

        # Reconcile the end-of-cycle position snapshot with the active map.
        for account, account_report in report.get("accounts", {}).items():
            for position in account_report.get("positions", []):
                instrument_id = int(position.get("instrument_id", -1))
                key = (str(account), instrument_id)
                existing = active.get(key)
                if existing is None:
                    trade = make_trade(str(account), position, report)
                    active[key] = trade
                    trades[trade["trade_id"]] = trade
                else:
                    existing["last_mark_price"] = str(
                        position.get("last_mark_price", existing.get("last_mark_price", ""))
                    )
                    existing["current_quantity"] = str(position.get("quantity", existing["quantity"]))
                    existing["stop_price"] = str(position.get("stop_price", existing.get("stop_price", "")))

    # Final account state is the latest authoritative source for currently open
    # positions and marks, even if the latest run was a monitor-only cycle.
    for account, account_row in account_states.items():
        current_ids: set[int] = set()
        for position in account_row.get("positions", []):
            instrument_id = int(position.get("instrument_id", -1))
            current_ids.add(instrument_id)
            key = (str(account), instrument_id)
            trade = active.get(key)
            if trade is None:
                trade = make_trade(str(account), position, {
                    "timestamp_ms": int(position.get("entry_timestamp_ms", 1))
                })
                active[key] = trade
                trades[trade["trade_id"]] = trade
            trade["last_mark_price"] = str(position.get("last_mark_price", position.get("entry_price", "")))
            trade["current_quantity"] = str(position.get("quantity", trade["quantity"]))
            trade["stop_price"] = str(position.get("stop_price", trade.get("stop_price", "")))
            trade["leverage"] = str(position.get("leverage", trade.get("leverage", "")))
            trade["entry_fee_usdt"] = str(position.get("entry_fee", trade["entry_fee_usdt"]))

    # Flag active records that disappeared from current state without a matching
    # close event. Do not invent an exit price or realized P&L.
    for (account, instrument_id), trade in list(active.items()):
        current_positions = account_states.get(account, {}).get("positions", [])
        if not any(int(p.get("instrument_id", -1)) == instrument_id for p in current_positions):
            trade["status"] = "MISSING_EXIT_EVENT"
            trade["data_quality_warning"] = (
                "Position is absent from current state but no matching close event was found."
            )

    for trade in trades.values():
        trade["funding_events"].sort(key=lambda row: row["funding_timestamp_ms"])
        if trade["status"] == "CLOSED":
            trade["total_realized_pnl_including_funding_usdt"] = str(
                _dec(trade["net_trade_pnl_usdt"]) + _dec(trade["funding_pnl_usdt"])
            )
        else:
            mark = _dec(trade.get("last_mark_price", trade["entry_price"]))
            entry = _dec(trade["entry_price"])
            qty = _dec(trade.get("current_quantity", trade["quantity"]))
            gross = (mark - entry) * qty if trade["side"] == "long" else (entry - mark) * qty
            trade["unrealized_gross_pnl_usdt"] = str(gross)
            trade["mark_to_market_after_entry_fee_and_funding_usdt"] = str(
                gross - _dec(trade["entry_fee_usdt"]) + _dec(trade["funding_pnl_usdt"])
            )

    # Reconcile event-derived trade/funding totals against account aggregates.
    reconciliation = {}
    for account, account_row in account_states.items():
        closed = [t for t in trades.values() if t["account"] == account and t["status"] == "CLOSED"]
        event_values = [_dec(t["net_trade_pnl_usdt"]) for t in closed]
        persisted_values = [_dec(x) for x in account_row.get("closed_trade_net_pnls", [])]
        event_funding = sum(
            (_dec(t["funding_pnl_usdt"]) for t in trades.values() if t["account"] == account),
            ZERO,
        )
        persisted_funding = _dec(account_row.get("confirmed_funding", "0"))
        trade_match = (
            len(event_values) == len(persisted_values)
            and sum(event_values, ZERO) == sum(persisted_values, ZERO)
        )
        funding_match = event_funding == persisted_funding
        reconciliation[account] = {
            "closed_trade_count_from_events": len(event_values),
            "closed_trade_count_from_account_state": len(persisted_values),
            "closed_trade_net_pnl_from_events_usdt": str(sum(event_values, ZERO)),
            "closed_trade_net_pnl_from_account_state_usdt": str(sum(persisted_values, ZERO)),
            "closed_trade_reconciled": trade_match,
            "funding_event_total_usdt": str(event_funding),
            "confirmed_funding_account_state_usdt": str(persisted_funding),
            "funding_reconciled": funding_match,
        }
        if not trade_match:
            unmatched_events.append({"type": "CLOSED_TRADE_RECONCILIATION_MISMATCH", "account": account})
        if not funding_match:
            unmatched_events.append({"type": "FUNDING_RECONCILIATION_MISMATCH", "account": account})

    result_trades = sorted(trades.values(), key=lambda row: (
        int(row.get("entry_timestamp_ms", 0)), row["account"], row["symbol"], row["side"]
    ))
    funding_events.sort(key=lambda row: (
        int(row["funding_timestamp_ms"]), row["account"], row["symbol"]
    ))
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "source_report_count": len(ordered_reports),
        "source_reports": report_ids,
        "trade_count": len(result_trades),
        "closed_trade_count": sum(t["status"] == "CLOSED" for t in result_trades),
        "open_trade_count": sum(t["status"] == "OPEN" for t in result_trades),
        "funding_event_count": len(funding_events),
        "trades": result_trades,
        "funding_events": funding_events,
        "reconciliation": reconciliation,
        "unmatched_events": unmatched_events,
    }


def render_trade_history(history: dict[str, Any]) -> str:
    """Render a human-readable report without losing the machine-readable source."""
    lines = [
        "# Paper Trade History",
        "",
        "**PAPER ONLY — NO LIVE ORDERS**",
        "",
        f"- Source cycle reports: {history['source_report_count']}",
        f"- Individual trades: {history['trade_count']} "
        f"({history['closed_trade_count']} closed, {history['open_trade_count']} open)",
        f"- Confirmed funding settlement records: {history['funding_event_count']}",
        f"- Generated: {history['generated_at_utc']}",
        "",
        "Trade P&L below excludes funding; the funding column is separately evidenced. "
        "Total realized P&L adds confirmed funding to net trade P&L. Open-trade mark-to-market "
        "is unrealized and is not included in closed-trade totals.",
        "",
        "## Individual trades",
        "",
        "| Account | Symbol | Side | Status | Entry (UTC) | Entry price | Exit (UTC) | Exit price | Qty | Leverage | Net trade P&L | Funding | Total realized / mark-to-market |",
        "|---|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for trade in history["trades"]:
        entry_time = _utc(int(trade["entry_timestamp_ms"])) or ""
        exit_time = _utc(int(trade["exit_timestamp_ms"])) if trade.get("exit_timestamp_ms") else ""
        pnl = trade.get("net_trade_pnl_usdt", "")
        total = trade.get(
            "total_realized_pnl_including_funding_usdt",
            trade.get("mark_to_market_after_entry_fee_and_funding_usdt", ""),
        )
        lines.append(
            f"| {trade['account']} | {trade['symbol']} | {trade['side']} | {trade['status']} "
            f"| {entry_time} | {trade.get('entry_price', '')} | {exit_time} "
            f"| {trade.get('exit_price', '')} | {trade.get('quantity', '')} "
            f"| {trade.get('leverage', '')} | {pnl} | {trade.get('funding_pnl_usdt', '0')} "
            f"| {total} |"
        )
    lines.extend(["", "## Confirmed funding settlements", ""])
    lines.extend([
        "| Account | Symbol | Side | Settlement (UTC) | Rate | Fair mark | Cashflow (USDT) | Mark source |",
        "|---|---|---|---|---:|---:|---:|---|",
    ])
    for event in history["funding_events"]:
        lines.append(
            f"| {event['account']} | {event['symbol']} | {event['side']} "
            f"| {_utc(event['funding_timestamp_ms'])} | {event['funding_rate']} "
            f"| {event['settlement_mark_price']} | {event['cashflow_usdt']} "
            f"| {event['settlement_mark_source']} |"
        )
    lines.extend(["", "## Accounting reconciliation", ""])
    lines.extend([
        "| Account | Closed trades (events/state) | Net trade P&L (events/state) | Trade reconciliation | Funding (events/state) | Funding reconciliation |",
        "|---|---:|---:|---|---:|---|",
    ])
    for account, row in history["reconciliation"].items():
        lines.append(
            f"| {account} | {row['closed_trade_count_from_events']}/"
            f"{row['closed_trade_count_from_account_state']} | "
            f"{row['closed_trade_net_pnl_from_events_usdt']}/"
            f"{row['closed_trade_net_pnl_from_account_state_usdt']} | "
            f"{'PASS' if row['closed_trade_reconciled'] else 'MISMATCH'} | "
            f"{row['funding_event_total_usdt']}/"
            f"{row['confirmed_funding_account_state_usdt']} | "
            f"{'PASS' if row['funding_reconciled'] else 'MISMATCH'} |"
        )
    lines.extend(["", "## Data-quality exceptions", ""])
    if history["unmatched_events"]:
        for item in history["unmatched_events"]:
            lines.append(f"- {json.dumps(item, sort_keys=True)}")
    else:
        lines.append("- None.")
    lines.extend([
        "",
        "## Source and interpretation",
        "",
        "- Source of truth: immutable per-run JSON cycle reports on the repository state branch, "
        "reconciled against the current persisted paper account state.",
        "- Entry timestamps and leverage are taken from the position snapshot recorded at entry.",
        "- Exit prices, fees and realized trade P&L are taken from the recorded close event.",
        "- Funding is attributed only when its account and instrument match an open trade; "
        "settlement mark timestamp and source are retained.",
        "- Historical aggregate P&L is not expanded into synthetic trades. Any unmatched or "
        "unreconciled record is explicitly listed above.",
        "",
    ])
    return "\n".join(lines)
