# Operating model

- Venue: public MEXC Futures API only.
- Universe: every active cross-margin USDT-quoted and USDT-settled perpetual returned by contract details; full-universe ticker coverage must be at least 98% before a cycle proceeds.
- Signal: maximum strictly positive current funding rate and minimum strictly negative current funding rate. Current rates are selection signals, not booked P&L.
- Direct account: long max-positive, short most-negative.
- Inverse account: long most-negative, short max-positive.
- Initial capital: 100 USDT each; approximately 1x NAV notional per leg at 2x leverage; independent lot rounding.
- Decision: one daily UTC decision per account generation. Monitoring: five-minute marks and confirmed settlement reconciliation.
- Settlement: funding history record plus a stored mark at/before settlement within five minutes. Unresolved settlement blocks progress; duplicate keys are ignored.
- Risk: 25% daily peak-to-trough drawdown latch; halted accounts do not restart automatically.
- Persistence: market snapshots on market-data; accounts and cycle events on state; source on main.
- No private endpoints, exchange credentials, wallet access, testnet or live orders.

- Shadow accounts: direct inverse-volatility and inverse inverse-volatility, one per baseline direction.
- Volatility estimator: sample standard deviation of 30 completed daily close-to-close returns in UTC; excludes the current incomplete day.
- Sizing: normalized inverse-volatility weights; the lower-volatility leg receives the larger share. Once 30 matched completed daily portfolio returns exist, shadow gross leverage scales by baseline portfolio volatility / shadow portfolio volatility to target equal realized risk. It can de-lever if the shadow is riskier, is bounded between 0.5× and 5× NAV gross and respects both contract leverage caps. Until the history gate is met, it remains at baseline gross exposure (normally 2× NAV).
- Shadow execution uses the same decision timestamp, selected instruments, direction, public order-book depth checks, fees, funding settlement processing and independent risk limits as its matched baseline.
- Volatility/history or shadow execution failures are isolated to the affected shadow; baseline funding accounts continue unchanged. No equal-weight fallback is silently substituted.
- Shadow accounts start from their first successful inverse-volatility execution; existing baseline history is not synthetically reconstructed.
