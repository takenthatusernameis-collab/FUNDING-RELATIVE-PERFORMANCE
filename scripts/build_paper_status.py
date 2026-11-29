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
        "- Inverse-volatility paths preserve each baseline's exact instruments and directions. The 30-day paired-return inverse-volatility weights are followed by an upward-only leverage multiplier equal to equal-exposure pair volatility divided by inverse-volatility pair volatility; total gross exposure is capped at 5x NAV and contract limits.",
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
            f"- {key}: {state.get('inverse_volatility_status', {}).get(key, {}).get('leverage_status', 'AWAITING_PAIRED_VOLATILITY_PROFILE')}; "
            f"gross leverage {state.get('inverse_volatility_status', {}).get(key, {}).get('gross_leverage', '2')}x; "
            f"multiplier {state.get('inverse_volatility_status', {}).get(key, {}).get('leverage_multiplier', '1')}x; "
            f"paired daily returns {state.get('inverse_volatility_status', {}).get(key, {}).get('volatility_observations', 0)}"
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
        direct_profile = vol.get("direct_profile", {})
        inverse_profile = vol.get("inverse_profile", {})
        if direct_profile:
            lines.extend([
                f"- Direct-path inverse-vol weights: "
                f"{Decimal(str(direct_profile.get('long_weight', '0.5'))) * 100:.2f}% long / "
                f"{Decimal(str(direct_profile.get('short_weight', '0.5'))) * 100:.2f}% short; "
                f"risk-matching multiplier {direct_profile.get('leverage_multiplier', '1')}x "
                f"from {direct_profile.get('observations', 0)} paired daily returns.",
                f"- Inverse-path inverse-vol weights: "
                f"{Decimal(str(inverse_profile.get('long_weight', '0.5'))) * 100:.2f}% long / "
                f"{Decimal(str(inverse_profile.get('short_weight', '0.5'))) * 100:.2f}% short; "
                f"risk-matching multiplier {inverse_profile.get('leverage_multiplier', '1')}x "
                f"from {inverse_profile.get('observations', 0)} paired daily returns.",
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
        "- Both legs use the same 30 synchronized completed UTC daily close-to-close return observations; the current incomplete UTC day is excluded.",
        "- Long weight = short-leg volatility / (long-leg volatility + short-leg volatility); short weight = 1 - long weight.",
        "- Equal-exposure pair returns = long return - short return. Inverse-vol pair returns = 2 × (long weight × long return - short weight × short return).",
        "- The leverage multiplier = max(1, equal-exposure pair volatility / inverse-vol pair volatility). Total gross target = 2x baseline gross leverage × this multiplier, capped at 5x NAV and the selected contracts' leverage limits. It never de-levers below the baseline because the reference alternative only scales upward.",
        "- Fewer than 30 paired returns falls back to 50/50 weights and the 2x baseline gross target; it does not use NAV-curve volatility or block the shadow path.",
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
