# Funding Relative Performance — dual paper equity paths

Independent MEXC Futures public-data research and forward paper simulation. The repository compares two strictly opposite, independently accounted portfolios built from the same full eligible contract universe.

## The two hypotheses

At each daily decision, rank every eligible USDT-quoted and USDT-settled active cross-margin perpetual by its current, valid funding rate.

| Account | Long | Short |
|---|---|---|
| **Direct funding extremes** | Highest positive funding rate | Most negative funding rate |
| **Inverse funding extremes** | Most negative funding rate | Highest positive funding rate |

“Highest negative” is defined unambiguously as the **most negative numeric value** (the minimum rate). Ties are broken by symbol in lexical order. The selected instruments must be distinct. No positive rate, no negative rate, stale data, incomplete universe coverage or unavailable execution means no new pair is opened; the system never silently substitutes a different signal.

The names describe the requested position directions, not an expectation of profit. Under standard funding convention, positive rates transfer cash from longs to shorts, while negative rates transfer cash from shorts to longs. Therefore, the direct path is deliberately positioned against the usual funding transfer and the inverse path is deliberately positioned with it.

## Paper-account design

- Two independent **100 USDT** virtual accounts with separate balances, positions, event histories, funding watermarks, equity curves and risk state.
- Same selected two instruments and decision timestamp; each account holds one long and one short, with approximately 1× NAV notional per leg (50% NAV margin at 2× leverage), rounded down to venue lot increments.
- MEXC public Futures data only. Current funding estimates select the pair; actual historical settlement records and a timestamp-matched mark determine confirmed funding cashflows.
- Public order-book depth, taker fees and bounded simulated shortfall are used for fills. Incomplete fills block the whole paired rebalance; no one-sided entry is accepted.
- Full-universe selection once per UTC day; five-minute monitoring for marks and settled funding. Rebalances are retried only while a valid daily decision has not completed.
- Confirmed funding is processed once. If a valid mark at or before settlement is unavailable within the configured five-minute tolerance, the settlement remains unresolved and the watermark does not leapfrog it.
- A 25% intraday peak-to-trough drawdown latch halts an account and requires both legs to be flattened when executable. A halted account does not automatically restart.
- Immutable hash-chained run events and recoverable account snapshots are committed to the dedicated `state` branch; public market snapshots and universe metadata are committed to `market-data`.
- **Paper only:** no exchange credentials, private endpoints, testnet, wallet access or live orders.

## Evidence policy

This is a forward paper experiment, not a backtest. The current funding-rate field is a selection signal, not a settled cashflow. Funding P&L is booked only from confirmed settlement history with a suitable settlement mark. Performance metrics remain unavailable where the sample is too short. Missing or degraded data is visible in the cycle report and never replaced with fabricated NAV.

See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [OPERATING_MODEL.md](OPERATING_MODEL.md), [ASSUMPTIONS.md](ASSUMPTIONS.md) and [RUNBOOK.md](RUNBOOK.md).