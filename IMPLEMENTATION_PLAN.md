# Implementation plan

- [x] Initialize independent repository and freeze direct/inverse funding-extreme hypotheses.
- [x] Port tested MEXC public API, depth execution, lot sizing, Decimal portfolio accounting, funding cashflow and performance components.
- [x] Implement separate 100 USDT direct and inverse paper accounts.
- [x] Implement full eligible-universe funding ranking with strict positive/negative sign requirements, deterministic ties and distinct instruments.
- [x] Implement five-minute snapshots, daily selection watermark, settlement history processing and fail-closed data gates.
- [x] Add unit tests for funding ranking, negative extreme semantics, ties, missing signs and funding cashflow.
- [x] Add independent inverse-volatility shadow accounts for both baseline directions.
- [x] Port the Trend-Quality alternative path's paired-return inverse-volatility weights and upward-only volatility-matching leverage multiplier.
- [x] Use 30 synchronized completed daily returns, with 50/50 weights and baseline gross exposure when history is insufficient.
- [x] Add independent funding settlement, fee, position, risk and equity histories for both shadows.
- [x] Publish four equity curves and a four-account comparison status with the sizing and leverage diagnostics.
- [x] Verify hosted CI for the paired-return formula and Decimal assertions.
- [ ] Verify hosted daily-candle retrieval, actual shadow fills, funding settlements and restart recovery.
- [ ] Complete stress test of state-branch push races and emergency flattening.

Code presence is not evidence of live API reachability or successful simulated fills. Forward-paper performance remains unproven until hosted runs publish verified evidence.
