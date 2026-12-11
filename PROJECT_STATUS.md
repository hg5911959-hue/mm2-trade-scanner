# Release checkpoint — 2026-12-11 22:00 UTC

**Release state: CORE SCANNER PRODUCTION-VERIFIED ACROSS RECENT RUNS; LIVE ALERT LATENCY IMPROVED; OPERATIONAL COMPLETENESS GATES REMAIN.** This checkpoint supersedes older status notes below.

## Repository and merged changes

- Repository: `hg5911959-hue/mm2-trade-scanner`.
- Current main: `d4233dff4d4e176b4fad6b69fff756221c6ee000` (PR #365 merge).
- PR #358: authoritative Pet/weapon identity collision hardening.
- PR #360: failure-only checkpoint persistence; full-state validation remains success-only.
- PR #361: persist last-delivered content fingerprint and cash-profit baseline; suppress values-only duplicate alerts; allow material item/quantity changes; preserve uncertain-delivery quarantine.
- PR #362: end-to-end Git integration tests for failed-scan checkpoint persistence.
- PR #363: normal RBLXValue collector cap 30 per rolling 24h; hard ceiling 60, preserving 30 requests. Workflow-only budget edits do not trigger immediate collection.
- PR #364: merged canonical `MM2PROJECT_STATUS.md` resume checkpoint and refreshed `PROJECT_STATUS.md`.
- PR #365: merged pure RBLXValue budget-warning policy aligned to the 30-request normal cap. It warns at 24/30, 27/30, and 30/30, distinguishes reserved capacity, and caps legacy over-limit usage at the 100% warning bucket. It performs no I/O or API calls.
- PR #365 exact-head CI: 1,146 tests passed twice; repository Ruff/F and mypy passed.
- Main post-PR #365 scanner CI run [48874490383](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48874490383) was still running at this checkpoint; verify its final result before declaring main CI complete.

## Production rules (do not regress)

- Cash price source: Chroma.gg Price (7d) only.
- Minimum 3 completed sales and minimum $2 conservative cash profit; no additional percentage-margin gate.
- Same exact offer and quantities must pass the Supreme non-loss gate: received Supreme total >= given total. Supreme comes only from RBLXValue `value_source_b`; no blended or alternate source.
- Received-side Stability must meet the configured approved-label floor; missing/unverified Stability fails closed. Give-side Stability is not filtered.
- Cash scanning makes zero live RBLXValue API requests; it uses the daily offline snapshot.
- Qualified Cash alerts are sent immediately and individually; no ranking hold or digest delay.
- Unknown, expired, unmapped, unsupported, or insufficiently sampled prices are never guessed. Only the 222-item ROBASE-supported catalogue is eligible; 214 are weapons and 8 non-weapons are excluded.
- Preserve all five uncertain Telegram deliveries and context records; never clear or blind-resend them.

## Current Chroma.gg 7D snapshot

- Published snapshot on `robase-prices`: fetched `2026-12-11T20:40:12Z`; all 222/222 item pages independently passed the 900-second freshness gate.
- 222 catalogue rows comprise 214 weapons and 8 non-weapons; exact crosswalk resolves 214/214 weapons and excludes all 8 non-weapons.
- Among the 214 weapons, 190 have a positive Chroma.gg 7D price and 186 meet the minimum 3 completed sales.
- 24 weapons have no usable 7D price; 4 have a positive price but fewer than 3 completed sales. All 28 remain ineligible; no price is guessed.
- Across all 222 raw catalogue rows, 197 have a positive price and 25 have no price; these aggregate counts include non-weapons and must not be used as the weapon denominator.

## RBLXValue snapshot and API safety

- Latest offline snapshot observed: `2026-12-11T19:41:07Z`; 214/214 exact identities, 214 Supreme numeric values, 212 Stability values.
- Cash scanner live RBLXValue API requests: zero.
- Persistent rolling API ledger on `robase-daily-history`: 36 requests, all attributed to `RBLXValue Daily Weapon History`; hard ceiling 60. No ledger reset was performed.
- PR #363 is merged: normal cap 30, hard cap 60, 30 reserved. The current legacy 36-count window remains blocked until timestamps age out. At the next scheduled 23:30 UTC refresh, 24 requests are predicted to remain, leaving 6 normal-budget slots for the four baseline calls. Every retry attempt counts against the same cap.
- PR #365 provides the pure warning decision policy, but **Telegram delivery and durable warning-state wiring are not yet implemented**. Issue #327 remains open. Its thresholds are 24/30, 27/30, and 30/30, not 48/60.
- Do not manually dispatch the RBLXValue collector while the rolling count is >=30. Never reset the ledger to force a collection.

## Recent production runs

- [48867291702](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48867291702): completed 16 cycles; one genuinely qualified Cash opportunity was sent and accepted by Telegram. Conservative cash profit $3.38; scanner first-seen to alert 30.54s; feed refresh to alert 92.88s.
- [48869075477](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48869075477): completed 16/16 cycles; complete pagination with bounded lookahead; zero duplicate raw feed records; identity map 214/214; eight non-weapons excluded; pending backlog 0. No new Cash opportunity qualified. Five uncertain deliveries remained quarantined. Durable state persisted and verified.
- [48872794074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48872794074): completed successfully. Scanner phase completed 16 cycles; pagination reached seen boundary with one bounded lookahead page; up to 12 pages / 240 posts; zero raw duplicates; identity map 214/214; pending backlog 0. One new Cash opportunity qualified and Telegram accepted it (`message_id=13159`) with conservative cash profit **$5.47**. Scanner first-seen to confirmed Telegram acceptance: **0.77s**; feed refresh to alert: **43.62s**. The next cycle classified the listing `already_alerted` and did not resend. All five older uncertain deliveries remained quarantined. State persistence verified `last_successful_scan=2026-12-11T20:57:45.625315Z`; API safety artifact upload succeeded; Cash scan used zero live RBLXValue requests.
- The scheduler chain [48872794074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48872794074) completed successfully after its ten-minute continuation step.
- Post-PR #365 main scanner tests [48874490383](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48874490383) and post-merge production chain [48874502206](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48874502206) were in progress/queued at this checkpoint. A Chroma refresh [48874522651](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48874522651) was also active; verify the dependent production scan completes before treating the next cycle as verified.

## Durable state and delivery safeguards

- PR #360/#362 persist only the explicit allowlist of dedupe, Telegram uncertainty, seen, pending-recheck, first-seen, watch-window, and maintenance checkpoints after a failed scan.
- Failed scans cannot replace Chroma/RBLXValue snapshots, catalogue, metrics, failure counters, unmatched diagnostics, SQLite/CSV history, or `last_successful_scan`.
- Failure-only persistence refuses to seed a missing state branch, rejects invalid/nested/symlinked artifacts, uses non-force pushes, and verifies the remote checkpoint subset after push.
- Isolated end-to-end Git tests passed. Keep #326 open until a naturally failed production scan exercises the workflow path; do not deliberately break a live scan.

## Open operational gates

- **#245 — feed coverage and latency:** keep open. Repeated runs show complete cursor windows, seen-boundary reach, one bounded lookahead page, zero duplicate raw records, and 214/214 identity coverage. The latest alert shows 0.77s scanner first-seen-to-alert and 43.62s feed-refresh-to-alert. This does not prove an external feed never omits or reorders a post. Continue monitoring cursor boundaries, feed outages, backlog growth, and the 24-hour watch expiry window.
- **#326 — failed-scan persistence:** code and isolated integration tests are merged. Keep open until a naturally failed production scan verifies the failure-only workflow path.
- **#327 — 80% API budget warning:** pure policy is merged in PR #365; workflow notification and durable warning-state wiring remain open. Do not close until warning delivery, restart throttling, and uncertain Telegram delivery handling are tested.
- **#328 — independent fallback scheduler:** still open; review independently to avoid unsafe concurrency changes.
- **#332 — duplicate Cash re-alerts:** completed and closed after PR #361 and live idempotency verification.
- **#333 — dual-value gate:** superseded by the adopted received-side Stability policy.

## Resume sequence

1. Verify main post-PR #365 CI run #48874490383 completes green.
2. Verify the active Chroma refresh and dependent production scan (#48874522651 / #48874502206) complete and persist state.
3. Verify the next scheduled RBLXValue collection at 23:30 UTC respects the 30-request normal cap and preserves the 30-request reserve; never reset timestamps.
4. Implement #327 Telegram delivery and durable warning-state handling using the merged pure policy; keep the Cash scanner at zero live RBLXValue requests.
5. Keep #326 open until a natural failed scan validates failure-only persistence.
6. Continue #245's repeated feed coverage audit; do not claim a mathematical zero-miss guarantee.

---


---

# Release checkpoint — 2026-12-11 16:07 UTC

**Release state: RECEIVED-SIDE STABILITY GATE MERGED; POST-POLICY LIVE SCAN VERIFIED; DELIVERY REFACTOR MERGED; POST-REFACTOR MAIN VALIDATION RUNNING.** The refactor passed its pull-request checks, but its own post-merge production scan is not yet verified.

## Main branch and maintainability work

- PR #355 implementation merge commit: `b3afcdf8ee32de3f295d63d18a7a48adcda9cb0d`.
- PR #351: direct item-page fetch with Jina fallback.
- PR #352: scheduler retry/continuation after the retryable Chroma refresh failure path.
- PR #353: direct Jina engine 5xx retries followed by the default renderer; fail closed if both renderers fail.
- PR #354: received-item Stability floor merged and production-tested.
- PR #355: extracted the Telegram per-opportunity delivery state machine into `tools/scan_delivery.py`, leaving `scanner.py` as the compatibility entry point and composition root. Delivery dependencies are injected explicitly; the new module does not import the scanner or own global scanner state.
- `scan_once` was reduced by 64 lines; the extracted delivery module has focused unit tests and documented module boundaries in `docs/ARCHITECTURE.md`.
- PR #355 validation: 1,091 tests passed twice; repository-wide Ruff and F checks passed; stricter Ruff B/UP/SIM checks passed on the typed modules including `scan_delivery.py`; mypy passed on four source files including `scan_delivery.py`.

## Received-item Stability policy

- Every item in `receive_items` must have a verified RBLXValue Stability label in: `Rising`, `Overpaid for`, `Doing well`, `Improving`, or `Stable`.
- Missing, unknown, `Fluctuating`, `Receding`, `Underpaid for`, `Decreasing`, `Unsafe`, `Untradeable`, `Unstable`, and `Volatile` are rejected on the received side.
- No Stability quality filter is applied to `give_items`; weak or missing Stability there does not reject the offer.
- Missing or unknown received Stability fails closed. Do not infer it from Supreme, demand, or another source.

## Verified production evidence before the delivery refactor

- Chroma refresh run [48814245707](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48814245707) completed successfully: all 222 catalogue items validated and the published snapshot was fresh.
- Post-Stability production scan [48815187074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48815187074) completed successfully: 16/16 scan cycles succeeded; item identity mapping 214/214; 8 non-weapons excluded; direct owner profiles parsed for all eligible candidates; zero live RBLXValue API requests.
- In that scan, Chroma loaded 222/222 catalogue rows, 197 verified and 25 unverified; unverified prices remained ineligible. The feed produced no offers meeting all alert gates, so zero Telegram alerts were sent. This is not an indication of a Telegram delivery failure.
- The daily RBLXValue archive contained 214/214 Supreme numeric values and Stability for 212/214 weapons. The two missing Stability records remain ineligible when received; the give side is not Stability-filtered.
- Durable state persistence completed successfully in the separate persist-state job. The stored successful-scan timestamp was verified against the scan artifact; API safety ledger and diagnostics were uploaded.
- All 5 uncertain Telegram deliveries remain quarantined. Do not delete or resend them.

## Post-refactor validation in progress

- Main-branch scanner tests: [48821167230](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821167230) passed: 1,091 tests twice, Ruff and mypy successful.
- Main-branch Chroma pricing tests: [48821089337](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821089337).
- Production scheduler run triggered by the refactor merge: [48821089568](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821089568), queued behind the active Chroma refresh and previous scan chain.
- Chroma refresh [48820088392](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48820088392) and its dependent chain [48820035763](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48820035763) are still active; verify their completion before declaring the post-refactor scan complete.
- Dashboard publication: [48821089264](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821089264).
- Do not mark the refactor as production-verified until the post-merge scan completes, persists durable state, and passes its safety-ledger checks.

## Non-regression requirements and verification boundary

- Preserve fail-closed price handling, the 24-hour watch-window behavior, Telegram idempotency, the RBLXValue 60/day budget and 30-request reserve, and zero live RBLXValue requests in the Cash scanner.
- Preserve the distinction between uncertain Telegram outcomes (quarantine) and definite failures (clear guard and queue retry).
- Do not claim zero missed offers without an independent feed audit. Verified catalogue identity coverage and successful polling are not a mathematical no-miss guarantee.

---

# Release checkpoint — 2026-12-11 15:52 UTC

**Release state: RECEIVED-SIDE STABILITY GATE MERGED; MAIN TESTS AND CHROMA REFRESH PASSED; POST-MERGE LIVE SCAN RUNNING.** This checkpoint supersedes the older release state below. Do not call the release fully verified until the post-policy production scan and durable-state upload complete successfully.

## Main branch and merged fixes

- Main commit: `4e645fa0bc70936f91b29048d05809d0e3a2ba98`.
- PR #351 merged: direct ROBASE item-page fetch first, Jina Reader fallback, and full-catalogue regression coverage.
- PR #352 merged: scheduler continuation after the retryable Chroma-refresh failure path.
- PR #353 merged: retry direct Jina engine 5xx responses, then try Jina's default renderer; still fail closed if both renderers fail.
- PR #354 merged: enforce the received-item Stability floor across the dual Supreme + Chroma gate, cash evaluation, and legacy value evaluation.

## Received-item Stability policy

- Every item in `receive_items` must have a verified RBLXValue Stability label in: `Rising`, `Overpaid for`, `Doing well`, `Improving`, or `Stable`.
- Missing, unknown, `Fluctuating`, `Receding`, `Underpaid for`, `Decreasing`, `Unsafe`, `Untradeable`, `Unstable`, and `Volatile` are rejected on the received side.
- No Stability quality filter is applied to `give_items`; even a weak or missing Stability label there does not reject the offer.
- Missing or unknown received Stability fails closed. Do not infer it from Supreme, demand, or another source.

## Verification evidence

- Main-branch run [48815185855](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48815185855): 1,086 tests passed twice; repository-wide Ruff, F checks, stricter typed-module Ruff, and mypy passed.
- ROBASE pricing tests on the main merge also passed.
- Production Chroma snapshot published at `2026-12-11T15:42:06Z`: 222/222 exact catalogue items, 222 verified, zero page failures, 191 cash-eligible; all item pages passed the freshness validation. The refresh used the Jina Reader item-page fallback for 222 items.
- Production refresh run [48814245707](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48814245707) completed successfully.
- Production scan [48814245610](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48814245610), which ran before PR #354's Stability gate was deployed: 16/16 scan cycles succeeded; identity map 214/214; 8 non-weapons excluded; direct owner profiles parsed 51/51 in a high-volume cycle; zero live RBLXValue API requests; state and safety-ledger persistence completed. No offers qualified for Telegram in that run.
- The daily RBLXValue archive used by production had 214/214 Supreme numeric values and Stability for 212/214 weapons. The two missing Stability values must remain ineligible when received; the give side remains unrestricted. No live RBLXValue requests were made by the scanner.
- The post-policy production scan [48815187074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48815187074) is running on the merged main commit. Verify its full scan, state persistence, and API safety ledger before changing this status to final.
- Preserve all 5 quarantined uncertain Telegram deliveries. Do not delete or resend them.

## Remaining verification boundary

- Do not claim that zero offers can ever be missed without an independent feed audit. The verified scan evidence supports catalogue identity coverage and successful polling, not a mathematical no-miss guarantee.
- Keep fail-closed price handling, 24-hour watch-window behavior, Telegram idempotency, the RBLXValue 60/day budget and 30-request reserve, and zero live RBLXValue requests in the Cash scanner unchanged.

---

# Release checkpoint — 2026-12-09 07:37 UTC

**Release state: RECOVERY PATCH MERGED; LIVE SCAN VERIFICATION IN PROGRESS.** Do not mark the project final until a live scan completes on the new concurrency group and the owner completes the RBLXValue ad-renewal action.

## Main branch and verified changes

- Scanner implementation commit: `aca8df81cede43280271ea6a4bfb51bc47dd0e2c` (squash merge of PR #345). The latest checkpoint-only documentation commit at this point is `3d7f28c52c563506faa6d8b78a3f453f44a2748c`.
- PR #345 merged: orphaned queued-run recovery, scanner concurrency rotation, watchdog alignment, RBLXValue ad-gate recognition, manual renewal confirmation, reminder recovery, and regression tests.
- Orphaned run [47899829537](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47899829537) remains a GitHub-side queued record with zero jobs. It was **successfully ignored** by the new scheduler's stale-run recovery step; it was not deleted. Production concurrency is now `mm2-trade-scanner-v2`.
- Watchdog active-run detection also ignores only a queued run older than 15 minutes after rechecking that it remains queued and has zero jobs. It counts real queued/in-progress runs as active and fails safe if status/jobs cannot be verified.
- **Public data-rights scope remains unresolved (issue [#330](https://github.com/hg5911959-hue/mm2-trade-scanner/issues/330)).** The public `robase-daily-history` branch exposes raw RBLXValue-derived Supreme fields/history. The user's written Supreme authorization covers use/display in an MM2 application/website/analytical study, but its wording does not expressly settle RBLXValue as intermediary or public Git archival/redistribution. RBLXValue's free API terms require attribution and restrict raw dataset/feed redistribution. This is not a legal conclusion; do not rewrite history, delete the archive, or change repository visibility without owner approval. Treat this as a **public-distribution** blocker; keep attribution and resolve scope or move the archive to private storage before presenting the repository as a public data product.
- Main push scanner run [48253291795](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253291795) passed the stale-queue recovery step and is currently waiting at the fresh Chroma 7D price gate.
- Its dispatched Chroma refresh run [48253339683](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253339683) is refreshing all 222 catalogue pages. Snapshot validation and publication have not yet completed at this checkpoint.
- Main push test run [48253292374](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253292374) succeeded: **1,070 tests passed twice**, repository-wide Ruff checks passed, stricter typed-module Ruff checks passed, and mypy reported no issues in the three typed configuration modules.
- Telegram is currently reachable: RBLXValue manual-renewal reminder job [48253292347](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253292347) completed its Telegram send successfully. This confirms the current bot token and target chat accepted a real message; the Dec 4 preflight warning is not currently reproduced.

## Market data and remaining owner action

- Chroma.gg 7D catalogue: 222 complete rows, all marked verified. This is **214 weapons plus 8 pets**, not 222 weapons. The eight non-weapons are `<3` and the seven Chroma Fire pets; keep them out of the weapon identity map.
- Weapon-only price coverage: 214 weapons; 192 currently have a Chroma.gg 7D cash price; 187 meet the minimum 3 completed-sales sample and are cash-eligible. 22 weapons have no cash price and 5 have fewer than 3 sales. Never substitute another marketplace or display unknown prices; offers containing ineligible weapon prices must be withheld.
- The RBLXValue snapshot is dated 2026-12-08 00:39:29 UTC: 214/214 exact weapon identities have Supreme `value_source_b`; Stability exists for 212/214 (Seer and Xmas are null). Preserve nulls; do not infer missing Stability.
- Persisted RBLXValue breaker: reason `HTTP 403`, 12-hour block ending `2026-12-09T17:20:26Z`, consecutive blocks 2. Rolling 24-hour request budget: 2/60 used, 58 remaining.
- RBLXValue collector run [48253292347](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253292347) did not call the API because the persisted HTTP 403 breaker was active. The workflow re-emitted the manual renewal marker and Telegram accepted the reminder.
- **Owner action required:** open RBLXValue in a browser and complete its required human ad view. Then GitHub Actions → **RBLXValue Daily Weapon History** → Run workflow → enable `confirm_ad_renewal` → Run workflow. This clears only the persisted HTTP 403 breaker; it does not reset the rolling request budget. Do not use the confirmation before completing the ad view.
- The scanner's required offline RBLXValue snapshot has a 36-hour freshness window. At this checkpoint it is still inside that window, but it must be refreshed before expiry for continued DUAL eligibility.

## Release acceptance still outstanding

1. Confirm Chroma refresh [48253339683](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253339683) validates and publishes a complete fresh 222-row Chroma.gg 7D snapshot.
2. Confirm scanner run [48253291795](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48253291795) proceeds past the price gate, starts the reusable scan, completes BloxSwaps pagination, and persists state.
3. Verify a live qualified alert is delivered to Telegram with exact item quantities, Chroma.gg 7D cash prices, >=$2 cash profit, and the same-offer Supreme non-loss gate.
4. Owner completes the manual RBLXValue ad renewal and dispatches with `confirm_ad_renewal=true`; verify a fresh 214-weapon snapshot and Stability coverage.
5. Confirm the next scheduled and watchdog recovery cycles continue on `mm2-trade-scanner-v2`.
6. Only then mark final release. Until all evidence is recorded, keep status **NOT FINAL**.

---


**Current state: NOT RELEASED.** DUAL mode is merged on main, but production scanning is blocked by an orphaned GitHub Actions queued run and stale source snapshots. PR #345 contains the recovery patch and is awaiting exact-head CI.

## Verified production state on 2026-12-09

- Main HEAD: `5cbf0f1977002449555134ab3df97a784c783840`.
- PR #336 (DUAL Supreme non-loss + Chroma cash gate) merged on 2026-12-07. DUAL is the production policy on main; do not describe production as Cash-only.
- Latest scheduled scanner attempt: run [48210390674](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48210390674), failed before the scanner job started. The failure is in the stale queued-run recovery step, not BloxSwaps parsing or trade qualification.
- Orphaned run [47899829537](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47899829537) has remained `queued` since 2026-12-07 19:16 UTC; GitHub reports **zero jobs**. Normal cancel and force-cancel both failed. This matches the GitHub Actions stuck-queued / zero-job backend incident pattern; do not delete the run or assume a normal workflow fix can clear its old concurrency lock.
- The production scan workflow's old concurrency group is `mm2-trade-scanner`. PR #345 rotates the production group to `mm2-trade-scanner-v2`, aligns scan-core, and allows recovery to ignore only a queued run older than 15 minutes whose jobs endpoint confirms zero jobs. If jobs exist or the query is uncertain, it remains fail-closed. This avoids overlapping real scans while bypassing the orphaned legacy lock.
- Latest published Chroma.gg 7D snapshot on `robase-prices`: fetched `2026-12-09T00:12:32Z`; **222 catalogue rows**, complete, Chroma.gg 7D basis. 197 rows have a cash price and 192 meet the >=3 completed-sale sample. 25 rows have no cash price and must remain ineligible. At this checkpoint the snapshot is over 7 hours old, so live scans must wait for a fresh verified snapshot.
- Important catalogue count distinction: the 222 Chroma/ROBASE catalogue rows are **not 222 weapons**. The RBLXValue crosswalk contains 214 exact weapon identities. The other 8 rows are pets (`<3` plus the seven Chroma Fire pets) and are intentionally not treated as weapons in the weapon-only identity map. Never inflate the weapon count to 222 by counting pets.
- Latest RBLXValue archive snapshot: fetched `2026-12-08T00:39:29Z`; 214/214 exact weapon identities, 214 Supreme `value_source_b` values, 212 Stability values. Latest collector run [48235235562](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48235235562) failed at the first `/meta` request with HTTP 403. The previous implementation classified this response as a credential rejection and wrote a 12-hour breaker. The owner has confirmed this is a human ad-renewal gate that requires viewing the provider's ad about every 12 hours, not a permanently broken API key.
- PR #345 expands ad-renewal wording detection, preserves the key when the provider asks for an ad view, and adds an HTTP-client regression test proving the 403 does not write the credential breaker. It also adds a manual `confirm_ad_renewal=true` workflow input that clears only a persisted HTTP 403 breaker after the owner confirms viewing the ad; it preserves the rolling request budget. If the old 403 breaker prevents any API request, the workflow now re-emits the secret-free Telegram reminder from that persisted state. No ad automation is introduced.
- Telegram reminder job succeeded on the failed RBLXValue run, but no ad marker was uploaded because the old wording detector did not recognize the response. The PR fixes that classification path.
- PR #345 branch: `fix/rblx-ad-gate-and-stale-queue-recovery`; current head at this checkpoint: `cd6b99e0ff44e46835b36d75d2bad8a444e28735`.
- Exact-head checks for the current PR head: Scanner Tests run `48252438908` pending; ROBASE Pricing Tests run `48252438433` in progress. Earlier PR-head checks are superseded and do not authorize merge.
- Do not merge PR #345 until exact-head Scanner Tests and ROBASE Pricing Tests pass. After merge, verify the old zero-job queue is ignored, the fresh Chroma 7D snapshot publishes, the scanner completes pagination and durable state persistence, and Telegram accepts actual qualified alerts.

## Immediate next steps

1. Complete exact-head CI for PR #345; fix any failures and re-run on the new head.
2. Merge only after both test workflows pass.
3. Verify the first scheduled/manual live run on the new concurrency group; require fresh 222-row Chroma snapshot and confirm the scan job actually starts.
4. The owner must manually view the RBLXValue provider ad in a browser when renewal is requested; no automated ad viewing/clicking. Then run the daily collector and verify a fresh 214-weapon snapshot with Supreme values and Stability.
5. After manually viewing the RBLXValue ad, manually dispatch the daily-history workflow with `confirm_ad_renewal=true`; verify only the HTTP 403 breaker clears and the rolling budget remains intact. Then verify a fresh 214-weapon snapshot with Supreme values and Stability.
6. Verify same-offer DUAL qualification, exact item quantities, complete BloxSwaps pagination, $2 cash-profit floor, Supreme non-loss, dedupe, state persistence, and Telegram delivery.
7. Update this checkpoint with exact run IDs, current main SHA, and evidence. Keep release state NOT RELEASED until first live DUAL scan and Telegram/state evidence succeed.

---


**Current state: NOT RELEASED. Production remains on the existing Cash-only path. Per the owner's explicit direction, public numerical snapshots/artifacts are accepted; private storage and a rights-clarification step are not release blockers. Remaining blockers are exact-head CI, production-like integration, and first-run verification.**

## Exact continuation point
- Repository: `hg5911959-hue/mm2-trade-scanner`
- Candidate PR: [#336](https://github.com/hg5911959-hue/mm2-trade-scanner/pull/336)
- Candidate branch: `feature/dual-filter-mainline`
- Latest runtime/code commit at 2026-12-07 verification: `89b283358c74da2d86c307c09ac57b5e1a3a4043` (the subsequent test-only fixes are in `5f5fa6007c58f21412099edc9590ff3d6cdfd3b9`; the latest doc clarification is included in this code commit).
- PR remains open and Draft. Per the owner's explicit direction, public numeric data artifacts are accepted; continue protecting credentials and API keys.
- Issue [#330](https://github.com/hg5911959-hue/mm2-trade-scanner/issues/330) documents the public numerical archive. The owner has explicitly accepted public storage of numerical inputs for calculations; this is no longer a release blocker. Continue to keep credentials/API keys out of all public artifacts.
- Additional public Actions artifact `rblxvalue-validated-snapshot` (ID `16002538827`) was identified and documented in issue #330. Per the owner's direction, publishing numerical snapshot values in this artifact is accepted; do not expose API keys, tokens, or other credentials.

## CI verification and follow-up fix (2026-12-07)
- Previously validated candidate commit `1d6555db1ade2b508d5821d9069b9c9f0ffdb162`: Scanner run `47705036556` and ROBASE Pricing run `47705036560` both succeeded.
- A later contract review found the RBLXValue snapshot producer had changed the exact `source_fields.value_source_b` description, while three consumers still required the old label: the DUAL snapshot loader, Telegram reference-info loader, and daily archive workflow validator. This would reject new snapshots even though the prior CI was green.
- Fixed all three consumers and updated both loader fixtures/regression tests; updated workflow guards in `tests/test_rblxvalue_daily_workflow.py` and `tests/test_workflow_config.py`. The current policy label is identical in the producer, loaders and archive workflow.
- First validation on intermediate commit `1970987874068d082b4fe755c102c73d28efdf5d` ran 1,059 tests and exposed two stale test assertions only. Those assertions were corrected; no runtime-code failure was reported in that run.
- Latest code commit `89b283358c74da2d86c307c09ac57b5e1a3a4043`: Scanner run `47886055853` is in progress and ROBASE Pricing run `47886055851` is pending at the latest check. **Do not call the current candidate fully validated until both complete successfully.**
- The previous green CI validates the earlier code commit only; no CI result authorizes merge, verifies private storage, or proves DUAL production operation.

## Implemented DUAL policy on candidate branch
1. On the same offer, Supreme received total must be >= Supreme given total using exclusively RBLXValue `value_source_b`.
2. Chroma.gg 7D cash profit must be >= $2 with >=3 completed sales per required price row.
3. Exact item identity, confirmed quantities and duplicate stacks; Decimal totals.
4. Chroma price row freshness <=40 minutes; missing/stale/future/malformed/obsolete policy snapshots fail closed.
5. No live RBLXValue API calls in scan cycles. Stability/Demand/Rarity are informational only.
6. Preserve Telegram dedupe/quarantine and durable scan-state behavior.
7. The manual 12-hour RBLXValue ad-renewal reminder is already merged from PR #337; no automated ad clicks.

## Remaining release blockers and exact next actions
1. Complete exact-head Scanner and ROBASE Pricing CI after the provenance-contract fix.
2. Verify the latest RBLXValue daily snapshot is accepted by both the DUAL loader and Telegram reference-info loader; verify no source-label mismatch.
3. Run production-like tests: same-offer dual gate, all 222 catalogue identities, pagination completeness, fast Telegram acceptance, dedupe, state persistence, fail-closed stale/missing data.
4. Review final alert output for compactness and ensure Stability/Demand/Rarity remain reference-only.
5. Merge only after exact-head CI and production-like tests pass. Then verify the first scheduled production DUAL scan and actual Telegram/state logs. Until that evidence exists, state remains NOT RELEASED.

## Conversation handoff
In a new chat, say: **“استأنف مشروع MM2 من PROJECT_STATUS.md”**. First fetch current main/PR #336/issue #330 and workflow runs; compare current heads with this checkpoint because SHAs and run statuses may have changed. Continue from the first unchecked release blocker; do not redo completed work, assume old CI is current, or claim background execution between chats.

---

# MM2 Market Intelligence — Project Status

Last verified: **2026-12-06 18:33 UTC**

Current release state: **production is healthy in Cash-only mode; the Supreme/Chroma DUAL gate is implemented and fully tested in draft PR #336, but must not be merged until issue #330 and the snapshot-policy migration are resolved.**

## 2026-12-06 verified checkpoint

### Mainline changes merged
- Main HEAD: '2846e8018f7222149933a2b05342118667fcd293'.
- PR #324 — immutable workflow action pins and CI/workflow reliability guards: merged as '7061d37e6a4c94eda595e6657655af14931ce328'.
- PR #331 — measured project status and documentation consistency: merged as '3b53bde6a2cbc4ecfc3ed49b9068fa42e9e952cb'.
- PR #334 — pure Supreme non-loss gate helper: merged as '5bdc579f05526ab036c2323124b0ca12611f4201'. This helper is not yet wired into production.
- PR #337 — RBLXValue 12-hour manual ad-renewal detection and Telegram reminder: merged as '2846e8018f7222149933a2b05342118667fcd293'.
- PR #335 was merged only into the feature branch 'feature/dual-filter-chatgpt', not into main. Its clean main-based integration is now draft PR #336.

### Latest production and market-data evidence
- Main production remains 'mode=cash'; no Supreme non-loss filter is active in production.
- Latest successful live scan chain before this checkpoint persisted scanner state and had complete pagination with 'complete=True' and 'seen_boundary=True'. Telegram accepted two real messages in that chain (message IDs 12696 and 12697); the preflight getMe/getChat check passed.
- Current live scan run 47685694761 on main commit 2846e801 was still in progress at the last check; do not treat it as a completed 16-cycle run.
- Dedicated Chroma.gg Price (7d) snapshot: fetched '2026-12-06T18:29:22Z'; **222/222 rows**, complete, zero page failures. The latest ROBASE Pricing validation on PR #336 reported **201 verified** and **190 cash-eligible** rows. Rows without a verified 7D price or required sales sample remain ineligible; no fallback price is allowed.
- RBLXValue daily archive run 47685694800 completed successfully at '2026-12-06T18:31:11Z': **214/214 exact weapon identities**, 214 Supreme 'value_source_b' values, 212 Stability values, zero missing Supreme values. The production policy remains reference-display-only.
- The new 'notify-ad-renewal' job ran and correctly skipped because no ad-renewal marker was present. The API collection and archive jobs succeeded; no ad-renewal requirement was detected in that run.

### Ad-renewal safeguard now live
- 'RblxValueAdRenewalRequired' is handled separately from credential blocking.
- The daily collector writes a secret-free marker only for the explicit provider ad-renewal condition.
- A separate job sends a Telegram manual-action reminder; it does not automate ad views/clicks and does not receive the RBLXValue API key.
- PR #337 validation: **1,036 tests passed twice**, dashboard JavaScript validation, repository Ruff, typed-config Ruff and configured mypy passed. The post-merge daily archive run also succeeded.

### DUAL integration — draft PR #336
- Branch: 'feature/dual-filter-mainline'; PR #336 is **draft** and must remain unmerged.
- Same-offer qualification: Supreme received total >= Supreme given total using only RBLXValue 'value_source_b', AND conservative Chroma.gg 7D cash profit >= $2 with at least 3 completed sales per required price row.
- Exact item identity, quantity/repeated-stack handling, Decimal totals, 40-minute Chroma page freshness, offline-only RBLXValue snapshot, immediate delivery and fail-closed handling are implemented.
- Stability, Demand and Rarity are informational only; no alternate Supreme or blended value fallback is permitted.
- The latest clean-main integration CI passed **1,056 tests twice**, dashboard JavaScript validation, repository Ruff, explicit undefined/unused-name checks, stricter typed-config Ruff and configured mypy.
- The fresh ROBASE Pricing test for this head passed: **222/222 exact items**, 0 failures; 201 verified and 190 cash-eligible.
- The current public RBLXValue archive still states 'optional Telegram reference display only; never used for cash valuation, eligibility, ranking, or alert decisions'. PR #336 intentionally rejects this old policy. It will fail closed until a permitted, successful archive refresh publishes the new policy after release approval.

### Release blocker — issue #330
- The repository is public and 'robase-daily-history' is publicly readable, including Supreme-derived fields and daily history.
- The 2026-11-26 authorization wording covers processing/display for the MM2 project, but does not expressly settle RBLXValue as intermediary/API transport or public Git archive/history publication.
- **Do not merge or deploy PR #336 until written clarification covers both intermediary use and public archive/history retention.**
- If public archival is not covered, private durable storage or another permitted design is required. No branch deletion, history rewrite, or production data migration without explicit owner approval and a tested rollback plan.
- Do not scrape Supreme directly and do not weaken fail-closed authorization or snapshot-policy checks.

---

Last verified: **2026-12-03 12:32 UTC**

Current release state: **production is running; final release is not yet approved.** PRs #299 and #305–#312 are merged. The ROBASE freshness/dispatch queue, unapproved 5% cash-margin filter, and stale RBLXValue reference archive have been addressed; live production and watchdog behavior have been verified.

## GitHub checkpoint

- Main commit before this status update: `5669bd999f5d5db9eb47a24013414ad4a0065def`.
- PR #305 — independent ROBASE refresh dispatch: merged.
- PR #306 — bounded ROBASE freshness and safe partial-catalogue mode: merged as `1b3c473eb49788f7370d3992aaed6abb0dd83b97`.
- PR #307 — precise dashboard catalogue-count label: merged as `99b5a3d4bc4b564c22053e94e5735b39bf6bd855`.
- PR #308 — BloxSwaps pagination safety regressions: merged as `c6adefd769097737f904ef56c87af650f7e79182`.
- PR #309 — coordinated ROBASE refresh dispatches and prevented duplicate queue buildup: merged as `cdf4eaa745f5fd1be50a424e1b8fb611ba2d3bce`.
- PR #310 — six additional BloxSwaps pagination/interleaving regression tests: merged as `6f9c8b4f05f3fb8b7f3ddd44a11a59e5a1845b91`.
- PR #299 — extract the pure balanced-JSON feed page helper from `scanner.py`: merged as `04b380617bc0e1c64fd2689cacd81e61398dd6c5`.
- PR #311 — enforce the $2 cash-profit floor and remove the unapproved 5% cash-margin gate: merged as `f0a58881f9dd5954943ee29e4090f2b406fa48c9`.
- PR #312 — add a stale RBLXValue reference watchdog with active-run, manual-disable, 12-hour cooldown, and rolling-budget safeguards: merged as `5669bd999f5d5db9eb47a24013414ad4a0065def`.
- PR #308 and PR #309 exact-head test suites: **867 tests passed twice**; repository Ruff, stricter typed-module Ruff, and configured mypy checks passed.
- Post-merge main CI on commit `cdf4eaa745f5fd1be50a424e1b8fb611ba2d3bce`: **867 tests passed twice**, Ruff and configured mypy checks passed.
- Post-merge main CI on PR #310 merge commit `6f9c8b4f05f3fb8b7f3ddd44a11a59e5a1845b91`: **873 tests passed twice**, Ruff and configured mypy checks passed.
- Latest main CI run `47105541154` on commit `5669bd999f5d5db9eb47a24013414ad4a0065def`: **885 tests passed twice**, repository Ruff, stricter typed-module Ruff, and configured mypy checks passed.
- Documentation-only follow-up main CI on commit `90d09a2404ee514214fe4a249f4c83b5e8f052ec`: **867 tests passed twice**, Ruff and configured mypy checks passed.
- PR #309 live ROBASE validation passed on its PR head: **222/222 pages**, 203 verified, 191 cash-eligible, zero failures, using Jina Reader at 20 requests/minute.
- Current-main ROBASE Pricing run `47081918237` completed successfully; its full live validation step was skipped because the post-merge direct refresh had already published a fresh 222-row snapshot.

## Latest ROBASE / Chroma.gg snapshot

Dedicated branch: `robase-prices`

- Latest published snapshot fetched: `2026-12-03T12:16:38Z`; the next refresh run `47106034911` is still in progress.
- Catalogue: **222/222 rows**, complete, zero item-page failures.
- Latest published snapshot is complete with zero item-page failures. It contains 203 verified cash-price rows, 19 ineligible/unverified rows, zero expired prices, and 191 cash-eligible catalogue rows. Run `47106034911` is refreshing the next 222 pages; do not count it as published until validation and publish complete.
- Price basis: **Chroma.gg Price (7d) only**.
- Minimum completed-sale sample: **3 sales in 7 days**.
- Cash-eligible catalogue rows: **191**. This is a catalogue-row count, not a weapon count.
- Exact identity map: **214 weapon identities** mapped; 8 catalogue rows are non-weapons and excluded from weapon matching. **187 weapons** currently meet the price + 3-sale eligibility requirement. The remaining **27 weapons** are ineligible: 18 have no verified cash price and 9 have fewer than 3 completed sales.
- Never infer a price for an ineligible item. No stale or unknown price may qualify a Cash alert.

The public dashboard now labels the metric **“Eligible catalogue entries”** and explicitly says it is a catalogue-row count, not a weapon count.

## Production verification after PR #306 and PR #309

### Run 47075333239 — live scan on commit `1b3c473`

<https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47075333239>

- Scan job: **success**; state-persistence job: **success**.
- **16/16 scan cycles succeeded**.
- **16/16 pagination passes completed** with `complete=True` and `seen_boundary=True`.
- Each cycle paginated through 5–8 pages / 100–160 API posts.
- The scan loaded 222/222 exact ROBASE rows. **203 rows had a verified cash price; 19 had no eligible cash price. Zero expired prices** were used throughout this run.
- The dedicated ROBASE refresh was still publishing when this run began, so the scanner used the last complete state-branch fallback. That fallback remained fresh throughout the 8-minute scan. The next chained run restored the dedicated snapshot successfully.
- One qualified Cash opportunity was sent. Telegram Bot API accepted it as message **11138**.
- Measured latency for that alert: **1.41 seconds from scanner first-seen to Telegram acceptance**, and **23.25 seconds from the BloxSwaps feed refresh timestamp to Telegram acceptance**. This is one observed event, not a universal latency guarantee.
- RBLXValue live API requests by the Cash scanner: **0**; daily limit remains 60.
- Three uncertain Telegram deliveries remained quarantined; no blind resend occurred.

### Next chained scan

Run `47077009147` started at `2026-12-03T09:32:18Z` and completed successfully.

- The scanner restored the dedicated `robase-prices` snapshot; it did not need the older state-branch fallback.
- **16/16 cycles succeeded**, **16/16 pagination passes were complete**, and every cycle loaded 222/222 catalogue rows with 203 verified cash prices, 19 ineligible rows, and zero expired prices.
- Three real Cash trade alerts were accepted by Telegram: message IDs `11140`, `11141`, and `11142`, with logged profits **$4.11, $8.40, and $6.55**. Message `11139` was a maintenance summary, not a trade alert.
- Feed-refresh-to-Telegram latency for those three refreshed watched listings: **39.39s, 44.57s, and 48.73s**. Their original first-seen timestamps were from earlier days, so do not interpret those as new-listing detection latency.
- The three historical uncertain deliveries remained quarantined; no blind resend occurred.
- State persistence succeeded; durable `last_successful_scan.json` timestamp: `2026-12-03T09:40:29Z`.
- The state branch no longer contains a duplicate `data/robase_prices.json`; the dedicated branch is now the sole published price snapshot.

ROBASE refresh run `47077028908` published the 09:44:21Z snapshot. Run `47078693174` then completed through the rate-limited public Reader in 11m47s and published a complete snapshot. After the PR #309 merge, push-triggered run `47081918439` completed a direct 222-page refresh in about 17.5s and published the 10:08:47Z snapshot.

### Run 47081918169 — first live scan after PR #309 merge

<https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47081918169>

- Scan and state-persistence jobs: **success**.
- **16/16 cycles succeeded**; **16/16 pagination passes** had `complete=True` and `seen_boundary=True`.
- Every cycle loaded 222/222 catalogue rows: 203 verified cash prices, 19 ineligible rows, zero expired prices.
- Two Cash alerts were accepted by Telegram: message IDs `11146` and `11147`, calculated profits **$8.39** and **$3.33**. Feed-refresh-to-Telegram latency: **25.48s** and **28.74s**.
- State persistence completed successfully.

### Run 47083605683 — post-merge chained scan

<https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47083605683>

- Scan and durable state-persistence jobs: **success**.
- **16/16 cycles succeeded**; **16/16 pagination passes** completed with `complete=True` and `seen_boundary=True`.
- Every cycle loaded 222/222 catalogue rows: 203 verified cash prices, 19 ineligible rows, zero expired prices.
- At that time, before PR #311 removed the unapproved 5% margin floor, no listing qualified for the then-configured $2+ Cash-profit and 5% margin gates.
- State restored 5,749 previously alerted IDs and kept all 3 uncertain-delivery IDs quarantined; zero current uncertain deliveries and no duplicate resend.

### PR #309 live coordination evidence

- In scan-scheduler run `47081918169`, the refresh-dispatch job found **2 ROBASE refresh runs already queued or active** and skipped dispatching a third.
- In the previous chain run `47080368745`, the continuation step found **1 other scanner workflow active** and skipped a duplicate scan dispatch.
- The 30-minute fallback schedule remains enabled. The normal live scan chain dispatches refreshes only when no queued/running refresh exists.
- One push-triggered refresh after the PR merge completed successfully and directly verified 222/222 pages in about 17.5 seconds.


### Run 47091991238 — latest completed chained scan

<https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47091991238>

- Scan and state-persistence jobs completed successfully.
- **16/16 cycles succeeded**; **16/16 pagination passes** were complete with `complete=True` and `seen_boundary=True`.
- Every cycle loaded 222/222 catalogue rows: 203 verified cash prices, 19 ineligible rows, zero expired prices.
- One Cash trade alert was accepted by Telegram: message ID `11157`, profit **$14.56**. Message `11156` was a maintenance summary, not a trade alert.
- For the Cash alert, scanner first-seen-to-alert was **0.63s** and feed-refresh-to-Telegram was **14.12s**. These are observed timings for one listing, not guarantees.
- The three historical uncertain-delivery IDs remained quarantined; no duplicate resend.


### Run 47093648894 — post-merge production scan and persistence

<https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/47093648894>

- Scan and durable state-persistence jobs completed successfully.
- **16/16 cycles succeeded**; **16/16 pagination passes** completed with `complete=True` and `seen_boundary=True`; zero scan-cycle failures.
- Every cycle loaded 222/222 catalogue rows: 203 verified cash prices, 19 ineligible rows, zero expired prices.
- Three Cash alerts were accepted by Telegram: message IDs `11158`, `11159`, and `11160`; calculated profits **$2.71, $2.56, and $5.24**.
- Feed-refresh-to-Telegram latency was **48.64s, 54.88s, and 18.86s**. The third listing's scanner-first-seen-to-alert latency was **0.93s**. The first two were already present in the feed for hours before the scan.
- The three historical uncertain-delivery IDs remained quarantined; no duplicate resend.

### PR #310 post-merge verification checkpoint

- PR #310 added six tests for duplicate IDs across pages, empty intermediate cursor pages, feed reorder with an interleaved new post, a listing appearing on a later cursor page, expired/invalid cursor responses, and interrupted cursor requests.
- The first test attempt exposed three incorrect assertions about the existing initial-page accounting and safe cursor retention. Those assertions were corrected; no production code change was needed.
- The corrected exact-head run passed **873 tests twice** with Ruff and configured mypy checks.
- Merge commit: `6f9c8b4f05f3fb8b7f3ddd44a11a59e5a1845b91`.
- Post-merge main CI run `47094441959` completed successfully on the PR #310 merge commit with **873 tests passed twice**.

### Freshness and API checkpoint at 12:31 UTC

- Latest published Chroma.gg 7D snapshot: `2026-12-03T12:16:38Z`; 222/222 rows, complete, zero item-page failures, 203 verified, 19 unverified/ineligible, zero expired, 191 cash-eligible catalogue rows.
- Refresh run `47106034911` is still in progress. The previous complete snapshot remains inside the scanner's 40-minute per-item freshness limit at this checkpoint; wait for the new run's validation and publish steps before treating it as current.
- RBLXValue reference archive was refreshed successfully at `2026-12-03T12:29:50Z`; 214 Supreme-based value fields and 212 Stability fields.
- Rolling RBLXValue API ledger: **12/60 requests** stored for the active window, leaving **48**; no active key-block file was present. The reference collector made 12 requests and completed successfully. The watchdog used no API key.
- Production scan run `47103913180` completed successfully after PR #311: 16/16 cycles, 16/16 complete pagination passes, zero failed cycles, and durable workflow success. Telegram accepted one $2.21 Cash alert (message `11174`) 30.29s after feed refresh; Bot API request took 443ms.
- Three historical uncertain Telegram deliveries remain quarantined. No blind resend occurred.

## Telegram delivery quarantine

Exactly three historical deliveries remain uncertain. Do not delete or automatically resend them:

- `3f62fc661f3ddb99e7206f1e`
- `623932dc3bc736224d9289d3`
- `b2b16167867a2cbce3a20d92`

Resolve only through explicit delivery reconciliation. Preserve Telegram idempotency and the existing quarantine.

## RBLXValue reference snapshot and API budget

- Latest archived RBLXValue snapshot: `2026-12-03T12:29:50Z`; 214 Supreme-based value fields and 212 Stability fields. Daily archive workflow run `47106077248` completed successfully after the watchdog recovery.
- Values come only from RBLXValue's `value_source_b` field; Stability comes from RBLXValue. No direct Supreme scraping.
- The previous scheduled archive run had become stale (latest successful workflow age was 1,554 minutes). Watchdog run `47106027350` detected this, confirmed no active run and sufficient budget, then dispatched the collector. The collector and archive completed successfully; the display-only TTL is 36 hours. Cash qualification remains independent.
- Persistent rolling API ledger: 12 requests in the active 24-hour window out of 60; 48 remain. The watchdog requires at least 30 remaining before recovery dispatch.
- No active `data/api_key_blocked.json` breaker record was present at this checkpoint.
- Both fields are **informational only** and never filter or qualify Cash trades. The Cash scanner made zero live RBLXValue requests in all post-merge production scans.
- Keep the persisted API breaker, fingerprint-based recovery, and daily request budget fail-closed. Never spend the remaining budget on repeated polling; let the scheduled daily workflow refresh the reference archive.

## Trading and scanner rules — do not regress

- BloxSwaps is the live trade source; scan it independently of the ROBASE price-refresh job.
- Use only exact mapped ROBASE weapon identities. Reject an offer containing any unknown or out-of-catalogue item.
- Preserve exact quantities and duplicate stacks.
- Exclude Ajouts and Offres; retain Surclassements and Déclassements.
- Chroma.gg Price (7d) is the only cash-price source.
- Minimum sample: 3 completed sales in 7 days.
- Minimum conservative cash profit: **$2** for every trade size. No additional 5% margin floor is applied; the margin metric remains validated but is not an extra qualification filter.
- Do not display buyer price or resale haircut.
- RBLXValue value and Stability remain compact reference information only.
- Never send unknown, expired, or unverified prices.
- Send qualified alerts immediately; do not delay them for end-of-cycle ranking or digest sorting.
- Preserve the three uncertain-delivery quarantine records.

## Pagination and missed-listing coverage

PR #308 added five focused regression tests:

1. Repeated cursors fail closed instead of looping.
2. A page cap reached with a cursor remaining is reported incomplete.
3. The 25-seen-post boundary stops lookahead only after the intended streak.
4. A recently refreshed, previously seen post resets the streak and remains a candidate.
5. Pending listings are still processed after the normal seen boundary.

These tests strengthen the safety evidence but do not prove that no offer can ever be missed under every upstream feed reorder, outage, or cursor-expiry condition. Continue validating live pagination, pending/watch reconciliation, and feed-boundary behavior.

## Code-quality baseline and remaining debt

Measured on main commit `44d81b5f1ce78c1e18e15bacdaf8127b72257d97` on 2026-12-06. Test count below is from the separately identified PR #324 head, not main:

| Metric | 2026-11-22 baseline | Latest measured |
|---|---:|---:|
| Tests on main base (PR #331 docs-only CI) | 491 | 1,013 (passed twice) |
| Tests on PR #324 head (includes three workflow tests) | — | 1,016 (passed twice) |
| `scanner.py` lines | 5,878 | 6,747 |
| `scanner.py` size | 271 KB | about 295 KB |
| `scan_once` lines | 755 | 490 |
| `fetch_bloxswaps_all` lines | 514 | 34 |
| Top-level functions | 157 | 192 |
| Classes | 7 | 10 |
| Broad `except Exception` blocks in `scanner.py` | 25 | 30 |

The architecture is more modular: `scan_once` is about 35% shorter and `fetch_bloxswaps_all` is a small coordinator. The latest PR #324 CI ran the full 1,016-test suite twice successfully, plus Ruff and configured mypy. However, the whole file is larger, top-level function count increased, and broad exception handlers increased by five. Review each boundary carefully; do not replace deliberate best-effort isolation with unsafe exception narrowing.

The configured mypy job checks three typed modules, not the entire legacy `scanner.py`. Full-project typing and additional modularization remain engineering debt. Avoid a large refactor while production verification is active.

## Coordination checkpoint — 2026-12-06

- PR #324 remains open/unmerged. Its fix commit is `41713e750bdb87b3927624843ef49ad503f2c915`; MM2 Scanner Tests run `47586288509` and ROBASE Pricing run `47586288571` both succeeded. The PR head passed 1,016 tests twice, Ruff and configured mypy passed.
- PR #331 is documentation-only and based on main; run `47586754447` passed 1,013 tests twice, dashboard JavaScript validation, Ruff, and configured mypy. Thus main's current test suite is 1,013; PR #324 adds three workflow tests for 1,016. Claude's earlier local count of 1,015 vs CI's 1,016 remains unexplained and must be reproduced with the exact invocation before it is closed.
- PR #159 and #298 were closed unmerged with their branches retained. PR #100 remains open and untouched.
- Follow-up issues: #326 failed-scan dedupe persistence; #327 80% RBLXValue budget warning; #328 independent scheduler fallback; #329 cross-source Pet/weapon identity; #330 Supreme/RBLXValue data-rights and public-archive scope.
- T4 is not cleared for DUAL. The public `robase-daily-history` branch contains Supreme-derived fields through RBLXValue; written authorization scope for that intermediary and public archive requires clarification. See #330. No branch deletion or history rewrite has been performed.
- Preserve the 60-request rolling RBLXValue budget, 30-request recovery reserve, and three quarantined uncertain Telegram deliveries.

## Next actions — continue without losing this checkpoint

1. Halim reviews and decides whether to merge PR #324; do not merge it automatically.
2. Resolve #330 in writing before starting DUAL or broadening Supreme-derived data use; separately decide how to protect the existing public archive.
3. Verify the latest production scheduler chain and ROBASE refresh on main; require all scan cycles, state persistence, and Telegram idempotency checks to pass.
4. Keep #100 open pending owner decision; do not merge or modify it as part of this work.
5. Expand missed-listing tests for feed reordering, cursor expiry, and new posts inserted around the seen boundary. Existing tests do not prove an absolute no-miss guarantee under every upstream failure.
6. Continue reviewing broad exception boundaries and reducing scanner complexity incrementally, with focused tests after every isolated change.
7. Reconcile the three historical uncertain Telegram deliveries only with authoritative delivery evidence; never resend them blindly.

**Do not call the project 10/10 or final until the chained production scan, dedicated snapshot restoration, state persistence, missed-listing checks, and final code-quality review are complete.**



## Production run verification — 2026-12-06

- Scheduler run 47586008593: scanner completed 16/16 cycles in 480 seconds; persist-state completed successfully.
- State branch advanced to fe0df4249351232f6c39701ec8daac649cb7e938; last_successful_scan is 2026-12-06T00:15:08Z. The three quarantined uncertain Telegram entries and their context files were byte-for-byte unchanged.
- Five Telegram Cash send attempts were accepted. One sent trade ID was already in the pre-run alerted state; its previous watch content hash changed while values hash stayed the same. Because posted_at is included in the cash content fingerprint, this may be a substantive listing edit or a timestamp-only re-alert. Issue #332 tracks investigation; do not claim all five were first-time offers or alter delivery state.
- RBLXValue requests_this_run=0. The rolling ledger on robase-daily-history showed 36/60 requests (60%); no API-budget breach.
- The scan used the previous state-branch ROBASE fallback because the parallel refresh had not published at scan start. It loaded 222/222 rows, 202 verified and 20 unverified; the dedicated branch snapshot subsequently published 222/222 verified at 00:08:52Z. The next scan (#47586916280) must confirm it consumed that dedicated snapshot.
- Duplicate raw feed records=0; identity map 214/214; non-weapon exclusions=8.

## Live production verification — 2026-12-07 (authoritative latest checkpoint)

- PR #336 is merged to `main`; merge commit: `d917fab80433b205d14f21e88bb9f5a74543e9d6`.
- Main CI run `47893036363`, ROBASE pricing run `47893036452`, and RBLXValue daily run `47893036489` completed successfully.
- Live scheduler run `47893036549` completed successfully. Its reusable scanner job `146888098614` completed 16/16 scan cycles and uploaded scanner state, diagnostics, and API safety ledger. The state-persistence job `146899724166` validated and persisted the state and verified the successful-scan timestamp.
- Production scan environment had `CASH_FILTER=true`. The production code path calls `evaluate_dual_cash_listing` and `qualifies_dual_cash`: both the Chroma 7D cash-profit gate and the same-offer Supreme non-loss gate are required. The Supreme values are loaded offline from RBLXValue `value_source_b`; snapshot contained 214/214 numeric Supreme weapon values, with 212 Stability values. No live RBLXValue requests were made by scan cycles.
- Cash catalogue loaded 222/222 rows; 200 currently verified and 22 unverified. Unverified rows remain ineligible. Feed pagination was complete on all sampled cycles, with seen-boundary lookahead; cycle 16 reached 560 API posts, and duplicate raw feed records were zero.
- First scan cycle: 2 opportunities qualified; Telegram accepted one alert (`message_id=12958`). The second listing's delivery result was uncertain and was quarantined; do not resend unless Telegram history independently confirms it was not delivered.
- Cycles 2–16 had zero new qualified opportunities, so zero new trade alerts were expected. This explains a 15-minute quiet period; it is not evidence of a stopped scanner.
- The maintenance notice `unknown-item-id-catalogue` was sent during cycle 12 at `2026-12-07T18:53:03Z`. Unknown BloxSwaps ID `cmazobvft0044nu70bs6aukrr` was rejected from the affected listing without guessing an identity; it was not allowed to contaminate valuation. Scanning continued, with the later cycles successful.
- RBLXValue request budget at end of run: 0 scan-cycle requests; daily cap remains 60. Telegram preflight `getMe/getChat` passed before scanning.
- This supersedes earlier status statements in this document that described PR #336 as unmerged or production DUAL as unverified. Do not interpret the old historical sections below as the current release state.

## Acceptance audit — 2026-12-07 19:xx UTC

- Live scheduler chain run `47898361405` (run #2133) completed successfully: scanner job `146906948839`, durable-state job `146911521524`, and continuation job all succeeded. Scanner completed **16/16 cycles**; all **16/16** pagination passes reported `complete=True` and `seen_boundary=True`, covering 100–220 raw posts per cycle with zero duplicate raw feed records.
- Production DUAL is confirmed by code-path inspection, not the `mode=cash` log label alone: with production `CASH_FILTER=true`, `scan_once` calls `evaluate_dual_cash_listing`, then `qualifies_dual_cash`; only tests bypass the Supreme gate. The helper uses Chroma 7D cash profit and same-offer `value_source_b` Supreme non-loss.
- Latest dedicated Chroma snapshot on `robase-prices`: fetched `2026-12-07T19:08:12Z`, complete 222/222 rows. **191/222** have an actual Chroma.gg 7D price and at least 3 sales; 31 rows are unavailable or below the minimum sales sample and must not be used to qualify trades. Do not substitute All Marketplaces/30D or guess a price.
- Latest RBLXValue archive: fetched `2026-12-07T18:39:11Z`; dataset last updated `2026-12-07 12:02:31`; **214/214** exact weapon identities have numeric Supreme `value_source_b`; **212/214** have Stability. The two missing Stability fields remain absent, not inferred. Scan cycles made zero live RBLXValue API requests.
- The BloxSwaps item catalogue cache contains 994 exact `itemDetailsId` records. The previously reported ID `cmazobvft0044nu70bs6aukrr` is still absent after forced catalogue refresh; it must remain unmatched and affected listings are rechecked, never guessed. ROBASE/RBLXValue weapon crosswalk remains 214/214, with 8 non-weapon catalogue rows excluded.
- Measured delivery in this live chain: one newly qualified listing was sent immediately; Telegram accepted message `12960` in 529.9ms. Scanner first-seen-to-alert was **0.97s**; feed-refresh-to-alert was **37.43s**. The slowest observed feed-fetch/parse stage in this 16-cycle chain was **24.97s**. These are observed values, not guaranteed upper bounds.
- No new qualifying opportunities were found in the other 15 cycles. Two old uncertain Telegram deliveries remain quarantined and were not resent.
- The next continuation run `47899829537` was created but remained queued at the time of this checkpoint (no jobs allocated yet); verify it starts and completes before asserting uninterrupted future cadence.
- Acceptance status: identity/quantity safeguards, same-offer dual gate, current data provenance, complete sampled pagination, immediate send path, and durable state are verified. Remaining hard limits: 31 Chroma 7D rows lack the required 3-sale sample; one upstream BloxSwaps ID remains unavailable; and no external feed consumer can prove absolute zero missed offers during upstream gaps/reordering. Keep these exclusions visible and fail-closed.


---

# Superseding operational checkpoint — 2026-12-09 11:14 UTC

This section supersedes the earlier 07:37 checkpoint above. Keep the older text as historical context; use this section as the current source of truth.

## Main branch and deduplication fix

- Runtime code commit after PR #347: `83f3eb436367c83f675e417e71c6222334650740`. A documentation-only follow-up PR #348 then advanced `main` to `7441f010726e1ca53dbd8e9134035a6411944a6b`; runtime scanner code is unchanged.
- PR [#347](https://github.com/hg5911959-hue/mm2-trade-scanner/pull/347) merged: timestamp-only BloxSwaps feed refreshes no longer change the offer-content fingerprint. Item identity and quantity changes still change the fingerprint; the independent listing-freshness gate still uses `posted_at`.
- Post-merge test run [48288799172](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48288799172) succeeded: 1,072 tests passed twice; repository-wide Ruff checks, stricter typed-module Ruff checks, and mypy passed.
- PR #347 does not change pricing, the $2 cash threshold, the Supreme non-loss gate, Telegram delivery semantics, or scan cadence.

## Production evidence before the PR #347 merge

- Completed production scan [48284828453](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48284828453) succeeded and persisted state.
- Scanner loop: 16/16 successful cycles over 480 seconds. Feed pagination was complete in the recorded cycles; observed pages were 6–7 with 120–140 API posts, zero duplicate raw feed records, and no pending recheck backlog.
- Identity audit: 214/214 weapon identities mapped; 8 non-weapons excluded. Unknown or unsupported names and items without a verified Chroma 7D price remained excluded; no guessed aliases were introduced.
- Two individual trade alerts were explicitly accepted by Telegram Bot API in this run: cash profits +$2.05 (message_id 12979) and +$2.34 (message_id 12980). Scanner first-seen-to-accepted-alert latency was 3.69 seconds and 0.63 seconds respectively.
- Three older uncertain Telegram delivery records remain quarantined. They must not be automatically resent or cleared: the Bot API provides no reliable way to query whether a timed-out `sendMessage` was accepted. Resolve only after manual inspection of the target Telegram chat.
- RBLXValue API requests during this production scan: 0; production uses the offline snapshot.

## Market-data checkpoint

- Chroma 7D refresh [48287208515](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48287208515) succeeded: 222/222 exact item pages, zero failures, complete snapshot, all item pages within the 15-minute freshness bound. The refresh used the bounded Jina Reader fallback at its 20-requests/minute cap because the ROBASE catalogue index returned an HTTP error.
- The refresh reported 192 cash-eligible catalogue rows overall. This includes non-weapon catalogue entries; the weapon-only eligible count remains 187/214. Never describe 192 as the weapon count.
- Price input remains exclusively chromas.gg Price (7d), with a minimum of 3 completed sales. Missing/low-sample prices remain ineligible; no alternative marketplace or unknown price is substituted.
- RBLXValue snapshot dated 2026-12-09: Supreme `value_source_b` present for 214/214 weapon identities; Stability present for 212/214. Preserve the two null Stability values; do not infer them.
- Production DUAL qualification remains active: Chroma 7D cash profit at least $2 plus no Supreme-value loss on the same offer. Stability is reference information only.

## Current in-flight verification and remaining blockers

- The chain run [48288471903](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48288471903) is still running on the pre-#347 main SHA; do not report it complete until GitHub confirms success.
- The post-merge production scan [48288799187](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48288799187) is queued behind scanner concurrency. Verify its actual production result after it starts and completes.
- Three unresolved Telegram quarantines remain. Manual inspection is required before any state reconciliation; never retry blindly.
- Unmapped BloxSwaps names remain fail-closed until exact authoritative identity evidence supports a mapping.
- Public data-rights scope remains unresolved under issue [#330](https://github.com/hg5911959-hue/mm2-trade-scanner/issues/330). Do not rewrite history, remove archives, or change repository visibility without explicit owner approval.

## Next verification steps

1. Poll run 48288471903 to completion and confirm state persistence.
2. Confirm run 48288799187 starts on commit 83f3eb4 and completes with full pagination, successful state persistence, and no unexpected Telegram uncertainty.
3. Confirm automatic continuation launches the next scan without overlap.
4. Manually inspect the three quarantined listings in Telegram before clearing or reprocessing them.
5. Keep the release non-final until the above production checks and public data-rights scope are resolved.


## Addendum — 2026-12-09 11:32 UTC

- PR [#349](https://github.com/hg5911959-hue/mm2-trade-scanner/pull/349) merged as `f6ed95864dbef74e1d00b7f1740fbe4610066636`.
- It corrects diagnostic drift: after the live exact BloxSwaps-to-ROBASE map is built, old unmatched-name entries are removed only when the exact map confirms a tradable knife/gun and its ROBASE row exists. Pets, non-tradable entries, unknown names, and malformed registry rows remain conservative. No offer-selection or pricing behavior changes.
- PR and post-merge test runs both passed: 1,073 tests twice, repository-wide Ruff checks, stricter typed-module checks, and mypy.
- Post-PR #349 production run [48291229741](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48291229741) started on this commit and is still running at this checkpoint. Verify its final scan and persisted `data/unmatched_names.json` before claiming the two old mapped entries were cleared.


## Superseding production verification — 2026-12-09 11:35 UTC

This section supersedes the earlier 11:32 addendum's statement that run 48291229741 was still in progress.

- Post-PR #349 production run [48291229741](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48291229741) completed successfully on runtime commit `f6ed95864dbef74e1d00b7f1740fbe4610066636`.
- Scanner job `148259035195` completed **16/16 scan cycles** over 480 seconds. All **16/16** pagination passes reported `complete=True` and `seen_boundary=True`; duplicate raw feed records remained zero.
- Durable-state job `148264620690` validated and persisted scanner state, verified the successful-scan timestamp, and verified that legacy valuation data was absent from durable state. Continuation job `148264829678` succeeded and dispatched the next live scan.
- Telegram preflight `getMe/getChat` passed. This run sent no qualifying trade alert because no listing passed the complete qualification gates. One separate maintenance notice was accepted by Telegram (`message_id=12982`); it was not a trade alert.
- The three pre-existing uncertain trade-delivery records remain quarantined to prevent duplicates. No new uncertain trade delivery was created by this run. Do not resend or clear the three older records without manual inspection of the Telegram chat.
- Production loaded the dedicated chromas.gg 7D snapshot and the offline RBLXValue Supreme snapshot. The scanner log reported 222/222 catalogue rows, 197 verified and 25 unverified; unverified or insufficient-sample rows remain ineligible. The RBLXValue snapshot covered 214/214 numeric Supreme weapon values and 212/214 Stability values; scan-cycle API requests=0.
- Exact identity coverage remained 214/214 weapons, with 8 non-weapons excluded. The diagnostic unmatched-name registry reported zero stale entries. Unknown/unpriced listing items continued to be rejected rather than guessed. Feed filtering explicitly excluded 3 `ajout(s)` and 13 `offres` cards; 42/42 direct owner profiles were parsed in the recorded deep cycle.
- This run verifies a healthy production scan and continuation chain, but it does not prove that every upstream offer can never be missed. The three historical Telegram uncertainties remain the only known delivery reconciliation task in this checkpoint.


## Superseding checkpoint — 2026-12-10 23:44 UTC

### PR #350 — authoritative BloxSwaps identity guard
- PR [#350](https://github.com/hg5911959-hue/mm2-trade-scanner/pull/350) merged to main as `8cdedb52fbbce94b00a46a9f82fc1ee88d6198a4`.
- Direct ROBASE→BloxSwaps slug matching now requires Knife/Gun type before accepting a row. Exact Pet/non-weapon matches are preserved as non-weapons and cannot be replaced by a fuzzy same-name weapon candidate; if a valid weapon shares the same exact slug, the weapon is still selected.
- The ROBASE→RBLXValue exact-slug fallback now requires one independently confirmed authoritative BloxSwaps row with exact slug, normalized display name, matching weapon type and matching rarity/Chroma identity. Missing, ambiguous, Pet/non-weapon or conflicting authoritative records fail closed.
- Fallback success now clears its corresponding stale missing/ambiguous diagnostic label.
- Added regression coverage for Pet-first exact-slug collisions, exact Pet identity versus fuzzy same-name weapon, Pet-only fallback rejection, conflicting secondary type rejection, and preservation of a verified matching weapon fallback.
- PR CI passed **1,078 tests twice**, repository-wide Ruff checks, stricter typed-module Ruff checks, and mypy. The dedicated ROBASE pricing workflow also passed. The suite additionally verifies that tests leave `data/` unchanged.
- The change does not alter Chroma 7D cash pricing, the $2 minimum, the 3-sale sample minimum, Supreme non-loss arithmetic, Stability informational display, Telegram send behavior, or scan cadence.

### Latest completed production scan before PR #350 deployment
- Run [48672851957](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48672851957) completed successfully on the prior main commit, before PR #350 was merged.
- Scanner completed **16/16 cycles**; all **16/16 pagination passes** reported complete and reached the seen boundary. Each pass read 43 pages / 860 feed posts in the recorded deep cycles; duplicate raw feed records remained zero.
- Identity diagnostics: 214/214 weapons mapped, 8 non-weapons excluded, no stale unmatched registry entries, no pending recheck backlog. Watch index remained below its configured capacity.
- Chroma 7D pre-scan freshness gate passed for all 222/222 catalogue item pages. Scanner loaded 222/222 rows: 196 verified and 26 unverified; unverified rows remained ineligible rather than being guessed.
- RBLXValue offline snapshot covered 214/214 numeric Supreme values and 212/214 Stability values; scan-cycle API requests remained zero.
- No listing passed the complete dual cash + Supreme gate in this run, so no trade alert was sent. Telegram preflight passed. Five pre-existing uncertain delivery records remained quarantined with matching context records; no blind resend occurred.
- State persistence and successful-scan timestamp verification passed. The continuation job completed its wait and initiated the next live scan chain.

### Post-merge verification in progress
- Main now points to `8cdedb52fbbce94b00a46a9f82fc1ee88d6198a4`.
- Post-merge scanner CI, pricing CI, and the push-triggered live scan have been launched. Do not treat the pre-merge production run above as proof that PR #350 is deployed; record the post-merge scan result here once its scanner and state-persistence jobs complete.
- The five uncertain Telegram deliveries remain the known manual reconciliation item. Do not retry them without checking the target Telegram chat.


## Superseding checkpoint — 2026-12-11 16:15 UTC

This checkpoint supersedes older status statements above wherever they conflict, especially the earlier statement that Stability was informational only and the older count of three quarantined deliveries.

### Active trade rules
- For every item received by the user, verified RBLXValue Stability must be `Stable` or better. Accepted labels are `Rising`, `Overpaid for`, `Doing well`, `Improving`, and `Stable`. Missing/unknown Stability and any lower/unsafe status fail closed.
- There is no Stability restriction on items the user gives.
- The Stability gate is enforced against the offline daily RBLXValue snapshot only. Production scan-cycle live RBLXValue requests remain zero.
- Cash prices remain Chroma.gg Price (7d) only, with at least 3 sales and a minimum $2 cash-profit floor. Do not add an extra margin gate or hold qualified cash alerts for ranking.
- Never infer missing/expired/unverified prices or Stability. Preserve the dual value/profit gate where applicable.

### PR #355 delivery refactor
- PR [#355](https://github.com/hg5911959-hue/mm2-trade-scanner/pull/355) merged to main as `b3afcdf8ee32de3f295d63d18a7a48adcda9cb0d`.
- Extracted the per-opportunity Telegram delivery state machine into `tools/scan_delivery.py`, using an explicit `DeliveryContext`; `scanner.py` remains the compatibility/composition entry point.
- The extraction preserves the pre-send quarantine guard, dedupe checks, uncertain-delivery quarantine, definite-failure retry behavior, and confirmed-delivery finalization. Five focused regression tests were added, and architecture documentation was updated.
- PR checks passed 1,091 tests twice, repository-wide Ruff, strict typed-module Ruff, and mypy. Main test run [48821167230](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821167230) passed. The later docs-triggered run [48821840182](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821840182) also passed the full suite twice, Ruff, and mypy.

### Latest Chroma refresh
- Refresh [48820088392](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48820088392) completed successfully.
- Verified exactly 222/222 item pages; 0 failures; all pages were within the 15-minute freshness limit. Snapshot validation confirmed Chroma.gg Price (7d) as the only price basis. The refresh reported 191 cash-eligible catalogue rows.
- The catalogue index endpoint returned an HTTP error, so the bounded Jina Reader fallback was used for all 222 pages at the configured 20 requests/minute cap. The fallback succeeded; this is a resilience success, not evidence that the upstream index issue is resolved.
- The dedicated snapshot was published to the `robase-prices` branch.

### Production verification still in progress — do not mark final yet
- Older scheduler chain [48820035763](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48820035763), run 2319, successfully passed its fresh-price prerequisite and restored durable state, Chroma snapshot, and offline RBLXValue snapshot. Its scanner job `150114741902` was still running at the time of this checkpoint; state and API-safety artifact uploads had not yet completed.
- Post-PR #355 scheduler run [48821089568](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48821089568), run 2320 on merge commit `b3afcdf8ee32de3f295d63d18a7a48adcda9cb0d`, passed its fresh-Chroma prerequisite but its scanner job `150114864063` remained pending behind the older scanner concurrency lock.
- Do not treat the older pre-#355 production scan [48815187074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48815187074) as production verification of the extracted delivery module.
- Post-merge production validation must confirm: scanner completion; complete pagination and exact weapon identity mapping; offline RBLXValue snapshot use with zero live requests; Stability gating; durable state and API-safety ledger persistence; and preservation of the five quarantined uncertain Telegram deliveries.
- The five uncertain Telegram deliveries remain quarantined. Do not delete, clear, or resend them without independent manual Telegram-chat reconciliation.
- A run with zero qualified offers and zero trade alerts is not a delivery failure. Never claim that no offer can be missed without independent feed auditing.
