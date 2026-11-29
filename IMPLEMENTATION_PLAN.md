# Implementation plan

- [x] Initialize independent repository and freeze direct/inverse funding-extreme hypotheses.
- [x] Port tested MEXC public API, depth execution, lot sizing, Decimal portfolio accounting, funding cashflow and performance components.
- [x] Implement separate 100 USDT direct and inverse paper accounts.
- [x] Implement full eligible-universe funding ranking with strict positive/negative sign requirements, deterministic ties and distinct instruments.
- [x] Implement five-minute snapshots, daily selection watermark, settlement history processing and fail-closed data gates.
- [x] Add unit tests for funding ranking, negative extreme semantics, ties, missing signs and funding cashflow.
- [ ] Verify hosted CI, first public universe coverage, actual paper entries, settlement marks and restart recovery.
- [ ] Complete stress test of state-branch push races and emergency flattening.

Code presence is not evidence of live API reachability or successful simulated fills. Forward-paper performance remains unproven until hosted runs publish verified evidence.
