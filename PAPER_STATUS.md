# Funding Relative Performance — Four-Path Paper Status

**PAPER ONLY · NO LIVE ORDERS**

- Last daily decision date: 2026-11-29
- Latest completed cycle records: 3
- Inverse-volatility shadows use the same selected instruments and directions as their baseline path, with 30 completed daily close-to-close returns and unchanged total gross notional.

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

## Method and limitations

- Volatility is the sample standard deviation of the last 30 completed UTC daily close-to-close returns.
- The current incomplete UTC daily candle is excluded; insufficient history or zero volatility fails closed for the shadow sizing path.
- Shadow targets keep combined gross notional at 2× NAV before lot rounding. Lower-volatility legs receive larger weights.
- Each shadow has its own NAV, positions, fees, confirmed funding, risk state and equity curve. It does not modify the equal-notional account.
- Funding cashflows are booked only from confirmed settlement history with a stored mark at or before settlement. Current funding rates are selection signals, not realized income.
- The alternatives begin from their first verified inverse-volatility paper execution; earlier baseline history is not fabricated or retroactively rewritten.
- Short samples do not establish profitability.
