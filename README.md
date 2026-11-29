# Funding Relative Performance — four paper equity paths

Independent MEXC Futures public-data research and forward paper simulation. The repository compares two strictly opposite funding-direction hypotheses, each with a baseline equal-notional portfolio and an independent inverse-volatility shadow portfolio.

## The two hypotheses

At each daily decision, rank every eligible USDT-quoted and USDT-settled active cross-margin perpetual by its current, valid funding rate.

| Account | Long | Short |
|---|---|---|
| **Direct funding extremes** | Highest positive funding rate | Most negative funding rate |
| **Inverse funding extremes** | Most negative funding rate | Highest positive funding rate |

“Highest negative” is defined unambiguously as the **most negative numeric value** (the minimum rate). Ties are broken by symbol in lexical order. The selected instruments must be distinct. No positive rate, no negative rate, stale data, incomplete universe coverage or unavailable execution means no new pair is opened; the system never silently substitutes a different signal.

The names describe the requested position directions, not an expectation of profit. Under standard funding convention, positive rates transfer cash from longs to shorts, while negative rates transfer cash from shorts to longs. Therefore, the direct path is deliberately positioned against the usual funding transfer and the inverse path is deliberately positioned with it.

## Paper-account design

- Four independent **100 USDT** virtual accounts: direct and inverse funding extremes, plus one inverse-volatility shadow for each. Each has separate balances, positions, funding watermarks, equity curves and risk state.
- Baseline accounts use approximately 1× NAV notional per leg (50% NAV margin at 2× leverage). Each shadow uses the same selected instruments, sides and rebalance timestamps, allocating inverse-volatility weights by each leg’s trailing 30-day realized volatility. After 30 matched completed daily portfolio returns exist, its gross leverage scales by the baseline/shadow realized portfolio-volatility ratio to target the same risk as its equal-notional baseline; gross leverage is bounded between 0.5× and 5× NAV and by both contract leverage limits. It can also de-lever if the shadow is riskier. Until then, it stays at baseline gross exposure (normally 2× NAV). Contract lots are rounded down.
- MEXC public Futures data only. Current funding estimates select the pair; actual historical settlement records and a timestamp-matched mark determine confirmed funding cashflows.
- Public order-book depth, taker fees and bounded simulated shortfall are used for fills. Incomplete fills block the whole paired rebalance; no one-sided entry is accepted.
- Full-universe selection once per UTC day; five-minute monitoring for marks and settled funding. Rebalances are retried only while a valid daily decision has not completed.
- Confirmed funding is processed once. If a valid mark at or before settlement is unavailable within the configured five-minute tolerance, the settlement remains unresolved and the watermark does not leapfrog it.
- A 25% intraday peak-to-trough drawdown latch applies independently to all four accounts and requires both legs to be flattened when executable. A halted account does not automatically restart.
- Immutable per-run event snapshots and recoverable account state are committed to the dedicated `state` branch; public market snapshots and universe metadata are committed to `market-data`.
- **Paper only:** no exchange credentials, private endpoints, testnet, wallet access or live orders.

## Inverse-volatility shadow methodology\n\nFor each selected instrument, the shadow estimates sample standard deviation from the last 30 completed UTC daily close-to-close returns. The unfinished current UTC daily candle is excluded. Let the two estimated volatilities be σL and σS; the long and short weights are (1/σL)/(1/σL + 1/σS) and (1/σS)/(1/σL + 1/σS). The weights sum to one, and gross leverage begins at 2× NAV and, after 30 matched completed daily portfolio returns, scales by the matched baseline-to-shadow portfolio-volatility ratio (capped at 5× NAV and contract limits) to target baseline risk. Inadequate matched portfolio history or invalid risk estimates retain baseline gross exposure; they do not block shadow execution or change the baseline account. Shadow curves start at their first verified inverse-volatility execution and are not backfilled.\n\n## Evidence policy

This is a forward paper experiment, not a backtest. The current funding-rate field is a selection signal, not a settled cashflow. Funding P&L is booked only from confirmed settlement history with a suitable settlement mark. Performance metrics remain unavailable where the sample is too short. Missing or degraded data is visible in the cycle report and never replaced with fabricated NAV.

See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [OPERATING_MODEL.md](OPERATING_MODEL.md), [ASSUMPTIONS.md](ASSUMPTIONS.md) and [RUNBOOK.md](RUNBOOK.md).