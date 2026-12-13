# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-13 17:12 UTC  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Main SHA at this checkpoint:** `a0613386875b429dc2bc0de3cdee42ce7abeba53`

## Non-regression rules

- Cash price = Chroma.gg Price (7d) only; at least 3 completed sales; at least $2 conservative cash profit; no additional margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing or unknown fails closed. No give-side Stability filter.
- Cash scanning makes zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue routine cap 30 requests per rolling 24h; hard cap 60; preserve 30-request reserve. Never reset the ledger or manually spend it to force a test.
- Never guess missing, expired, unmapped, unsupported, or under-sampled prices. Exact catalogue: 222 items (214 weapons; 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve all five uncertain Telegram deliveries and context; never clear or blind-resend.
- Preserve exact identity, quantities, dedupe, pagination, and failed-scan safeguards.
- No secrets in repo, workflow YAML, URLs, logs, or chat. No paid services. Do not deliberately break a live scan.

## Recently merged changes

- **#372** — corrected the external workflow-dispatch endpoint and added a test against unsupported repository-dispatch events.
- **#374** — watchdog can recover every scheduled workflow disabled by inactivity while respecting `disabled_manually`.
- **#375 / #376** — clarified PAT-storage risks and removed the unsafe cron-job.org PAT recommendation; no external scheduler was configured.
- **#378** — added a strict Chroma eligibility formatter for the exact 214 weapons and their failed gates. It runs only when cash-summary mode is explicitly enabled; weekly report remains disabled and `CASH_FILTER=false`.
- **#380** — added daily watch-index size and oldest-entry-age metrics plus weekly growth/peak reporting; no TTL, pruning, pagination, or selection behavior changed.
- **#384** — separated feed first-seen from scanner first-seen and added per-alert age metrics.
- **#385** — consolidated project documentation: `MM2PROJECT_STATUS.md` is canonical, historical checkpoints are archived, and `PROJECT_STATUS.md` is a compatibility pointer.
- **#386** — added Chroma.gg and RBLXValue response-schema canaries and sanitized fixtures. Exact-head CI passed **1,175 tests twice** plus Ruff, mypy, dashboard JS, and data-integrity checks.
- **#387** — documented a read-only manual-review design for the five uncertain Telegram deliveries; no report implementation, state mutation, or resend was added.
- **#388** — fixed the budget notifier's incorrect assumption that the persisted normal-cap ledger must say `limit=60`; it now accepts the 30-request routine-cap ledger and preserves the 60-request hard ceiling. Exact-head CI passed **1,178 tests twice**.
- **#389** — added bounded seven-day sanitized per-offer freshness state and weekly per-offer age rows, while keeping `history.csv` excluded from durable state. Exact-head CI passed **1,179 tests twice**, Ruff, mypy, dashboard JS, and data-integrity checks.
- **#391** — fixed the RBLXValue collector's temporary-validator import by copying `tools/alert_freshness.py` alongside `tools/validate_state.py` in both jobs. Merged as `f985970`; exact-head CI passed **1,180 tests twice**, Ruff, mypy, dashboard JS, data integrity, and ROBASE Pricing Tests.
- **#392** — made the optional daily-chart shadow require a completed Chroma 7D refresh within 30 minutes and the daily chart archive within 24 hours, using workflow completion time. Stale optional shadows now skip instead of failing; production freshness gates are unchanged. Merged as `69861f2`; exact-head CI passed **1,180 tests twice** and ROBASE Pricing Tests.
- **#393** — added the offline RBLXValue Daily Weapon History run as a third chart-shadow prerequisite, requiring a successful run within 36 hours to match the scanner's Supreme snapshot freshness contract. Merged as `a061338`; exact-head CI passed **1,181 tests twice** and ROBASE Pricing Tests.
- **#389 post-merge main CI** completed successfully in run [#48975033679](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48975033679).

## Data snapshot recorded at 2026-12-12 12:35 UTC (historical)

- Latest completed Chroma 7D refresh on Dec 12: run [#48971867192](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48971867192) succeeded at 12:02 UTC. A later refresh [#48974743113](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48974743113) was still running at 12:35 UTC.
- The latest fully inspected snapshot (00:29:49 UTC) had all 222 catalogue rows: **185/214** weapons pass price/sample gates; 24 have no usable Chroma.gg Price (7d); 5 have fewer than 3 completed sales. The older 24+4 / 186 count is superseded.
- The five under-sampled weapons are Chroma Blizzard (1 sale), Chroma Snow Dagger (2), Chroma Snowcannon (1), Chroma Sunset (1), and Constellation (2). Do not relax the minimum-sales gate.
- The 24 with no usable 7D price: Cane, Chroma Alienbeam, Chroma Bauble, Chroma Constellation, Chroma Evergreen, Chroma Evergun, Chroma Ornament, Chroma Raygun, Chroma Snowstorm, Chroma Sunrise, Chroma Traveler's Gun, Chroma Vampire's Gun, Chroma Watergun, Cookiecane, Cotton Candy, Cowboy, Ghost, Glitch1, Glitch2, Golden, Laser, Phaser, Prince, Shadow.
- Latest offline RBLXValue snapshot: fetched `2026-12-11T19:41:07Z`; dataset last updated `2026-12-09 00:02:28`; 214 Supreme values and 212 Stability values. The Dec 12 scheduled collection did not publish a newer snapshot. Missing Stability remains fail-closed.
- Durable RBLXValue request ledger currently has 30 stored timestamps, 18 within the rolling 24h window at 12:35 UTC. Routine cap 30, hard cap 60, reserve 30. Never reset the ledger or manually spend requests.
- Warning state now exists: one Telegram warning was confirmed at bucket 100 on Dec 12 04:23 UTC (`message_id=13182`, 30 requests); `pending=null`. The 80% bucket was not observed in production, and restart dedupe remains unit-tested but not yet observed through a production restart.
- The scheduled RBLXValue event [#48930411020](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48930411020) started at 04:22:59 UTC, which does not match the configured `30 11,23 * * *` cron. It safely refused the next request at 30/30. The cause of the schedule-time discrepancy is unresolved; do not treat the intended 11:30 UTC slot as verified.
 
## Verified production evidence

- Earlier successful scan chain [#48904650439](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48904650439) completed scan, state persistence, and scheduler continuation. Feed pages reported `complete=True`, `seen_boundary=True`, identity coverage 214/214, 8 non-weapons excluded, raw duplicate count 0, pending backlog 0, and all five uncertain Telegram deliveries preserved.
- Latest persisted state metrics for Dec 12 report 861 scans, 19 alerts sent, 0 scan failures, and 0 live RBLXValue requests. Watch index 4,292; oldest watch age 1,267 minutes (~21.1h).
- For 18 valid alert-age samples: total feed age at alert 3,689s (average ~205s / 3m25s); total scanner-observed-to-alert delay 22s (average ~1.2s). One of the 19 alerts had no valid age sample and is not treated as zero.
- The latest scanner chain [#48974722387](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48974722387) was waiting on a fresh Chroma snapshot at 12:35 UTC. The new main-push scanner run after #389 was also pending. Do not claim those scans completed.
- Watch metrics improve observability but do not prove zero silent drops or complete feed coverage.

## Live incident and recovery checkpoint — 2026-12-13 17:00 UTC

- **Production scanner is currently fail-closed, not healthy.** Runs [#49084194739](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49084194739) and [#49118140525](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49118140525) failed because the offline RBLXValue snapshot was stale. Their diagnostics show 16 failed cycles per run, zero live RBLXValue requests, and no trade alerts. The repeated-failure Telegram notices were accepted (message IDs 13273, 13277, 13278, 13279). Do not relax snapshot age or substitute stale values.
- Latest RBLXValue snapshot is still 2026-12-11T19:41:07Z (214 Supreme values, 212 Stability values; source dataset last updated Dec 9). It is stale as of this checkpoint and production scans must remain blocked until a fresh, fully validated snapshot is archived.
- RBLXValue collector run [#49085169211](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49085169211) failed at **Restore and validate rolling RBLXValue request budget**, before the API dataset step. Code inspection identified the deterministic import defect: the workflow copies tools/validate_state.py to /tmp but omits its sibling import tools/alert_freshness.py. **PR #391** is merged as `f985970778cd3670379846f6d9d78ea26efc3d46`; exact-head CI passed 1,180 tests twice plus the ROBASE Pricing Tests. The code fix is merged, but a natural successful RBLXValue collection is still required to verify the provider path. The workflow's push trigger only watches `tools/rblxvalue_daily.py`, so this workflow-only fix did not start a collection; the next configured cron is 23:30 UTC (00:30 Algeria on Dec 14).
- The durable request ledger remains intact on robase-daily-history: 30 stored timestamps, routine cap 30, hard cap 60, reserve 30, last updated 2026-12-12T04:23:06Z. No reset or manual budget mutation was performed. At this checkpoint those stored timestamps are outside the rolling 24-hour window and will be pruned by normal guard logic. The bucket-100 warning remains durably recorded (message_id=13182, pending=null).
- The latest dedicated Chroma 7D snapshot is complete (222/222 rows) but its fetched_at_utc is 2026-12-13T14:07:05Z; the last successful dedicated refresh is [#49118163764](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49118163764). It is older than the 30-minute production freshness limit at this checkpoint. Do not use it for live alerts until the next successful refresh.
- Optional chart-shadow run [#49134195795](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49134195795) failed while restoring the stale Chroma snapshot. **PR #392** is merged as `69861f20409ff522df101430eccbae1ae153461d`; exact-head CI passed 1,180 tests twice and ROBASE Pricing Tests. Stale optional shadows now skip cleanly; production freshness enforcement is unchanged.
- **PR #393** is merged as `a0613386875b429dc2bc0de3cdee42ce7abeba53`; exact-head CI passed 1,181 tests twice and ROBASE Pricing Tests. The optional chart shadow now skips unless Chroma 7D is within 30 minutes, daily chart archive within 24 hours, and RBLXValue Supreme snapshot within 36 hours.
- The schedule discrepancy for RBLXValue remains unresolved. The configured cron is 30 11,23 * * * UTC, but the latest observed manual run was at 08:05 UTC and the earlier schedule event did not match the configured slot. Do not manually dispatch to force collection, reset the ledger, or spend the 30-request reserve. Wait for the next natural scheduled event unless an owner explicitly confirms the provider's ad-renewal step and authorizes a one-time dispatch.
- Five uncertain Telegram deliveries remain quarantined and untouched. The merged recovery fixes do not change alert idempotency, offer dedupe, or delivery state.
- Post-merge main CI after #392, run [#49138457420](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138457420), completed successfully at 17:10 UTC: **1,181 tests passed twice**, Ruff, mypy, dashboard JavaScript, and data integrity all passed.
- Post-merge main CI after #393 is run [#49138929384](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138929384); it was still in progress at 17:12 UTC.

## Remaining verification and work

1. **#245 — feed coverage:** keep auditing cursor boundaries, outages, backlog growth, and 24h expiry. Metrics improve observability but do not prove an external zero-miss guarantee.
2. **#326 — failed-scan persistence:** implementation and isolated Git integration tests are merged. Wait for a naturally failed production scan; do not induce one.
3. **#327 — RBLXValue budget warning:** one production warning is now confirmed and durably recorded at bucket 100; the collector stopped at 30/30 and preserved the reserve. Keep open: investigate the off-cron schedule event, observe the 80% bucket on a future natural cycle, and verify restart dedupe in production. Do not reset or manually spend the ledger.
4. **#328 — fallback scheduler:** no external service deployed. Cloudflare Workers Free is a researched candidate (encrypted secret binding and free Cron Triggers), but requires explicit approval and a test plan before account setup/deployment. cron-job.org PAT storage is not verified safe.
5. **#377 — Telegram stale marker:** separate feed age and scanner-observed latency are implemented; the proposed Telegram stale marker remains unimplemented until its threshold and wording are approved.
6. **#383 — ineligible-weapon weekly list:** #378 provides the formatter, but the weekly report intentionally has `CASH_FILTER=false` and tests forbid loading the cash catalogue in that mode. The safe path is a sanitized precomputed eligibility summary in state; do not bypass the existing test or enable the weekly workflow.
7. **#330 — weekly report authorization:** weekly-report workflow remains disabled. Do not enable it without resolving the existing approval gate.
8. **Source canaries:** #386 is merged. Chroma.gg and RBLXValue required-field schema canaries and sanitized response fixtures are in place. Continue monitoring for real upstream layout changes; preserve the existing maintenance-alert cooldown.
9. **Scanner modularity:** continue one small behavior-preserving extraction per PR. Keep public entry points and workflow commands unchanged; run the full suite twice.
10. **Quarantined Telegram deliveries:** #387 documents the read-only report and manual-review procedure. The report itself is not implemented; all five uncertain IDs and contexts remain untouched.
11. **Documentation:** #385 consolidated the history. This file is the single canonical checkpoint; historical stacked checkpoints are archived under `docs/archive/`; `PROJECT_STATUS.md` is only a compatibility pointer.
12. **Code quality and planned features:** expand mypy/Ruff module by module without mass reformatting. `market_intelligence/` is not yet wired into production; any integration must start in feature-flagged shadow/report-only mode. Telegram search and buy→swap→sell suggestions must use only verified data and the offline Supreme snapshot.

## Safety reminders

- Never induce a live failure or manually dispatch RBLXValue just to test a notification.
- Never reset the rolling API ledger.
- Never clear or resend the five uncertain Telegram deliveries.
- Never enable the weekly report or external scheduler as a side effect of documentation work.
