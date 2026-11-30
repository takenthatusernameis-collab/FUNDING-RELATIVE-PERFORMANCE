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
- Baseline accounts use approximately 1× NAV notional per leg (2× NAV total gross exposure). Each shadow preserves its baseline's exact selected instruments, sides and rebalance timestamps. Using the same 30 synchronized completed UTC daily returns for both legs, it sets long weight to short-leg volatility / (long-leg volatility + short-leg volatility), and short weight to the residual. Equal-exposure pair returns are long return − short return; inverse-vol pair returns are 2 × (long weight × long return − short weight × short return). Its upward-only leverage multiplier is max(1, equal-exposure pair volatility / inverse-vol pair volatility). Total gross exposure is 2× NAV × multiplier, capped at 5× NAV and by both contract limits. With fewer than 30 paired returns, it falls back to 50/50 weights and baseline 2× gross exposure. Contract lots are rounded down.
- MEXC public Futures data only. Current funding estimates select the pair; actual historical settlement records and a timestamp-matched mark determine confirmed funding cashflows.
- Public order-book depth, taker fees and bounded simulated shortfall are used for fills. Incomplete fills block the whole paired rebalance; no one-sided entry is accepted.
- Full-universe selection once per UTC day; five-minute monitoring for marks and settled funding. Rebalances are retried only while a valid daily decision has not completed.
- Confirmed funding is processed once. If a valid mark at or before settlement is unavailable within the configured five-minute tolerance, the settlement remains unresolved and the watermark does not leapfrog it.
- A 25% intraday peak-to-trough drawdown latch applies independently to all four accounts and requires both legs to be flattened when executable. A halted account does not automatically restart.
- Immutable per-run event snapshots and recoverable account state are committed to the dedicated `state` branch; public market snapshots and universe metadata are committed to `market-data`.
- **Paper only:** no exchange credentials, private endpoints, testnet, wallet access or live orders.

## Inverse-volatility shadow methodology

The shadows reuse their baseline's exact selected pair and position directions. The same 30 synchronized completed UTC daily close-to-close returns are used for both legs; the current incomplete UTC daily candle is excluded. If the leg volatilities are σL and σS, the long weight is σS/(σL+σS), and the short weight is 1−long weight. Equal-exposure pair returns are rL−rS. Inverse-volatility pair returns are 2×(wL×rL−wS×rS). The leverage multiplier is max(1, SD(equal-exposure pair returns)/SD(inverse-volatility pair returns)); total gross exposure is baseline 2× NAV multiplied by this factor. It only scales upward, capped at 5× NAV and the selected contracts' leverage limits. With fewer than 30 paired returns, it falls back to 50/50 weights and baseline gross exposure. Shadow curves start at their first verified inverse-volatility execution and are not backfilled.

## Evidence policy

This is a forward paper experiment, not a backtest. The current funding-rate field is a selection signal, not a settled cashflow. Funding P&L is booked only from confirmed settlement history with a suitable settlement mark. Performance metrics remain unavailable where the sample is too short. Missing or degraded data is visible in the cycle report and never replaced with fabricated NAV.

See [TRADE_HISTORY.md](TRADE_HISTORY.md) for the reconstructed trade-by-trade and confirmed funding ledger, alongside [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [OPERATING_MODEL.md](OPERATING_MODEL.md), [ASSUMPTIONS.md](ASSUMPTIONS.md) and [RUNBOOK.md](RUNBOOK.md).