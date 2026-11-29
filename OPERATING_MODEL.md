# Operating model

- Venue: public MEXC Futures API only.
- Universe: every active cross-margin USDT-quoted and USDT-settled perpetual returned by contract details; full-universe ticker coverage must be at least 98% before a cycle proceeds.
- Signal: maximum strictly positive current funding rate and minimum strictly negative current funding rate. Current rates are selection signals, not booked P&L.
- Direct account: long max-positive, short most-negative.
- Inverse account: long most-negative, short max-positive.
- Initial capital: 100 USDT each; baseline accounts target approximately 1× NAV notional per leg (2× NAV total gross); independent lot rounding.
- Decision: one daily UTC decision per account generation. Monitoring: five-minute marks and confirmed settlement reconciliation.
- Settlement: funding history record plus a stored mark at/before settlement within five minutes. Unresolved settlement blocks progress; duplicate keys are ignored.
- Risk: 25% daily peak-to-trough drawdown latch; halted accounts do not restart automatically.
- Persistence: market snapshots on market-data; accounts and cycle events on state; source on main.
- No private endpoints, exchange credentials, wallet access, testnet or live orders.

## Inverse-volatility shadow paths

- Shadow accounts: direct inverse-volatility and inverse inverse-volatility, one per baseline direction. Each preserves the exact selected instruments, sides and rebalance timestamps of its baseline.
- Volatility estimator: sample standard deviation from the same 30 synchronized completed UTC daily close-to-close return observations for both selected legs; excludes the current incomplete UTC day.
- Long weight = short-leg volatility / (long-leg volatility + short-leg volatility); short weight = 1 - long weight.
- Equal-exposure pair returns = long return - short return. Inverse-volatility pair returns = 2 × (long weight × long return - short weight × short return).
- The leverage multiplier is max(1, equal-exposure pair volatility / inverse-volatility pair volatility). Total gross exposure = baseline 2× NAV × multiplier. It only scales upward, capped at 5× NAV and both selected contracts' leverage limits; it does not de-lever below baseline.
- With fewer than 30 synchronized paired returns, the shadow uses 50/50 weights and baseline 2× gross exposure. This fallback does not use NAV-curve volatility and does not change the baseline account.
- Shadow execution uses the same decision timestamp, selected instruments, direction, public order-book depth checks, fees, funding settlement processing and independent risk limits as its matched baseline.
- Invalid market-history or shadow execution failures are isolated to the affected shadow; baseline funding accounts continue unchanged.
- Shadow accounts start from their first successful inverse-volatility execution; existing baseline history is not synthetically reconstructed.
