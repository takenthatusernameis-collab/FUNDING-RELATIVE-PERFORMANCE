from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from funding_relative_performance.mexc_portfolio import portfolio_nav

STATE = Path(os.environ.get("PAPER_STATE_DIR", "state")) / "funding_accounts.json"
ROOT = Path(os.environ.get("REPORT_ROOT", "."))
NAMES = {
    "direct": ("Direct funding extremes — equal notional", "direct_funding_equity_curve.svg"),
    "direct_inverse_volatility": (
        "Direct funding extremes — inverse-volatility sizing",
        "direct_funding_inverse_volatility_equity_curve.svg",
    ),
    "inverse": ("Inverse funding extremes — equal notional", "inverse_funding_equity_curve.svg"),
    "inverse_inverse_volatility": (
        "Inverse funding extremes — inverse-volatility sizing",
        "inverse_funding_inverse_volatility_equity_curve.svg",
    ),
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


def account_metrics(account: dict) -> dict[str, str]:
    nav = portfolio_nav(account, {})
    return {
        "nav": str(nav),
        "funding": str(account["confirmed_funding"]),
        "fees": str(account["fees_paid"]),
        "positions": str(len(account.get("positions", []))),
    }


def shadow_sizing_detail(account: dict) -> str:
    positions = account.get("positions", [])
    if not positions:
        return "Not currently invested"
    items = []
    for position in positions:
        items.append(
            f"{position['symbol']} {position['side']}: "
            f"{Decimal(str(position['inverse_volatility_weight'])) * Decimal('100'):.2f}% "
            f"weight, {position['realized_volatility_30d']} 30d asset volatility, "
            f"{position.get('gross_leverage_target', '2')}x target gross leverage"
        )
    return "; ".join(items)


def main() -> None:
    state = json.loads(STATE.read_text(encoding="utf-8"))
    accounts = state["accounts"]
    metrics = {key: account_metrics(accounts[key]) for key in NAMES}
    headings = [NAMES[key][0] for key in NAMES]
    lines = [
        "# Funding Relative Performance — Four-Path Paper Status",
        "",
        "**PAPER ONLY · NO LIVE ORDERS**",
        "",
        f"- Last daily decision date: {state.get('last_decision_date') or 'Not yet completed'}",
        f"- Latest completed cycle records: {len(state.get('cycle_history', []))}",
        "- Inverse-volatility paths use the same instruments and directions as their baselines. Once 30 matched completed daily portfolio returns exist, gross exposure scales to match baseline realized portfolio volatility, capped at 5x NAV.",
        "",
        "| Metric | " + " | ".join(headings) + " |",
        "|---|" + "---:|" * len(NAMES),
        "| Starting capital | " + " | ".join("100 USDT" for _ in NAMES) + " |",
        "| Current NAV | " + " | ".join(f"{metrics[k]['nav']} USDT" for k in NAMES) + " |",
        "| Confirmed funding | " + " | ".join(f"{metrics[k]['funding']} USDT" for k in NAMES) + " |",
        "| Fees paid | " + " | ".join(f"{metrics[k]['fees']} USDT" for k in NAMES) + " |",
        "| Open positions | " + " | ".join(metrics[k]["positions"] for k in NAMES) + " |",
        "| Halted | " + " | ".join(str(state["halted"][k]) for k in NAMES) + " |",
        "",
        "## Inverse-volatility leverage controls",
        "",
        *[
            f"- {key}: {state.get('inverse_volatility_status', {}).get(key, {}).get('leverage_status', 'BASELINE_2X_NOT_YET_RISK_MATCHED')}; "
            f"gross leverage {state.get('inverse_volatility_status', {}).get(key, {}).get('gross_leverage', '2')}x; "
            f"matched daily returns {state.get('inverse_volatility_status', {}).get(key, {}).get('matched_daily_returns', 0)}; "
            f"risk sample {state.get('inverse_volatility_status', {}).get(key, {}).get('leverage_reason') or 'no fallback reason'}"
            for key in ("direct_inverse_volatility", "inverse_inverse_volatility")
        ],
        "",
        "## Latest selected funding extremes",
    ]
    latest_selection = (
        state.get("selection_history", [])[-1]
        if state.get("selection_history") else None
    )
    direct_shadow_status = state.get("inverse_volatility_status", {}).get(
        "direct_inverse_volatility", {}
    )
    if latest_selection:
        lines.extend([
            "",
            f"- Highest positive: {latest_selection['highest_positive']['symbol']} "
            f"({latest_selection['highest_positive']['rate']})",
            f"- Most negative: {latest_selection['most_negative']['symbol']} "
            f"({latest_selection['most_negative']['rate']})",
            f"- Eligible instruments: {latest_selection['eligible_count']}",
        ])
        vol = latest_selection.get("inverse_volatility", {})
        if direct_shadow_status.get("status") == "ACTIVE":
            vol = {
                "highest_positive_volatility": direct_shadow_status["long_volatility"],
                "most_negative_volatility": direct_shadow_status["short_volatility"],
                "lookback_days": direct_shadow_status.get("lookback_days", 30),
                "status": "ACTIVE",
            }
        if vol.get("highest_positive_volatility") is not None:
            lines.extend([
                f"- Highest-positive instrument 30-day realized volatility: "
                f"{vol['highest_positive_volatility']}",
                f"- Most-negative instrument 30-day realized volatility: "
                f"{vol['most_negative_volatility']}",
            ])
        else:
            lines.append(f"- Inverse-volatility estimate: {vol.get('status', 'unavailable')} "
                         f"— {vol.get('reason', 'no reason reported')}")
    else:
        lines.append("- No funding selection has yet been recorded.")
    lines.append("")
    lines.append("## Direct funding extremes")
    lines.extend([
        "",
        "Long the highest positive funding rate; short the most negative funding rate.",
        "",
        f"![Direct equal-notional equity curve]({NAMES['direct'][1]})",
        "",
        f"![Direct inverse-volatility equity curve]({NAMES['direct_inverse_volatility'][1]})",
        "",
        f"**Inverse-volatility allocation:** {shadow_sizing_detail(accounts['direct_inverse_volatility'])}",
        "",
        "## Inverse funding extremes",
        "",
        "Long the most negative funding rate; short the highest positive funding rate.",
        "",
        f"![Inverse equal-notional equity curve]({NAMES['inverse'][1]})",
        "",
        f"![Inverse inverse-volatility equity curve]({NAMES['inverse_inverse_volatility'][1]})",
        "",
        f"**Inverse-volatility allocation:** {shadow_sizing_detail(accounts['inverse_inverse_volatility'])}",
        "",
        "## Method and limitations",
        "",
        "- Volatility is the sample standard deviation of the last 30 completed UTC daily close-to-close returns.",
        "- The current incomplete UTC daily candle is excluded; insufficient history or zero volatility fails closed for the shadow sizing path.",
        "- Lower-volatility legs receive larger inverse-volatility weights. After 30 matched completed daily portfolio returns, gross leverage is scaled by baseline portfolio volatility divided by shadow portfolio volatility, bounded between 0.5x and 5x NAV (also respecting both contract leverage caps). Until then, shadows remain at baseline gross exposure (normally 2x NAV).",
        "- Each shadow has its own NAV, positions, fees, confirmed funding, risk state and equity curve. The baseline account remains unchanged. The 25% drawdown latch applies independently and is not relaxed by the leverage target.",
        "- Funding cashflows are booked only from confirmed settlement history with a stored mark at or before settlement. Current funding rates are selection signals, not realized income.",
        "- The alternatives begin from their first verified inverse-volatility paper execution; earlier baseline history is not fabricated or retroactively rewritten.",
        "- Short samples do not establish profitability.",
    ])
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "PAPER_STATUS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for key, (title, filename) in NAMES.items():
        (ROOT / filename).write_text(
            svg_curve(accounts[key].get("equity_curve", []), title),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
