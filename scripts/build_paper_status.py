from __future__ import annotations

import json
import os
from decimal import Decimal

from funding_relative_performance.mexc_portfolio import portfolio_nav
from pathlib import Path
from xml.sax.saxutils import escape

STATE = Path(os.environ.get("PAPER_STATE_DIR", "state")) / "funding_accounts.json"
ROOT = Path(os.environ.get("REPORT_ROOT", "."))
NAMES = {
    "direct": ("Direct funding extremes", "direct_funding_equity_curve.svg"),
    "inverse": ("Inverse funding extremes", "inverse_funding_equity_curve.svg"),
}


def svg_curve(points: list[dict], title: str) -> str:
    values = [Decimal(str(x["nav"])) for x in points]
    if not values:
        values = [Decimal("100")]
    width, height, left, right, top, bottom = 1000, 480, 80, 960, 60, 410
    low, high = min(values), max(values)
    spread = max(high - low, Decimal("0.000001"))
    coords = []
    for i, value in enumerate(values):
        x = left + (right-left) * (i / max(1, len(values)-1))
        y = bottom - float((value-low)/spread) * (bottom-top)
        coords.append(f"{x:.2f},{y:.2f}")
    polyline = " ".join(coords)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#ffffff"/>
<text x="{left}" y="32" font-family="Arial" font-size="22" fill="#222">{escape(title)}</text>
<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="#777"/>
<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="#777"/>
<polyline points="{polyline}" fill="none" stroke="#1769aa" stroke-width="3"/>
<text x="{left}" y="{bottom+30}" font-family="Arial" font-size="14" fill="#444">Observations: {len(values)}</text>
<text x="{right}" y="{bottom+30}" text-anchor="end" font-family="Arial" font-size="14" fill="#444">NAV range: {low:.4f}–{high:.4f} USDT</text>
</svg>
'''


def main() -> None:
    state = json.loads(STATE.read_text(encoding="utf-8"))
    lines = [
        "# Funding Relative Performance — Paper Status",
        "",
        "**PAPER ONLY · NO LIVE ORDERS**",
        "",
        f"- Last daily decision date: {state.get('last_decision_date') or 'Not yet completed'}",
        f"- Latest cycle records: {len(state.get('cycle_history', []))}",
        "",
        "| Metric | Direct funding extremes | Inverse funding extremes |",
        "|---|---:|---:|",
        "| Starting capital | 100 USDT | 100 USDT |",
        "| Current NAV |",
    ]
    direct = state["accounts"]["direct"]
    inverse = state["accounts"]["inverse"]
    latest_selection = state.get("selection_history", [])[-1] if state.get("selection_history") else None
    for key, account in (("direct", direct), ("inverse", inverse)):
        nav = str(portfolio_nav(account, {}))
        lines[-1] += f" {nav} USDT |" if key == "direct" else f" {nav} USDT |"
    lines += [
        f"| Confirmed funding | {direct['confirmed_funding']} USDT | {inverse['confirmed_funding']} USDT |",
        f"| Fees paid | {direct['fees_paid']} USDT | {inverse['fees_paid']} USDT |",
        f"| Open positions | {len(direct.get('positions', []))} | {len(inverse.get('positions', []))} |",
        f"| Halted | {state['halted']['direct']} | {state['halted']['inverse']} |",
        "",
        "## Latest selected funding extremes",
        "",
        (
            f"- Highest positive: {latest_selection['highest_positive']['symbol']} "
            f"({latest_selection['highest_positive']['rate']})"
            if latest_selection else "- Highest positive: not yet selected"
        ),
        (
            f"- Most negative: {latest_selection['most_negative']['symbol']} "
            f"({latest_selection['most_negative']['rate']})"
            if latest_selection else "- Most negative: not yet selected"
        ),
        (
            f"- Eligible instruments: {latest_selection['eligible_count']}"
            if latest_selection else "- Eligible instruments: not yet measured"
        ),
        "",
        "## Direct funding extremes",
        "",
        "Long the highest positive funding rate; short the most negative funding rate.",
        "",
        f"![Direct funding extremes equity curve]({NAMES['direct'][1]})",
        "",
        "## Inverse funding extremes",
        "",
        "Long the most negative funding rate; short the highest positive funding rate.",
        "",
        f"![Inverse funding extremes equity curve]({NAMES['inverse'][1]})",
        "",
        "Funding cashflows are booked only from confirmed settlement history with a stored mark at or before settlement. Current funding rates are selection signals, not realized income. Short samples do not establish profitability.",
    ]
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "PAPER_STATUS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for key, (title, filename) in NAMES.items():
        (ROOT / filename).write_text(
            svg_curve(state["accounts"][key].get("equity_curve", []), title),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
