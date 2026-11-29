# Assumptions and limitations

1. Funding rates are exchange-published instantaneous/current estimates; actual cashflows are taken from settled funding history.
2. The funding convention is long pays positive funding and receives negative funding; short receives positive and pays negative.
3. The selection is cross-sectional across active eligible contracts, not asset-category filtered.
4. A 98% ticker coverage gate is an operational minimum; incomplete per-contract ticker rows are excluded and reported. Universe metadata is refreshed every cycle.
5. MEXC public ticker snapshots may be delayed or incomplete; five-minute monitoring is sampled, not continuous.
6. Simulated fills use visible order-book depth and published taker fees; they do not guarantee achievable live execution.
7. Funding settlement marks are nearest stored marks at or before settlement, no older than five minutes. Missing marks are unresolved, not estimated.
8. The two paths are independent accounts with equal starting capital and matched sizing/cost assumptions. They are not netted against each other.
9. This is forward paper research, not a historical backtest or profitability claim.
10. State-branch write conflicts must be reconciled from the latest remote state; never force-push.
11. The inverse-volatility shadows use the sample standard deviation of 30 completed UTC daily close-to-close returns; the current incomplete daily candle is excluded.
12. The two inverse-volatility target weights are normalized reciprocals of the two leg volatilities. Once 30 matched completed daily portfolio returns exist, gross leverage is scaled by baseline portfolio volatility divided by shadow portfolio volatility, bounded between 0.5× and 5× NAV and by both contract limits. Before the sample gate, gross exposure stays at baseline level (normally 2× NAV).
13. Inverse-volatility shadows are independent forward paper accounts. Their first equity point is their first successful shadow execution; they are not backtested or retroactively spliced into the baseline history.
14. If volatility history is insufficient/invalid or simulated execution fails, the affected shadow remains flat for that decision. The baseline account is not blocked and no equal-notional fallback is substituted.
\n15. Risk matching is a backward-looking paper-sizing rule, not a guarantee of future risk equality. The independent 25% drawdown stop remains active; leverage is not increased without 30 matched completed daily returns. If the shadow risk is higher than baseline, exposure may be reduced, subject to a 0.5× gross floor.