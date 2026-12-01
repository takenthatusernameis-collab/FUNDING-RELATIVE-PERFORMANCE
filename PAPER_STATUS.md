# Funding Relative Performance — Four-Path Paper Status

**PAPER ONLY · NO LIVE ORDERS**

- Last daily decision date: 2026-12-01
- Latest completed cycle records: 9
- Inverse-volatility paths preserve each baseline's exact instruments and directions. The 30-day paired-return inverse-volatility weights are followed by an upward-only leverage multiplier equal to equal-exposure pair volatility divided by inverse-volatility pair volatility; total gross exposure is capped at 5x NAV and contract limits.

| Metric | Direct funding extremes — equal notional | Direct funding extremes — inverse-volatility sizing | Inverse funding extremes — equal notional | Inverse funding extremes — inverse-volatility sizing |
|---|---:|---:|---:|---:|
| Starting capital | 100 USDT | 100 USDT | 100 USDT | 100 USDT |
| Current NAV | 126.3234707915700000000000000 USDT | 144.0594511467399999999999998 USDT | 70.00250617244000000000000001 USDT | 70.58079913261999999999999998 USDT |
| Confirmed funding | -9.291406744430 USDT | -36.610189253260 USDT | 0.98782606644 USDT | 1.23947957062 USDT |
| Fees paid | 0.2308224640 USDT | 0.3861896000 USDT | 0.080389894 USDT | 0.078330438 USDT |
| Open positions | 2 | 2 | 0 | 0 |
| Halted | False | False | True | True |

## Inverse-volatility leverage controls

- direct_inverse_volatility: RISK_MATCHED_INVERSE_VOLATILITY; gross leverage 2.140485436788003519307119860x; multiplier 1.070242718394001759653559930x; paired daily returns 30
- inverse_inverse_volatility: AWAITING_PAIRED_VOLATILITY_PROFILE; gross leverage 2x; multiplier 1x; paired daily returns 0

## Latest selected funding extremes

- Highest positive: BULLA_USDT (0.003603)
- Most negative: EUL_USDT (-0.013183)
- Eligible instruments: 1086
- Direct-path inverse-vol weights: 39.10% long / 60.90% short; risk-matching multiplier 1.070242718394001759653559930x from 30 paired daily returns.
- Inverse-path inverse-vol weights: 60.90% long / 39.10% short; risk-matching multiplier 1.070242718394001759653559930x from 30 paired daily returns.

## Direct funding extremes

Long the highest positive funding rate; short the most negative funding rate.

![Direct equal-notional equity curve](direct_funding_equity_curve.svg)

![Direct inverse-volatility equity curve](direct_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** BULLA_USDT long: 39.10% weight, 0.2275394091731084476538704584 30d asset volatility, 2.140485436788003519307119860x target gross leverage; EUL_USDT short: 60.90% weight, 0.1460802158629402242666914851 30d asset volatility, 2.140485436788003519307119860x target gross leverage

## Inverse funding extremes

Long the most negative funding rate; short the highest positive funding rate.

![Inverse equal-notional equity curve](inverse_funding_equity_curve.svg)

![Inverse inverse-volatility equity curve](inverse_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** Not currently invested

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
