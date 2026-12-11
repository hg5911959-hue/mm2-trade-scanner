# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-12 00:50 UTC  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Main:** `f879d4cc14990ad76f3fef1ca7d5e08aef0e9deb`  
**State:** PRs #358–#370 merged. PR #370 was documentation-only and its exact-head CI passed (full isolated suite twice, Ruff checks, undefined/unused guard, mypy, and dashboard JavaScript). Main post-merge CI #48901003512 is still running. Chroma refresh #48900612786 and dependent scanner chain #48900583716 are still in progress; do not call them successful until completed. Latest completed live scan remains #48899199668 (16/16 cycles, two immediate Cash alerts, state persistence passed, zero live RBLXValue calls). The RBLXValue workflow is enabled but no scheduled event appeared after 04:32 UTC on Dec 11; keep #327 open.

## Non-regression rules

- Cash pricing is Chroma.gg Price (7d) only.
- At least 3 completed sales and at least $2 conservative cash profit; no extra margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing/unverified fails closed. Do not filter the give side.
- Cash scanning performs zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue hard cap 60 requests per rolling 24h; normal collection cap 30; 30 reserved. At 23:44 UTC the persistent ledger contained 36 timestamps total, 24 inside the rolling 24h window. Four baseline calls would raise usage to 28/30 (about 93%), triggering the 90% warning. Never reset the ledger.
- Never guess missing, expired, unsupported, unmapped, or insufficiently sampled prices. Only the exact 222-item ROBASE catalogue is eligible (214 weapons + 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve all five uncertain Telegram deliveries and context records. Never clear or blind-resend.
- Preserve exact item identity, quantity, dedupe, pagination, and failed-scan state safeguards.

## Merged changes

- PR #358: Pet/weapon slug collision hardening.
- PR #360: failure-only checkpoint persistence.
- PR #361: durable last-delivered fingerprint and cash-profit baseline; values-only duplicate alerts suppressed; material changes can requalify.
- PR #362: real-Git integration tests for failure-only persistence.
- PR #363: 30-request normal RBLXValue budget with 60 hard cap and 30 reserve.
- PR #364: canonical project resume checkpoint.
- PR #365: pure 80/90/100% warning policy for the 30-request normal budget.
- PR #366: refreshed production checkpoint.
- PR #367: secret-isolated Telegram warning delivery with durable pending/sent state and no-blind-resend handling.
- PR #369: canonical production checkpoint refreshed; documentation-only, CI green, merged as `eaf4989299b915965897112e2fa56feff94528df`.
- PR #367 exact-head CI: 1,159 tests passed twice; Ruff/F and mypy passed.
- Main post-PR #367 CI #48875927215: all checks completed successfully, including the full isolated suite twice, Ruff correctness checks, and mypy.

## Current data

- Chroma snapshot fetched 2026-12-11 20:40:12 UTC; all 222/222 pages passed freshness validation. Refresh #48874522651 completed successfully and published the dedicated snapshot.
- Identity crosswalk resolves 214/214 weapons; 8 non-weapons excluded. Of 214 weapons, 190 have a positive Chroma 7D price, 186 meet the 3-sale minimum, 24 have no usable 7D price, and 4 have a positive price but fewer than 3 sales. The 28 ineligible weapons remain fail-closed.
- RBLXValue offline snapshot fetched 19:41:07 UTC: 214 Supreme values, 212 Stability values, 214 exact identities.
- Cash scanner live RBLXValue requests: zero, confirmed again in run #48899199668 (`requests_this_run=0`).
- API rolling ledger on `robase-daily-history`: 36 stored timestamps; 24 remain in the rolling 24h window at 23:44 UTC. No reset. Latest ledger update is 19:41:06 UTC.
- RBLXValue workflow cron is `30 11,23 * * *`. As of 23:45 UTC, no scheduled run for 11:30 or 23:30 UTC was visible; latest scheduled RBLXValue run was 04:32:51 UTC. `data/rblxvalue_budget_warning.json` is not yet present, so no durable warning delivery is verified. Do not manually dispatch or reset the ledger merely to force a warning; next scheduled slot is 11:30 UTC on 2026-12-12.

## Verified production runs

- [48867291702](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48867291702): one qualified Cash alert accepted; profit $3.38; first-seen-to-alert 30.54s; feed-refresh-to-alert 92.88s.
- [48869075477](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48869075477): 16/16 cycles; complete pagination + bounded lookahead; 0 raw duplicates; 214/214 identity; pending backlog 0; no new Cash opportunity; five uncertain sends preserved; state persisted.
- [48872794074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48872794074): full chain success; 16 cycles; up to 12 pages / 240 posts; zero raw duplicates; 214/214 identity; one Cash alert accepted for $5.47; first-seen-to-alert 0.77s; feed-refresh-to-alert 43.62s; duplicate suppressed next cycle; five uncertain historical deliveries preserved; state persisted at 20:57:45.625 UTC; zero live RBLXValue requests.
- [48875927190](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48875927190): post-PR #367 production chain completed successfully. Chroma refresh dependency, 16/16 scan cycles, and durable state persistence all passed. One immediate Cash alert was accepted by Telegram (`message_id=13160`) with $2.08 conservative profit; scanner first-seen-to-alert 0.75s and feed-refresh-to-alert 9.27s. Pagination completed across 29–30 pages (580–600 posts) with zero raw duplicates; identity map 214/214; eight non-weapons excluded; pending backlog 0; five uncertain deliveries remained quarantined; Cash scanner made zero live RBLXValue requests. State branch persistence and successful-scan timestamp verification passed.

## Post-merge verification — 2026-12-12 00:50 UTC

- PR #370 merged as `f879d4cc14990ad76f3fef1ca7d5e08aef0e9deb`; exact-head CI #48900689332 passed all checks.
- Main push CI #48901003512 is still in progress. The manual Chroma refresh #48900612786 is still processing its 222-page refresh, and scanner chain #48900583716 is waiting for the fresh published snapshot. No conclusion is claimed yet.
- RBLXValue workflow is active with cron `30 11,23 * * *`; latest scheduled event remains #48714049687 at 04:32:51 UTC Dec 11. No 11:30 or 23:30 scheduled run appeared. Persistent ledger remains 36 total timestamps / 24 in rolling 24h, last updated 19:41:06 UTC. Warning-state file remains absent; no manual API dispatch or reset was performed.

## Latest live verification — 2026-12-11 23:45 UTC

- [48899199668](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48899199668): manual scanner run. Fresh Chroma prerequisite, scan job, and state-persistence job succeeded. The scan completed 16/16 cycles; final pagination reached 31 pages / 620 posts with the seen boundary and one bounded lookahead page; raw duplicates 0; identity map 214/214; eight non-weapons excluded; pending backlog 0; five uncertain Telegram deliveries remained quarantined; watch index about 6,041 with oldest age about 23.66h. Two immediate Cash alerts were sent with conservative profits $6.03 and $8.82; feed-refresh-to-alert was 38.56s and 25.69s. Their persisted first-seen timestamps were several days old, so first-seen-to-alert is not a fresh-feed latency measure. Cash scanner live RBLXValue requests: zero. State-persistence job passed; ten-minute continuation was still in progress at 23:44:50 UTC.

## Remaining gates

1. **#245 feed coverage:** continue live audits across cursor boundaries, outages, backlog growth, and 24h watch expiry. Internal accounting is strong but does not prove an external zero-miss guarantee. Latest scan's watch index was about 6,041 entries with oldest age near 23.66h; keep auditing rotating direct rechecks.
2. **#326 failed-scan persistence:** implementation and isolated Git integration tests are merged; wait for a naturally failed production scan. Do not induce failure.
3. **#327 API warning:** PRs #365/#367 merged; scheduled collection is not yet verified. As of 23:45 UTC, no 11:30 or 23:30 UTC scheduled RBLXValue run appeared after the 04:32 UTC scheduled run. Ledger is 24/30 in-window; the warning-state file is absent. Recheck the next 11:30 UTC run on 2026-12-12 for <=30 routine requests, a correctly bucketed single warning at most, persisted pending/sent state, restart throttling, and the 30-request reserve. Do not reset or manually spend the ledger to force a test; ambiguous deliveries stay quarantined.
4. **#328 fallback scheduler:** still open; no external service deployment without free-tier verification and explicit approval.
5. Confirm the RBLXValue scheduled workflow resumes at 11:30 UTC on 2026-12-12. Confirm request-budget persistence and notifier behavior before considering #327 complete; never reset timestamps.
