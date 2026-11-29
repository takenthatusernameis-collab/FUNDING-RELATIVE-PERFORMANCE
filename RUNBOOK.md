# Runbook

1. GitHub Actions runs every five minutes and at 00:01 UTC.
2. Inspect the latest funding-paper-cycle.yml run and its funding-relative-performance artifact.
3. Confirm ticker coverage, positive/negative candidate counts, both selected instruments, both account NAVs, and unresolved funding count.
4. A failed data gate means no new decision. Do not manually inject a price, rate, or settlement mark.
5. If a state push conflicts, fetch the newest state branch, reconcile event/account state, and retry with a fast-forward push only.
6. A halted account stays halted pending explicit research review; no automatic restart.
7. Confirm no live exchange endpoints or secrets have been added. This repository is paper-only.
