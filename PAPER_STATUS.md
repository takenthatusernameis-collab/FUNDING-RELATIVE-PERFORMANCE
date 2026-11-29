# Funding Relative Performance — Four-Path Paper Status

**PAPER ONLY · NO LIVE ORDERS**

- Last daily decision date: 2026-11-29
- Latest completed cycle records: 3
- Inverse-volatility paths preserve each baseline's exact instruments and directions. The 30-day paired-return inverse-volatility weights are followed by an upward-only leverage multiplier equal to equal-exposure pair volatility divided by inverse-volatility pair volatility; total gross exposure is capped at 5x NAV and contract limits.

| Metric | Direct funding extremes — equal notional | Direct funding extremes — inverse-volatility sizing | Inverse funding extremes — equal notional | Inverse funding extremes — inverse-volatility sizing |
|---|---:|---:|---:|---:|
| Starting capital | 100 USDT | 100 USDT | 100 USDT | 100 USDT |
| Current NAV | 98.710947118000000 USDT | 98.38392439399999999999999999 USDT | 101.02636336 USDT | 100.9074349460000000000000000 USDT |
| Confirmed funding | 0 USDT | 0 USDT | 0 USDT | 0 USDT |
| Fees paid | 0.039942882 USDT | 0.039645606 USDT | 0.03995664 USDT | 0.039755054 USDT |
| Open positions | 2 | 2 | 2 | 2 |
| Halted | False | False | False | False |

## Inverse-volatility leverage controls

- direct_inverse_volatility: AWAITING_PAIRED_VOLATILITY_PROFILE; gross leverage 2x; multiplier 1x; paired daily returns 0
- inverse_inverse_volatility: AWAITING_PAIRED_VOLATILITY_PROFILE; gross leverage 2x; multiplier 1x; paired daily returns 0

## Latest selected funding extremes

- Highest positive: CSOPSKHYNIX2L_USDT (0.001049)
- Most negative: THE_USDT (-0.009811)
- Eligible instruments: 1086
- Inverse-volatility estimate: ACTIVE — no reason reported

## Direct funding extremes

Long the highest positive funding rate; short the most negative funding rate.

![Direct equal-notional equity curve](direct_funding_equity_curve.svg)

![Direct inverse-volatility equity curve](direct_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** CSOPSKHYNIX2L_USDT long: 36.26% weight, 0.1181463063465738657019610729 30d asset volatility, 2x target gross leverage; THE_USDT short: 63.74% weight, 0.06721605587886306134472324417 30d asset volatility, 2x target gross leverage

## Inverse funding extremes

Long the most negative funding rate; short the highest positive funding rate.

![Inverse equal-notional equity curve](inverse_funding_equity_curve.svg)

![Inverse inverse-volatility equity curve](inverse_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** THE_USDT long: 63.74% weight, 0.06721605587886306134472324417 30d asset volatility, 2x target gross leverage; CSOPSKHYNIX2L_USDT short: 36.26% weight, 0.1181463063465738657019610729 30d asset volatility, 2x target gross leverage

## Method and limitations

- Both legs use the same 30 synchronized completed UTC daily close-to-close return observations; the current incomplete UTC day is excluded.
- Long weight = short-leg volatility / (long-leg volatility + short-leg volatility); short weight = 1 - long weight.
- Equal-exposure pair returns = long return - short return. Inverse-vol pair returns = 2 × (long weight × long return - short weight × short return).
- The leverage multiplier = max(1, equal-exposure pair volatility / inverse-vol pair volatility). Total gross target = baseline 2× NAV gross exposure × this multiplier, capped at 5× NAV and the selected contracts' leverage limits. It never de-levers below baseline because the reference alternative only scales upward.
- Fewer than 30 paired returns falls back to 50/50 weights and the 2x baseline gross target; it does not use NAV-curve volatility or block the shadow path.
- Each shadow has its own NAV, positions, fees, confirmed funding, risk state and equity curve. The baseline account remains unchanged. The 25% drawdown latch applies independently and is not relaxed by the leverage target.
- Funding cashflows are booked only from confirmed settlement history with a stored mark at or before settlement. Current funding rates are selection signals, not realized income.
- The alternatives begin from their first verified inverse-volatility paper execution; earlier baseline history is not fabricated or retroactively rewritten.
- Short samples do not establish profitability.
