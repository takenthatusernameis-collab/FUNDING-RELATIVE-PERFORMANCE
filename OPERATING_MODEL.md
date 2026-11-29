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
