# Funding Relative Performance — Four-Path Paper Status

**PAPER ONLY · NO LIVE ORDERS**

- Last daily decision date: 2026-11-29
- Latest completed cycle records: 3
- This status snapshot predates the paired-return leverage overlay implementation below; its displayed NAVs, positions and curves have not yet been regenerated under the new sizing rule. The next daily paper decision will apply the updated formula.

| Metric | Direct funding extremes — equal notional | Direct funding extremes — inverse-volatility sizing | Inverse funding extremes — equal notional | Inverse funding extremes — inverse-volatility sizing |
|---|---:|---:|---:|---:|
| Starting capital | 100 USDT | 100 USDT | 100 USDT | 100 USDT |
| Current NAV | 98.710947118000000 USDT | 98.38392439399999999999999999 USDT | 101.02636336 USDT | 100.9074349460000000000000000 USDT |
| Confirmed funding | 0 USDT | 0 USDT | 0 USDT | 0 USDT |
| Fees paid | 0.039942882 USDT | 0.039645606 USDT | 0.03995664 USDT | 0.039755054 USDT |
| Open positions | 2 | 2 | 2 | 2 |
| Halted | False | False | False | False |

## Latest selected funding extremes

- Highest positive: CSOPSKHYNIX2L_USDT (0.001049)
- Most negative: THE_USDT (-0.009811)
- Eligible instruments: 1086
- Highest-positive instrument 30-day realized volatility: 0.1181463063465738657019610729
- Most-negative instrument 30-day realized volatility: 0.06721605587886306134472324417

## Direct funding extremes

Long the highest positive funding rate; short the most negative funding rate.

![Direct equal-notional equity curve](direct_funding_equity_curve.svg)

![Direct inverse-volatility equity curve](direct_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** CSOPSKHYNIX2L_USDT long: 36.26% weight, 0.1181463063465738657019610729 30d volatility; THE_USDT short: 63.74% weight, 0.06721605587886306134472324417 30d volatility

## Inverse funding extremes

Long the most negative funding rate; short the highest positive funding rate.

![Inverse equal-notional equity curve](inverse_funding_equity_curve.svg)

![Inverse inverse-volatility equity curve](inverse_funding_inverse_volatility_equity_curve.svg)

**Inverse-volatility allocation:** THE_USDT long: 63.74% weight, 0.06721605587886306134472324417 30d volatility; CSOPSKHYNIX2L_USDT short: 36.26% weight, 0.1181463063465738657019610729 30d volatility

## Inverse-volatility risk-matching method

- Both legs use the same 30 synchronized completed UTC daily close-to-close return observations; the current incomplete UTC day is excluded.
- Long weight = short-leg volatility / (long-leg volatility + short-leg volatility); short weight = 1 - long weight.
- Equal-exposure pair returns = long return - short return. Inverse-volatility pair returns = 2 × (long weight × long return - short weight × short return).
- The leverage multiplier = max(1, equal-exposure pair volatility / inverse-volatility pair volatility). Total gross target = baseline 2× NAV gross exposure × multiplier, capped at 5× NAV and the selected contracts' leverage limits. It only scales upward.
- With fewer than 30 paired returns, the shadow uses 50/50 weights and baseline 2× gross exposure. The overlay compares paired asset returns, not the two accounts' historical NAV curves.
- Each shadow has its own NAV, positions, fees, confirmed funding, risk state and equity curve. It does not modify the equal-notional account.
- Funding cashflows are booked only from confirmed settlement history with a stored mark at or before settlement. Current funding rates are selection signals, not realized income.
- The alternatives begin from their first verified inverse-volatility paper execution; earlier baseline history is not fabricated or retroactively rewritten.
- Short samples do not establish profitability.
