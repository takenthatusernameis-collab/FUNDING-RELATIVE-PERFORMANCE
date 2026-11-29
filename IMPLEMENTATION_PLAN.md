# Implementation plan

- [x] Initialize independent repository and freeze direct/inverse funding-extreme hypotheses.
- [x] Port tested MEXC public API, depth execution, lot sizing, Decimal portfolio accounting, funding cashflow and performance components.
- [x] Implement separate 100 USDT direct and inverse paper accounts.
- [x] Implement full eligible-universe funding ranking with strict positive/negative sign requirements, deterministic ties and distinct instruments.
- [x] Implement five-minute snapshots, daily selection watermark, settlement history processing and fail-closed data gates.
- [x] Add unit tests for funding ranking, negative extreme semantics, ties, missing signs and funding cashflow.
- [x] Add inverse-volatility shadow accounts for both baseline directions with causal 30-day realized volatility and unchanged gross exposure.\n- [x] Add independent funding settlement, fee, position, risk and equity histories for both shadows.\n- [x] Add inverse-volatility sizing, UTC candle exclusion and v1-to-v2 state migration tests.\n- [x] Publish four equity curves and four-account comparison status.\n- [ ] Verify hosted CI, shadow daily-candle retrieval, actual shadow fills, funding settlements and restart recovery.
- [ ] Complete stress test of state-branch push races and emergency flattening.

Code presence is not evidence of live API reachability or successful simulated fills. Forward-paper performance remains unproven until hosted runs publish verified evidence.
