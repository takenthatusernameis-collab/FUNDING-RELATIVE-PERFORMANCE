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
