# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-13 18:11 UTC
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Functional main SHA at this checkpoint:** `3bdab68a1562b6a8a92c88adf11f3e78d7675498`

## Non-regression rules

- Cash price = Chroma.gg Price (7d) only; at least 3 completed sales; at least $2 conservative cash profit; no additional margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing or unknown fails closed. No give-side Stability filter.
- Cash scanning makes zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue routine cap 30 requests per rolling 24h; hard cap 60; preserve 30-request reserve. Never reset the ledger or manually spend it to force a test.
- Never guess missing, expired, unmapped, unsupported, or under-sampled prices. Exact catalogue: 222 items (214 weapons; 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve every persisted uncertain Telegram delivery and its context; never clear or blind-resend. The current durable state branch contains six quarantined IDs; an earlier checkpoint recorded five, so retain all six until individually verified.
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
- **#387** — documented the read-only manual-review design; the local report is implemented by #395 and the one-day artifact workflow by #396. No state mutation or resend was added.
- **#388** — fixed the budget notifier's incorrect assumption that the persisted normal-cap ledger must say `limit=60`; it now accepts the 30-request routine-cap ledger and preserves the 60-request hard ceiling. Exact-head CI passed **1,178 tests twice**.
- **#389** — added bounded seven-day sanitized per-offer freshness state and weekly per-offer age rows, while keeping `history.csv` excluded from durable state. Exact-head CI passed **1,179 tests twice**, Ruff, mypy, dashboard JS, and data-integrity checks.
- **#391** — fixed the RBLXValue collector's temporary-validator import by copying `tools/alert_freshness.py` alongside `tools/validate_state.py` in both jobs. Merged as `f985970`; exact-head CI passed **1,180 tests twice**, Ruff, mypy, dashboard JS, data integrity, and ROBASE Pricing Tests.
- **#392** — made the optional daily-chart shadow require a completed Chroma 7D refresh within 30 minutes and the daily chart archive within 24 hours, using workflow completion time. Stale optional shadows now skip instead of failing; production freshness gates are unchanged. Merged as `69861f2`; exact-head CI passed **1,180 tests twice** and ROBASE Pricing Tests.
- **#393** — added the offline RBLXValue Daily Weapon History run as a third chart-shadow prerequisite, requiring a successful run within 36 hours to match the scanner's Supreme snapshot freshness contract. Merged as `a061338`; exact-head CI passed **1,181 tests twice** and ROBASE Pricing Tests.
- **#394** — added a fail-closed live-scan preflight for the offline RBLXValue snapshot: official API source, exactly 214 weapon rows, Supreme non-loss-only attribution, RBLXValue Stability attribution, and a maximum age of 36 hours. It makes no API calls or ledger changes. Merged as `da9c0ac`; exact-head CI passed **1,182 tests twice**, Ruff, mypy, dashboard JavaScript, and data-integrity checks.
- **#395** — implemented a local, privacy-minimized read-only Telegram quarantine report. It lists all persisted IDs, attempted time/age, source and delivery path, context presence, and confirmed-alert-history overlap while excluding listing/owner URLs, source ad IDs, and message content. It never clears, resends, or writes state. Usage: `python -m tools.telegram_uncertain_report --directory data`. Merged as `9c516ce`; exact-head CI passed **1,187 tests twice**, Ruff, mypy, dashboard JavaScript, and data-integrity checks.
- **#396** — added a manual-only GitHub Actions workflow, `Telegram Uncertain Delivery Report (read-only)`, that fetches the three state files with `contents: read`, runs the sanitized report, and uploads a one-day artifact. It has no schedule, secrets, Telegram calls, or state writes. Merged as `3bdab68`; exact-head CI passed **1,188 tests twice**, Ruff, mypy, dashboard JavaScript, and data-integrity checks.
- Post-merge main CI after #396, run [#49144354862](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144354862), passed **1,188 tests twice**, Ruff, mypy, dashboard JavaScript, and data integrity. The subsequent documentation-only checkpoint update also passed main CI in [#49144627278](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144627278).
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

## Live incident and recovery checkpoint — 2026-12-13 18:10 UTC

- **Production scanner remains intentionally fail-closed; no fresh trade scan has been verified yet.** The latest offline RBLXValue snapshot was fetched at `2026-12-11T19:41:07Z`, approximately **46.5 hours old** at this checkpoint, beyond the 36-hour production limit. It contains 214 Supreme values and 212 Stability values; the source dataset was last updated Dec 9. Do not relax freshness or substitute stale values.
- The latest dedicated Chroma 7D snapshot is complete (222/222) but was fetched at `2026-12-13T14:07:05Z`, approximately **3.65 hours old**, beyond the 30-minute production limit. It cannot be used for live alerts until a new successful refresh publishes all 222 verified item pages.
- **PR #394 is merged** as `da9c0ac87a99ac92593c2dda907ba27c67a18867`. It adds a preflight before the Chroma refresh and scanner jobs. The first post-merge production scheduler run [#49142653961](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142653961) rejected the 46.1-hour RBLXValue snapshot (diagnostic age: 165,989 seconds), skipped the Chroma refresh and scanner jobs, and entered the normal ten-minute continuation path. This is the expected safe behavior: no stale-value scan was launched and no trade alert was sent.
- The automatic retry [#49144872774](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144872774) repeated the same safe preflight at 18:08 UTC: the offline snapshot was 167,243 seconds old, the scanner remained skipped, and the ten-minute continuation loop ran again. No API request or trade alert was produced.
- Exact-head PR #394 CI [#49142410107](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142410107) passed **1,182 tests twice**, Ruff, mypy, dashboard JavaScript, and data-integrity checks. Post-merge main CI [#49142654016](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142654016) independently passed the same **1,182 tests twice** and all checks.
- Post-merge main CI after #396 [#49144354862](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144354862) and the latest documentation-only main CI [#49144870878](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144870878) both passed **1,188 tests twice** with Ruff, mypy, dashboard JavaScript, and data integrity.
- RBLXValue collector failures [#49059611216](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49059611216) and [#49085169211](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49085169211) occurred before the API step because the temporary validator lacked its sibling `alert_freshness.py` import. **PR #391** has fixed both workflow jobs and passed exact-head CI; a natural post-fix collection is still required to prove the provider path and publish a fresh snapshot.
- The watchdog's 12-hour recovery-dispatch cooldown from run #49085169211 (08:05 UTC) expires at **20:05 UTC**. If the watchdog runs and its budget preflight still passes, it may dispatch the RBLXValue collector automatically. The next configured collector cron is **23:30 UTC**. Do not manually dispatch to force collection. If the provider returns HTTP 403, the owner must view the required ad manually and explicitly confirm the renewal input; no ad interaction is automated.
- The durable request ledger remains untouched: 30 stored historical timestamps, **0 requests in the rolling last 24 hours**, 30-request routine headroom, 60-request hard cap, and 30-request reserve. The latest recorded API request timestamp is 2026-12-12 00:51:28 UTC. No ledger reset, manual API call, or reserve use was made.
- A natural failed scanner run [#49118140525](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49118140525) exercised the failed-scan checkpoint path: checkpoint artifact validation passed and the persistence audit reported `unchanged` with no files updated. This confirms safe no-op handling, but the write path for a failure that actually changes a checkpoint remains unproven.
- The durable state branch currently contains **six** uncertain Telegram IDs and six matching context records (the prior checkpoint said five). None overlaps the confirmed alerted-ID set. All six remain quarantined and untouched; the new preflight does not change alert idempotency, offer dedupe, delivery state, or quarantine.
- The optional chart shadow remains gated on Chroma 7D <=30 minutes, daily chart archive <=24 hours, and RBLXValue Supreme <=36 hours. Production freshness requirements are unchanged.

## Remaining verification and work

1. **#245 — feed coverage:** keep auditing cursor boundaries, outages, backlog growth, and 24h expiry. Metrics improve observability but do not prove an external zero-miss guarantee.
2. **#326 — failed-scan persistence:** first natural failure [#49118140525](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49118140525) passed checkpoint validation; persistence audit was `unchanged` with no files updated. Safe no-op behavior is verified; the changed-checkpoint write path remains unproven until a natural failed scan produces a changed checkpoint. Do not induce one.
3. **#327 — RBLXValue budget warning:** one production warning is now confirmed and durably recorded at bucket 100; the collector stopped at 30/30 and preserved the reserve. Keep open: investigate the off-cron schedule event, observe the 80% bucket on a future natural cycle, and verify restart dedupe in production. Do not reset or manually spend the ledger.
4. **#328 — fallback scheduler:** no external service deployed. Cloudflare Workers Free is a researched candidate (encrypted secret binding and free Cron Triggers), but requires explicit approval and a test plan before account setup/deployment. cron-job.org PAT storage is not verified safe.
5. **#377 — Telegram stale marker:** separate feed age and scanner-observed latency are implemented; the proposed Telegram stale marker remains unimplemented until its threshold and wording are approved.
6. **#383 — ineligible-weapon weekly list:** #378 provides the formatter, but the weekly report intentionally has `CASH_FILTER=false` and tests forbid loading the cash catalogue in that mode. The safe path is a sanitized precomputed eligibility summary in state; do not bypass the existing test or enable the weekly workflow.
7. **#330 — public archive scope review:** remains open; no archive visibility, branch history, or production source policy was changed in this recovery work. Keep existing gates unchanged pending owner resolution. The weekly report remains disabled independently.
8. **Source canaries:** #386 is merged. Chroma.gg and RBLXValue required-field schema canaries and sanitized response fixtures are in place. Continue monitoring for real upstream layout changes; preserve the existing maintenance-alert cooldown.
9. **Scanner modularity:** continue one small behavior-preserving extraction per PR. Keep public entry points and workflow commands unchanged; run the full suite twice.
10. **Quarantined Telegram deliveries:** #395 implements the read-only report and #396 exposes it through GitHub Actions. On the repository's Actions tab, run `Telegram Uncertain Delivery Report (read-only)` and download the `telegram-uncertain-read-only-report` artifact (one-day retention). Six IDs and six context records are currently persisted, while an earlier checkpoint recorded five. Use the report for manual review only; preserve all six and do not clear or resend without positive delivery evidence.
11. **Documentation:** #385 consolidated the history. This file is the single canonical checkpoint; historical stacked checkpoints are archived under `docs/archive/`; `PROJECT_STATUS.md` is only a compatibility pointer.
12. **Coordination board:** #325 received a refreshed 2026-12-13 task table, production state, handoffs, and risks.
13. **Code quality and planned features:** expand mypy/Ruff module by module without mass reformatting. `market_intelligence/` is not yet wired into production; any integration must start in feature-flagged shadow/report-only mode. Telegram search and buy→swap→sell suggestions must use only verified data and the offline Supreme snapshot.

## Safety reminders

- Never induce a live failure or manually dispatch RBLXValue just to test a notification.
- Never reset the rolling API ledger.
- Never clear or resend any uncertain Telegram delivery; all six currently persisted IDs remain quarantined.
- Never enable the weekly report or external scheduler as a side effect of documentation work.

## RBLXValue schedule clarification — 2026-12-13 18:24 UTC

- The active collector workflow is `.github/workflows/rblxvalue-daily-history.yml`; its configured cron is `30 11,23 * * *` UTC. In Algeria (UTC+1), the intended collection starts are **12:30 and 00:30 (next calendar day)**, approximately 12 hours apart. The workflow comment states that the provider generally refreshes around 00:00/12:00 Amsterdam and the collector is intentionally offset by 30 minutes in winter.
- These are configured start times, not completion guarantees: GitHub scheduled events can be delayed, and a scheduled run can fail before publishing a new snapshot. Operational recovery must be based on the latest successful archive commit and `fetched_at_utc`, not the cron expression alone.
- Recommended human review windows in Algeria are **13:00–13:30** and **01:00–01:30**, allowing time for collection, validation, persistence, and archive. A missed/failed run does not authorize a manual dispatch, ledger reset, reserve use, or relaxation of the 36-hour freshness gate.
- Current inspection confirms the workflow is enabled and still has the twice-daily cron. No claim is made here that the next scheduled collection has succeeded; verify its run and the published snapshot before treating RBLXValue as fresh.
