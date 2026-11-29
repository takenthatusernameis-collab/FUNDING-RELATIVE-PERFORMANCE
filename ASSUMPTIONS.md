# Assumptions and limitations

1. Funding rates are exchange-published instantaneous/current estimates; actual cashflows are taken from settled funding history.
2. The funding convention is long pays positive funding and receives negative funding; short receives positive and pays negative.
3. The selection is cross-sectional across active eligible contracts, not asset-category filtered.
4. A 98% ticker coverage gate is an operational minimum; incomplete per-contract ticker rows are excluded and reported. Universe metadata is refreshed every cycle.
5. MEXC public ticker snapshots may be delayed or incomplete; five-minute monitoring is sampled, not continuous.
6. Simulated fills use visible order-book depth and published taker fees; they do not guarantee achievable live execution.
7. Funding settlement marks are nearest stored marks at or before settlement, no older than five minutes. Missing marks are unresolved, not estimated.
8. The two strategy hypotheses are independent accounts with equal starting capital and matched sizing/cost assumptions. They are not netted against each other.
9. This is forward paper research, not a historical backtest or profitability claim.
10. State-branch write conflicts must be reconciled from the latest remote state; never force-push.
11. Inverse-volatility shadows use the same 30 synchronized completed UTC daily close-to-close return observations for both selected legs; the current incomplete daily candle is excluded.
12. Long weight = short-leg volatility / (long-leg volatility + short-leg volatility); short weight = 1 - long weight. Equal-exposure pair returns = long return - short return. Inverse-volatility pair returns = 2 × (long weight × long return - short weight × short return).
13. The leverage multiplier is max(1, equal-exposure pair volatility / inverse-volatility pair volatility). Total gross target = baseline 2× NAV gross exposure × multiplier, capped at 5× NAV and the selected contracts' leverage limits. The multiplier never reduces exposure below baseline; it only increases exposure when inverse-volatility weighting lowers estimated pair volatility.
14. With fewer than 30 synchronized paired returns, shadows use 50/50 weights and baseline 2× gross exposure. This fallback does not use historical portfolio NAV volatility.
15. Inverse-volatility shadows are independent forward paper accounts. Their first equity point is their first successful shadow execution; they are not backtested or retroactively spliced into baseline history.
16. The independent 25% drawdown stop remains active regardless of the leverage overlay. This is a backward-looking paper-sizing rule, not a guarantee of future risk equality.
