# Runbook

1. GitHub Actions runs every five minutes and at 00:01 UTC.
2. Inspect the latest funding-paper-cycle.yml run and its funding-relative-performance artifact.
3. Confirm ticker coverage, positive/negative candidate counts, both selected instruments, both account NAVs, and unresolved funding count.
4. A failed data gate means no new decision. Do not manually inject a price, rate, or settlement mark.
5. Paper-cycle executions share a non-cancelling concurrency group. State publication also fetches and rebases onto the latest `state` head, then retries a fast-forward push up to five times. A rebase conflict or exhausted retry fails closed; never force-push or overwrite the state branch. Main-branch status publication is skipped unless the cycle and state persistence succeed.
6. A halted account stays halted pending explicit research review; no automatic restart.
7. Confirm no live exchange endpoints or secrets have been added. This repository is paper-only.


## Settlement-mark evidence and recovery

- The primary settlement mark remains the latest persisted per-contract ticker fair-price observation at or before the confirmed settlement timestamp, provided it is no more than five minutes old.
- Snapshot files are partitioned by each contract's own exchange timestamp. A universe-wide maximum timestamp must never be assigned to every ticker; doing so can make stale marks appear fresh and can put observations in the wrong hourly file.
- When no qualifying stored snapshot exists, the paper cycle requests MEXC's public historical fair-price candle endpoint using one-minute candles. The candle close is timestamped at the end of its one-minute window and is eligible only when that close timestamp is at or before settlement and within the same five-minute maximum age.
- Only fair-price candles are valid fallback evidence. Last-traded-price candles, index-price candles, interpolated values, future observations, and estimates are prohibited.
- Every booked funding-ledger event records the selected mark timestamp and evidence source. A missing, malformed, non-positive, stale, or future mark still aborts settlement processing; funding is never booked without confirmed funding history and a qualifying mark.
- Settlement IDs remain idempotent through the existing per-account processed-settlement ledger. Historical recovery does not bypass or weaken that ledger.


## Trade-history report

- Each workflow cycle persists its immutable execution and settlement evidence as a per-run JSON report on the `state` branch.
- The workflow rebuilds `TRADE_HISTORY.md` and `TRADE_HISTORY.json` from those source reports and reconciles closed-trade P&L and confirmed funding against the current account state.
- Entry details come from the recorded opening event and contemporaneous position snapshot; exit details come from the recorded close event; funding cashflows retain settlement mark timestamp and source.
- Identical repeated cycle snapshots are deduplicated. Unmatched close/funding events and accounting mismatches are surfaced as data-quality exceptions; no missing price, timestamp, or P&L is fabricated.
- The derived report is published on `main`; the immutable source cycle reports on `state` remain the audit trail.
