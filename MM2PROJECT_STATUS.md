# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-28 01:34 Algeria / 00:34 UTC
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Main SHA before this checkpoint update:** `756127d2437f4043233f2012448a04e1be337bed`


## Current operational state — 2026-12-28 00:34 UTC

- **Scanner recovery is not verified.** Latest scheduled scan [#52195741011](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195741011) correctly failed closed at the RBLXValue offline-snapshot gate: the snapshot on `robase-daily-history` is still from `2026-12-26T05:57:24.966109Z`, has 214 mapped weapon rows, 214 Supreme values, and 212 Stability values, and is older than the 36-hour maximum. No Chroma refresh, live scan, or Telegram trade alert ran in that chain.
- RBLXValue breaker state: schema-v3 HTTP 403, automatically blocked until `2026-12-28T06:04:33Z`. The user confirmed viewing the provider ad, but the manual `workflow_dispatch` with `confirm_ad_renewal=true` remains unexecuted. Do not clear the breaker outside that guarded workflow step.
- Rolling request budget at last ledger inspection: 2 timestamps in the rolling 24-hour window; 28/30 normal requests remain. The 30-request hard reserve is untouched. Automatic recovery watchdog correctly refused a full refresh dispatch because it requires 30 available routine requests. Never reset or bypass the ledger.
- The scheduler retry guard is live on main. It exposes `rblx_snapshot_fresh=true` only after the offline RBLXValue freshness gate passes, and requires that output before continuing a refresh-failure loop. Production run #52195741011 confirms the stale snapshot is still rejected; the guard prevents futile retry chaining.
- The main CI run [#52195673983](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195673983) passed on commit `756127d`; run [#52195328224](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195328224) also passed 1,234 tests twice plus Ruff, mypy, dashboard JavaScript, and Cloudflare fallback scheduler checks.
- **Watchdog checkout fix is now production-verified.** Workflow-run watchdog [#52195424255](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195424255) executed `.github/workflows/watchdog.yml@refs/heads/main` at commit `52610b4`, not the upstream scanner's old SHA. It correctly detected the last successful scan was 393.6 minutes old and sent a stale-scan alert. This was a genuine prolonged scan outage, not the earlier false positive caused by the 20-minute threshold and stale checkout.
- No trade valuation gates, Chroma 7D price rules, Supreme non-loss rules, Stability floor, Telegram deduplication, or uncertain-delivery records were modified by the scheduler retry fix or this documentation update.

## Non-regression rules

- Cash price = Chroma.gg Price (7d) only; at least 3 completed sales; at least $2 conservative cash profit; no additional margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing or unknown fails closed. No give-side Stability filter.
- Cash scanning makes zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue cap: at most 60 HTTP attempts per rolling 24h across all workflows, including retries. No reserve is subtracted. Never reset the ledger or bypass its persisted count.
- Never guess missing, expired, unmapped, unsupported, or under-sampled prices. Exact catalogue: 222 items (214 weapons; 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve every persisted uncertain Telegram delivery and its context; never clear or blind-resend. The latest verified production checkpoint records nine quarantined Telegram deliveries; preserve all nine until individually verified.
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

## Production recovery verification — 2026-12-14 10:27 UTC

- Mainline at inspection: `4ec610f9f06c09c4d69bdbb3df938f45dbc607e0`. This is a live operational checkpoint; earlier incident text above is historical and must not be read as the current production state.
- **Live scanner recovered.** Scheduler chain [#49261717338](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49261717338) completed successfully: 16/16 scan cycles, scanner job success, durable state persistence success, and ten-minute continuation success. Durable `last_successful_scan` is `2026-12-14T10:16:37.935005Z`. The next chain [#49263543841](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49263543841) had passed both freshness preflights and was in its scanner job at 10:27 UTC; do not mark that in-progress run complete.
- Persisted metrics for Dec 14 through the completed scan: **737 scan cycles, 29 Telegram alerts accepted, 0 scan failures, and 0 live RBLXValue requests**. These are cumulative day metrics, not a claim that every one of the 29 alerts is a distinct first-time opportunity.
- The completed scan log confirms exact identity coverage 214/214, eight non-weapons excluded, zero raw duplicate feed records, complete pagination with seen-boundary reached and one bounded lookahead page, and zero pending backlog. Six uncertain Telegram deliveries remained quarantined. Unsupported `Checker` identity and unverified `Chroma Raygun` pricing were rejected fail-closed.
- Chroma snapshot: fetched `2026-12-14T10:10:42Z`, complete 222/222 rows; scanner loaded 222 exact rows, 201 verified and 21 unverified, with no expired rows. Unverified prices remain ineligible.
- RBLXValue snapshot: fetched `2026-12-14T02:34:26.904225Z`; source dataset updated `2026-12-14 00:02:27`; 214/214 exact weapon mappings, 214 Supreme values, 212 Stability values, zero unmapped. It was about 7.9 hours old at this checkpoint and within the 36-hour freshness gate.
- RBLXValue collector runs [#49180244615](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49180244615) (workflow_dispatch) and [#49199270444](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49199270444) (schedule) each consumed 12 HTTP attempts and succeeded. The latter's budget notifier recorded a sent 80% warning: persisted state says 24/30 requests, bucket 80, Telegram message ID 13296, and no pending delivery. The durable ledger has 24 timestamps, leaving six routine requests; the 30-request reserve remains protected.
- The scheduled collector event [#49199270444](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49199270444) began at 02:33 UTC, not at the configured 11:30/23:30 UTC slot. This off-cron timing and production restart-dedupe observation remain open under #327. Given 24/30 requests and two observed 12-attempt successful collections, a further full collection before old timestamps expire may be unable to complete; allow the guard to stop safely. **Do not manually dispatch, reset the ledger, spend the reserve, or weaken the 36-hour gate.**
- Alert-age observations for the 29 Dec 14 records: feed-first-seen to accepted alert median 32 seconds, average about 216 seconds, maximum 2,145 seconds. Scanner-first-seen to accepted alert median 1 second, average about 480 seconds, maximum 8,362 seconds. The latter metric measures time since first observation, including time an offer may have remained unqualified; it is not pure Telegram send latency. Keep #245 open for feed coverage and end-to-end delay analysis.
- PR #397's exact-head CI run [#49146668200](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49146668200) passed the full isolated test suite twice, dashboard JavaScript validation, repository-wide Ruff, and configured mypy. PR #397 was subsequently merged after its exact-head CI passed; the documentation-only change did not alter production behavior.
- **Request-count sanity check:** the published snapshot records `source_total_items=1091`. With `PAGE_SIZE=100`, the collector correctly makes 11 `/items` page requests plus one `/meta` request = 12 HTTP requests per successful collection. The 214 figure is the supported weapon subset, not the full API dataset. Therefore 12 requests per run is expected, not evidence of retry amplification.
- **Exact current Chroma weapon eligibility:** intersecting the 222-row Chroma snapshot with the 214-entry exact weapon identity map yields 214/214 matched. Using `cash_price_usd` from Chroma.gg 7D and `selected_marketplace_sold_7d` (not aggregate `sold_7d`), **185/214 weapons currently pass both gates**. Twenty weapons have no usable Chroma price; 29 have fewer than three selected-marketplace 7D sales, with 20 in both groups and nine priced but under-sampled. This supersedes older snapshot counts above; no gate was relaxed.
- **Stability gate code-path audit:** production scan logs confirm `CASH_FILTER=true`. That path uses `evaluate_cash_listing` / `_prepare_cash_listing_item`: every received weapon must have one of `Rising`, `Overpaid for`, `Doing well`, `Improving`, or `Stable`; missing/unknown or weaker labels fail closed. Given-side Stability is not filtered. The separate Demand threshold in legacy `evaluate_listing` is not the production Cash path. The same received-side rule is covered by the merged #354 cash-safety tests.
## Follow-up live scan — 2026-12-14 10:34 UTC

- Scheduler chain [#49263543841](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49263543841) completed successfully after the prior checkpoint: 16/16 scanner cycles, scanner job success, state persistence success, and ten-minute continuation/next-dispatch success. Durable `last_successful_scan` advanced to `2026-12-14T10:33:30.419263Z`.
- This run sent zero new alerts because no offer passed every gate during its 16 cycles; it did not fail or defer any alert. Feed pagination was complete (13 pages / 260 posts in the deepest cycle), seen boundary reached with one bounded lookahead, 214/214 identity coverage, eight non-weapons excluded, zero raw duplicates, zero pending backlog, and six uncertain deliveries preserved.
- Updated Dec 14 durable metrics: **753 scans, 29 alerts accepted, 0 scan failures, 0 live RBLXValue requests**. Watch index 4,873; oldest watch age 629 minutes. The 29 alert total is cumulative for the day; this particular run had zero new qualifying offers.
- The scheduler continuation job itself completed successfully and dispatched the next chain. This confirms the ten-minute loop continued after the recovered production scan.
## Rolling-budget catch-up — 2026-12-14 11:26 UTC

- PR #401 merged as `ee959ebcef584035e648bee2b452aebb7390f5a3`. The collection-level budget preflight is live.
- Push-triggered collector run [#49275121721](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49275121721) restored the existing 24/30 ledger, made exactly one /meta request, found only five routine requests left for eleven required item pages, and refused pagination. The ledger was persisted successfully at 25/30; the 30-request reserve was not touched. This is an intentional safe deferral, not an API failure.
- The ad-renewal check found no persisted HTTP 403 breaker and emitted no manual-ad requirement. No manual action or credential reset is indicated by this run.
- To recover the next complete collection after the first 12-request batch expires at `2026-12-14T23:41:35Z`, this branch shifts the evening cron from 23:30 to 23:45 UTC (00:45 Algeria); the morning 11:30 UTC (12:30 Algeria) slot remains unchanged. This preserves roughly 12-hour provider coverage while avoiding a start eleven minutes before the first batch expires.
- The normal 30-request cap and protected 30-request reserve remain unchanged. Do not manually dispatch, reset the ledger, or spend reserve requests.

## Final implementation and production checkpoint — 2026-12-14 11:38 UTC

### Merged production improvements
- PR #399 (`b66b82864307dab69069eca8441e8e648f8b723c`): sanitized, price-free Chroma weapon eligibility sidecar, exact 214/222 validation, duplicate-name disambiguation, stale/fingerprint checks, and read-only weekly report consumption. Weekly workflow remains disabled.
- PR #400 (`299c04ceb5a35bd419518da5f4247c380f183143`): scheduler Chroma freshness preflight tightened to 25 minutes, leaving a five-minute handoff buffer before scan.yml's independent 30-minute gate. The 15-minute post-refresh verification remains unchanged.
- PR #401 (`ee959ebcef584035e648bee2b452aebb7390f5a3`): collection-level RBLXValue capacity preflight after /meta; it refuses item pagination if all pages cannot fit within the routine rolling budget.
- PR #402 (`dd839ba06f2f21ff4959139fa6cd7d8dfcfad28d`): RBLXValue schedule is now 11:30 and 23:45 UTC (12:30 and 00:45 Algeria), moving the evening collection beyond the oldest current request batch expiry. Exact-head CI passed.
- PR #397 and #398 are also merged; #397 refreshes the Algeria-local timing/production checkpoint and #398 clarifies the production margin override is 0.0.

### Current verified production state
- Main CI after PR #402 [#49276323391](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49276323391) passed full isolated tests twice, Ruff, configured mypy, dashboard JavaScript, and data-integrity checks.
- Latest completed live scan [#49270315972](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49270315972): 16/16 cycles, state persistence succeeded, `last_successful_scan=2026-12-14T11:13:46.191468Z`. Dec 14 metrics then: 801 scans, 31 accepted Telegram alerts, zero scanner failures, zero live RBLXValue requests. That run found no newly qualified offer; no alert was expected.
- A Chroma handoff race was observed in run [#49273383418](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49273383418): scheduler's old 30-minute preflight passed, but the oldest item page crossed 30 minutes during job handoff and scan.yml correctly rejected it. PR #400 fixes this by refreshing at 25 minutes; freshness requirements were not weakened.
- The first post-fix Chroma refresh [#49274989800](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49274989800) was still in progress at this checkpoint. Scheduler chain [#49274946815](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49274946815) was waiting for its completion; a second chain [#49275121647](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49275121647) was pending. Do not claim a new successful scan or eligibility sidecar publication until these runs complete.
- Last published Chroma snapshot: complete 222/222, fetched `2026-12-14T10:56:51Z`; 214 exact supported weapons, 185 currently passing verified Chroma 7D price + minimum-three-sale gates.
- RBLXValue snapshot: fetched `2026-12-14T02:34:26.904225Z`; 214 Supreme values, 212 Stability values, zero unmapped. Within the 36-hour freshness gate.
- Rolling RBLXValue ledger is 25/30; the 30-request reserve is untouched. 80% warning message ID 13296 was sent and persisted. PR #401's push-triggered collector run [#49275121721](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49275121721) consumed one /meta request, found five routine requests for eleven pages, and refused pagination. This is a safe budget deferral, not a 403/ad-renewal block; the breaker check found no persisted HTTP 403 state.
- Six uncertain Telegram deliveries remain quarantined with their context; none was cleared or resent.

### Remaining external/operational acceptance
- #245: internal feed pagination and candidate accounting are instrumented, but an independent external zero-silent-drop proof remains unavailable.
- #326: do not induce a live scan failure; wait for a natural failure to verify the changed-checkpoint write path.
- #327: 80% warning is confirmed; 90% and restart/pending-delivery deduplication still lack natural production observation. No manual dispatch or ledger reset.
- #328: independent fallback scheduler is not deployed; external account/service setup requires owner approval.
- #377: Telegram stale-marker threshold and wording remain unapproved.
- #383 is closed: sanitized summary implementation merged, but weekly report workflow remains disabled.

### Non-regression
- Cash prices remain Chroma.gg Price (7d) only; at least three completed sales; at least $2 conservative profit; no extra production margin gate.
- Same-offer Supreme value_source_b remains non-loss; received-side Stability must be Stable or better; missing/unknown fails closed.
- Cash scanner makes zero live RBLXValue requests. Never guess prices or identities.
- Preserve six uncertain Telegram deliveries. Never reset the rolling ledger, exceed the 30-request routine cap, or touch the 30-request reserve.


## Live validation follow-up — 2026-12-14 11:55 UTC

### Post-checkpoint production evidence
- The post-PR #400 Chroma refresh [#49274989800](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49274989800) completed successfully. Its validator confirmed an exact, complete **222/222** catalogue, all item pages no older than 15 minutes, Chroma.gg Price (7d) as the only price basis, and **192 cash-eligible rows** at refresh time.
- Scheduler chain [#49274946815](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49274946815) completed all 16 scan cycles, persisted state, and continued the ten-minute loop. The first post-refresh scan delivered **four accepted Telegram trade alerts** (three in its first cycle and one in a later cycle); subsequent cycles classified already-alerted listings without resending. Six uncertain historical deliveries remained quarantined.
- The following scheduler chain [#49275121647](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49275121647) also completed 16/16 cycles and all jobs succeeded. Its latest durable `last_successful_scan` is **2026-12-14T11:52:20.920617Z**. It produced zero new alerts because no offer met every gate in that run; this was not a scanner failure.
- The latest run retained 214/214 exact weapon identity coverage, eight non-weapons excluded, zero raw duplicate feed records, complete pagination with seen-boundary and one bounded lookahead page, zero pending backlog, and zero live RBLXValue requests. The offline RBLXValue snapshot was fetched at 02:34:26Z and supplied 214 Supreme values / 212 Stability values.
- Both post-refresh scheduler chains had successful scanner, persistence, and continuation jobs. The latest mainline CI for PR #403 [#49277272721](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49277272721) also succeeded.

### Issue synchronization
- #245 updated with the post-refresh live evidence; external zero-silent-drop proof remains open.
- #327 corrected to the merged collector schedule: **11:30 and 23:45 UTC** (12:30 and 00:45 Algeria). Its prior 23:30 UTC schedule text is superseded. The durable request ledger was 25/30 at the last verified checkpoint; 30 reserve requests remain protected. 90% warning and restart/pending-delivery deduplication still await natural observation.

### Remaining work — no unsafe shortcuts
- Continue #245 coverage observations across feed boundaries, outages, backlog growth, and 24-hour watch expiry; do not claim an external zero-miss guarantee.
- Keep #326 open until a natural failed production scan exercises a changed checkpoint; never induce a live failure.
- Keep #327 open until natural 90% warning and restart/pending-delivery recovery are observed; never manually dispatch or reset/spend the ledger.
- #328 still requires an owner-approved free independent scheduler design and deployment; native GitHub cron remains primary.
- #377 remains proposal-only until its staleness threshold and Telegram wording are approved.
- Preserve all six uncertain Telegram deliveries. Do not clear or blind-resend them.


## Latest operational follow-up — 2026-12-14 17:03 UTC

- Latest successful scheduler chain [#49336780195](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49336780195) completed Chroma freshness preflight, all 16 scan cycles, durable state persistence, and ten-minute continuation. The verified durable timestamp is `last_successful_scan=2026-12-14T16:56:15.721388Z`.
- The scan logs show complete pagination, seen-boundary reach plus one bounded lookahead page, 214/214 exact weapon identity coverage, eight non-weapons excluded, zero raw duplicate feed records, zero pending backlog, six uncertain deliveries preserved, and zero live RBLXValue requests. No offer passed every Cash gate during this chain, so no new alert was expected.
- The latest Chroma refresh [#49336847400](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49336847400) completed successfully at 16:48 UTC: 222/222 rows, zero failures, 192 cash-eligible items, Chroma.gg Price (7d) only, all item pages <=15 minutes old.
- A newer scheduler chain [#49341405211](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49341405211) had passed its Chroma freshness preflight and was in its scanner job at 17:01 UTC. Its completion is not asserted here.
- Current archived RBLXValue snapshot remains fetched at `2026-12-14T02:34:26.904225Z` (dataset update `00:02:27`), containing 214 Supreme values and 212 Stability values. It remains inside the 36-hour production gate. PR #402 merged at 11:31 UTC, after that day's 11:30 UTC collector slot; the next scheduled collection is 23:45 UTC / 00:45 Algeria. Do not manually dispatch to compensate for the already-passed slot, reset the ledger, or spend reserve requests.
- PR #404 merged as `c7be87d1c0dcd06fb01ce9a82263730aa9b2e0fc`. Its main CI [#49342149922](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49342149922) passed **1,197 tests twice**, dashboard JavaScript validation, repository-wide Ruff, stricter Ruff checks, and mypy across five typed modules.
- Issue #245 now includes the post-refresh four-alert delivery evidence and the latest 16-cycle observation. Issue #327 now records the corrected schedule and explains why the first revised 11:30 UTC slot was missed after the merge; both remain open for their outstanding natural-production acceptance checks.


## Latest production checkpoint — 2026-12-15 12:01 UTC

### Mainline and CI
- Main: `07b85aa167f521601c20af43d85a693f5ad1f9e3` (PR #406, RBLXValue schedule/manifest/test alignment).
- Post-merge main CI [#49534846109](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49534846109) passed the full isolated suite twice, Ruff repository checks, strict typed-module Ruff, mypy, and dashboard JavaScript validation.
- PR #406's exact-head scanner tests and ROBASE Pricing Tests both passed before merge.

### Latest Chroma 7D data
- Refresh [#49531538974](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49531538974) succeeded at `2026-12-15T11:51:46Z`.
- All 222 exact ROBASE item pages were checked and published; every page was within the 15-minute freshness gate. The refresh reported 222 unchanged rows and zero failures.
- Cash catalogue summary: 201 verified rows with a positive Chroma.gg Price (7d), 21 with no usable 7D price, and 192 total rows passing the minimum-three-completed-sales sample gate. These are catalogue-row counts; the scanner independently excludes eight non-weapons from its 214-weapon identity set.
- No alternative marketplace price, estimated price, or fallback was used.

### Post-refresh live scanner evidence
- Scheduler chain [#49531501447](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49531501447) completed successfully with 16/16 scan cycles and durable state persistence. Persisted `last_successful_scan=2026-12-15T11:59:56.613409Z`.
- The scanner restored the 11:51 Chroma snapshot and passed the 222/222 freshness preflight. It loaded the offline RBLXValue archive (214 Supreme values, 212 Stability values) without any live RBLXValue requests.
- First cycle pagination: 11 pages / 220 API posts, complete=true, seen boundary reached, one bounded lookahead page, zero raw feed duplicates. Identity map 214/214, eight non-weapons excluded, pending backlog 0.
- One Cash opportunity was accepted by Telegram: listing `ad2c172a4605315c117dd0fa`, conservative profit **$2.19**, Telegram message_id **13424**. The listing ID is persisted in `data/alerted.json`; later observations classified it as already alerted, with no duplicate send.
- A separate price-maintenance message was accepted (message_id 13423), accurately reporting 201 verified / 21 unverified catalogue rows.
- Seven offers in the first cycle were excluded for unvalued or unmapped items. The 214/214 canonical weapon identity map remained complete; these offer-level exclusions are not evidence of missing catalogue weapon identities.
- The seven uncertain Telegram delivery IDs and all contexts remain in the durable state branch. Never clear or blind-resend them.

### RBLXValue freshness — outstanding
- The public RBLXValue site reports values updated on **15 December 2026** and an approximately 12-hour refresh cadence: https://rblxvalue.com/.
- The project's offline archive is still `fetched_at_utc=2026-12-14T02:34:26.904225Z` (dataset update `2026-12-14 00:02:27`). It was approximately 33.4 hours old at the latest scan and remains inside, but close to, the 36-hour fail-closed gate. The gate expires around **2026-12-15 14:34 UTC / 15:34 Algeria** if no newer snapshot is published.
- The durable rolling ledger has 25 recorded requests and was last updated `2026-12-14T11:24:32Z`; all entries had aged out of the rolling 24-hour window by the Dec 15 11:52 UTC inspection. This was read-only verification; no API request, ledger reset, or reserve use occurred.
- PR #406 moved the ordinary twice-daily collector schedule to **12:15 and 00:15 UTC** (**13:15 and 01:15 Algeria** in winter) and aligned the generated manifest and regression test. The next expected run is 12:15 UTC / 13:15 Algeria on Dec 15. Verify the actual scheduled run and newly published `fetched_at_utc`; merging the schedule does not itself refresh the archive.
- Do not manually dispatch the collector or spend the 30-request reserve. If no fresh archive is published before the 36-hour gate expires, the scanner must fail closed.

### Remaining open acceptance
- #245: internal pagination/candidate accounting is instrumented, but external zero-silent-drop proof remains unestablished. Continue observing feed boundaries, outages, backlog, and 24-hour expiry.
- #326: changed-checkpoint write path still awaits a natural failed production scan; do not induce one.
- #327: 80% budget warning is confirmed; 90% warning, restart deduplication, and pending-delivery recovery still need natural observation.
- #328: independent fallback scheduler remains undeployed pending owner-approved free scheduler design/deployment.
- #377: stale-marker threshold and Telegram wording remain unapproved.
- The two BloxSwaps `itemDetailsId` values in the earlier maintenance alert were not present in the latest completed scan logs; absence from one feed window does not prove they are resolved. Keep them eligible for recheck and never guess names or values.


## Metadata-aware RBLXValue collection gate — 2026-12-15 12:28 UTC

- **PR #408 is merged** as `786327d7a2617a98323fee254b1a9651d5d9bfe5`. The collector now compares the live authenticated `/v2/meta` `last_updated` and `totals.items` with the prior validated 214-weapon snapshot. It skips `/v2/items` pagination only when both match.
- The `/v2/meta` HTTP attempt is still reserved and persisted before network I/O in the rolling ledger. If either source timestamp or total count changes, the full item pagination path runs after the existing capacity preflight.
- The prior archive must be structurally valid with exactly 214 item rows. If its source item count is missing, the collector does not skip; if the snapshot is malformed or incomplete, it fails closed. The 30-request routine cap, 60-request hard ceiling, and protected 30-request reserve are unchanged.
- Exact-head PR CI passed **1,200 tests twice**, repository-wide Ruff, strict typed-module Ruff, mypy, dashboard JavaScript, and ROBASE Pricing Tests (runs [#49539404022](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49539404022) and [#49539403766](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49539403766)).
- Merge push automatically started RBLXValue collector run [#49539793008](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49539793008). It completed successfully: 12 HTTP requests, exact 214-weapon mapping, 214 Supreme values, 212 Stability values, no missing/ambiguous identities, and the archive job published the new snapshot.
- Published archive now has `fetched_at_utc=2026-12-15T12:27:47.737994+00:00`, provider `dataset_last_updated=2026-12-15 12:02:30`, 214 item rows, 214 Supreme values and 212 Stability values. The manifest now reflects `12:15` and `00:15` UTC / `13:15` and `01:15` Algeria. The 36-hour production freshness gate remains unchanged.
- The rolling request ledger now has 12 timestamps for `RBLXValue Daily Weapon History`, updated at `2026-12-15T12:27:47.581824+00:00`; 18 routine requests remain, with the 30-request reserve and 60-request hard ceiling untouched.
- This was a merge-triggered `push` event, not proof that the 12:15 UTC scheduled event ran. Do not manually dispatch or make API requests outside the workflow. The new archive itself is verified and fresh.
- The latest state branch still preserves all **seven** uncertain Telegram delivery IDs and their matching contexts. Do not clear or resend them.
- The two BloxSwaps `itemDetailsId` values `cmazobvft0044nu70bs6aukrr` and `cmazobvpb00bgnu70lyj4k41r` remain absent from the last persisted 994-entry catalogue. The active scanner run has not yet published a newer state snapshot; absence from one feed window is not proof of resolution.
- Latest Chroma refresh [#49536975353](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49536975353) succeeded: all 222/222 exact item pages were refreshed within 15 minutes, 192 weapons pass the minimum-three-sale sample gate, all 222 rows were unchanged in value, and the dedicated `robase-prices` snapshot was published.
- Scanner chain [#49536918876](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49536918876) completed 16/16 cycles and durable state persistence. Persisted `last_successful_scan=2026-12-15T12:31:31.220295+00:00`; pagination was complete with seen-boundary reach and one bounded lookahead, identity coverage 214/214, eight non-weapons excluded, zero raw duplicate records, zero pending backlog, and zero live RBLXValue API requests. No offer met the Cash gates in this batch, so no trade alert was sent.
- This scan started before the new RBLXValue archive was published and loaded the prior Dec 14 snapshot (about 33.95h old during its last cycle, still below the 36h gate). Do not claim it used the new Dec 15 archive; subsequent scans will restore the newly published snapshot.

### Remaining acceptance gates

- **#245 feed coverage:** internal pagination/accounting is instrumented; external zero-silent-drop proof remains unestablished.
- **#326 failed-scan checkpoint:** integration tests pass; wait for a naturally occurring failed production scan to verify the workflow write path. Never induce failure.
- **#327 API budget:** 80% warning is confirmed; 90% warning, restart deduplication and pending-delivery recovery still require natural production observation.
- **#328 independent scheduler:** no independent free scheduler is deployed; do not add a paid service or external secret without owner approval.
- **#377 stale-offer marker:** threshold and exact Telegram wording still require owner approval; do not change alert behavior speculatively.


## RBLXValue ad-renewal report and evening production check — 2026-12-15 21:08 UTC

- The owner reports that RBLXValue access had stopped and that they completed the provider's manual ad-view step at approximately 21:08 UTC / 22:08 Algeria. This is a user-reported action; the provider's renewed access is **not yet confirmed** until a subsequent collector run succeeds.
- Read-only inspection of `robase-daily-history` confirms the latest validated archive remains `fetched_at_utc=2026-12-15T12:27:47.737994+00:00`, with provider `dataset_last_updated=2026-12-15 12:02:30`, 214 mapped weapon rows, 214 Supreme values and 212 Stability values.
- The rolling request ledger remains at 12 recorded requests, last updated `2026-12-15T12:27:47.581824+00:00`; the 30-request routine cap, 60-request hard ceiling, and protected 30-request reserve are unchanged. No API request or ledger mutation was made during this inspection.
- No `data/api_key_blocked.json` breaker file is present on the archive branch. Therefore there is no persisted HTTP 403 breaker to clear; do not run the ad-renewal confirmation path merely to remove a nonexistent breaker.
- The scheduled watchdog run [#49582992290](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49582992290) completed successfully at 15:59 UTC. It confirmed `rblxvalue-daily-history.yml` and the other scheduled workflows are active. Its stale-RBLX recovery step observed the last successful collector workflow was only 210 minutes old (inside its 15-hour recovery window), so it correctly did not dispatch another collector.
- Latest fully completed scanner chain [#49644920642](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49644920642) completed scan, durable state persistence and ten-minute continuation successfully. It restored the offline RBLXValue snapshot at age about 8.5 hours, with 214 Supreme / 212 Stability values and zero live RBLXValue requests. The scanner log confirms complete pagination, seen-boundary reach, one bounded lookahead page, 214/214 identity coverage, eight non-weapons excluded, zero raw feed duplicates, zero pending backlog, and all seven uncertain Telegram deliveries preserved. No offer passed all Cash gates in that chain, so no trade alert was due.
- The next chain [#49646922921](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49646922921) was still running at this checkpoint; do not claim it completed.
- Main CI after documentation PR #409 [#49543766563](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49543766563) passed.
- The next ordinary RBLXValue collector slot is **2026-12-16 00:15 UTC / 01:15 Algeria**. The owner-viewed ad step occurred before that slot. Verify the actual scheduled collector event, HTTP result, persisted ledger, and archive publication before claiming access was restored. If the collector returns HTTP 403, preserve the breaker and follow the workflow's explicit owner-confirmed renewal path; never automate ad interaction.
- Do not manually dispatch the collector to compensate for the earlier missed scheduled slot, do not clear a breaker without a persisted HTTP 403 plus owner confirmation, and never reset the ledger or touch the protected reserve.


## Evening production and governance checkpoint — 2026-12-15 22:55 UTC

### Merged documentation and CI
- PR #410 is merged as `66421061210863c4a3535b532ae98b86bc42c9b9`. Its exact-head CI run [#49648069319](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49648069319) passed the full isolated suite twice, dashboard JavaScript validation, repository-wide Ruff, stricter typed-module Ruff, and mypy. It made documentation-only changes.
- Post-merge main CI [#49671158806](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49671158806) was queued at the time of this checkpoint; do not report it as passed until it completes.
- The main branch is currently reported by GitHub as `protected=false`. No branch protection / required status checks are active. This is an owner-level repository setting; the available repository actions here are read-only for branch protection. Do not claim CI is enforced as a merge gate.

### Latest verified production scan and Chroma refresh
- Scheduler chain [#49666534198](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49666534198) completed scanner, persistence, and continuation jobs successfully.
- The run loaded the Dec 15 offline RBLXValue snapshot fetched at `2026-12-15T12:27:47.737994Z` (about 10.4 hours old at scan time): 214 Supreme values, 212 Stability values, exact 214/214 identity mapping, and zero live RBLXValue requests during Cash scanning.
- One qualifying Cash offer was delivered immediately and accepted by Telegram: conservative profit **$2.60**, message_id **13471**. Later scan cycles classified the offer as already alerted, with no duplicate delivery.
- Pagination completed with seen-boundary reach and one bounded lookahead page; weapon identity coverage remained 214/214, eight non-weapons were excluded, raw duplicate feed count was zero, pending backlog was zero, and all seven uncertain Telegram deliveries remained quarantined with context.
- No additional offer qualified during the rest of that chain; this is not a scan failure.
- Chroma 7D refresh [#49668412216](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49668412216) completed successfully and validated/published all 222 item pages.
- A newer scheduler chain [#49668356673](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49668356673) passed both freshness preflight gates, restored the offline Supreme snapshot and began its scanner job; its completion and durable state write were still pending at the checkpoint.

### RBLXValue manual ad-view and next natural collection
- The owner reports completing the required human ad-view step after RBLXValue access had stopped. This is not proof that the provider API has resumed.
- The last published archive remains `fetched_at_utc=2026-12-15T12:27:47.737994Z`, with provider dataset timestamp `2026-12-15 12:02:30`, 214 Supreme values, and 212 Stability values.
- The rolling ledger remains at 12 requests, last updated `2026-12-15T12:27:47.581824Z`; the normal cap is 30, hard ceiling 60, and protected reserve 30. No request, ledger reset, or reserve use was made in this verification.
- No persisted `data/api_key_blocked.json` HTTP 403 breaker file is present. Do not invoke the manual-confirmation clearing path unless a real persisted HTTP 403 exists.
- The next configured collector slot is **2026-12-16 00:15 UTC / 01:15 Algeria**. Verify the actual `schedule` event, HTTP result, ledger persistence, and archive publication before claiming renewed API access. Do not manually dispatch to compensate for a missed slot.

### Remaining acceptance and governance
- **#245 feed coverage:** recent live alert deliveries are confirmed, but the independent external zero-silent-drop guarantee remains unproven.
- **#326 failed-scan checkpoint:** integration tests and safe no-op behavior pass; a natural production failure that actually changes an allowlisted checkpoint is still required to prove that write path. Never induce a live failure.
- **#327 API budget:** 80% notification was observed; 90% notification, restart deduplication, and pending-delivery recovery still require natural production observation.
- **#328 independent scheduler:** no independent free scheduler is deployed; owner approval/design and deployment are still needed. GitHub cron remains primary.
- **#377 stale-offer marker:** closed after PR #412 added a display-only 12-hour warning based solely on valid source `posted_at`; missing/malformed/future timestamps are omitted, and qualification/delivery behavior is unchanged.
- **#339 repository guidance:** merged with `SECURITY.md`, `CONTRIBUTING.md`, and live workflow/Python/Ruff badges. No LICENSE file was added; no license grant is published pending owner choice.
- **Branch governance:** enable an appropriate `main` ruleset/branch protection with required CI checks and no force pushes. The repository currently reports `protected=false`; this could not be changed using the available read-only settings access.
- Preserve all seven uncertain Telegram deliveries; do not clear or blind-resend them.


## Production closeout checkpoint — 2026-12-16 00:35 Algeria / 2026-12-15 23:35 UTC

### Merged improvements since the prior checkpoint
- **PR #410** merged: recorded the owner-reported RBLXValue ad-view action and verified archive/ledger state without claiming API access had resumed.
- **PR #411** merged: added the production alert, source, and governance evidence to this canonical checkpoint.
- **PR #412** merged as `66283a1884511bdf0aa4cae740dbbc41e163e741`: added the advisory Telegram `OLDER OFFER` marker for source `posted_at` age >=12 hours. It never falls back to scanner first-seen, and omits missing, malformed, or future timestamps. No qualification, value, pricing, ranking, dedupe, or delivery-time rule changed. Issue #377 is closed.
- **PR #339** merged as `468afbba51e0366ae1dca02fd4675ba13778a595`: added `SECURITY.md` and `CONTRIBUTING.md`, removed the stale hardcoded test-count badge, retained live badges, and deliberately removed the proposed MIT LICENSE. Exact-head CI [#49673019324](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49673019324) passed all checks. There is no license grant published; do not assume public availability grants reuse rights.
- **Main CI after PR #412** [#49672919286](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919286) passed the full suite twice, dashboard JS, Ruff, strict Ruff checks, and mypy. **ROBASE Pricing Tests** [#49672919407](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919407) also passed.
- PR #412 exact-head scanner CI [#49672458154](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672458154) passed with **1,206 tests per pass**, plus Ruff, mypy, dashboard JS and data-integrity validation; its ROBASE Pricing Tests [#49672458148](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672458148) passed.
- **PR #413** merged as `1f8d2a1da533b5d4ed61143a7291e92b765be725`: added `tools/offer_staleness.py` to strict Ruff and mypy coverage. After fixing the exact-head SIM108 finding, run [#49673503293](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49673503293) passed the full isolated suite twice, repository-wide Ruff, strict typed-module Ruff, mypy and dashboard JS.

### Latest verified live production evidence
- Scheduler chain [#49666534198](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49666534198) completed scanner, durable state persistence and continuation.
- It sent one immediate Cash alert for conservative profit **$2.60**; Telegram accepted message_id **13471**. Later cycles suppressed duplicate sending.
- Its scan used offline RBLXValue archive fetched `2026-12-15T12:27:47.737994Z` (214 Supreme values, 212 Stability values), with zero live RBLXValue calls. It retained 214/214 weapon identity coverage, excluded eight non-weapons, completed pagination with the bounded lookahead, and reported zero raw feed duplicates and zero pending backlog. All seven uncertain Telegram deliveries stayed quarantined.
- Chroma refresh [#49668412216](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49668412216) passed and published all 222 exact item pages.
- Main push scanner [#49672919357](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919357), manual Chroma refresh [#49672967519](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672967519), and manual scan chain [#49672088750](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672088750) were still in progress/queued at this checkpoint after passing initial preflight. Do not assert they completed until all scan, state-persistence and continuation jobs are green.

### RBLXValue ad-view and budget
- Owner reports that the RBLXValue manual ad-view step was completed after access stopped. This does not itself prove API access has resumed.
- Latest published archive still: fetched `2026-12-15T12:27:47.737994Z`, provider dataset update `2026-12-15 12:02:30`, 214 Supreme / 212 Stability.
- Rolling API ledger remains 12 recorded attempts, last updated `2026-12-15T12:27:47.581824Z`: 18 routine requests remain; 30-request reserve and 60-request hard ceiling are untouched.
- No persisted HTTP 403 breaker file exists; do not use the ad-confirmation path to clear a nonexistent breaker.
- The next natural collector schedule is **2026-12-16 00:15 UTC / 01:15 Algeria**. At this checkpoint it had not yet occurred. Verify the schedule-triggered run, authenticated HTTP result, budget persistence, and archive publication before declaring ad renewal successful. No manual dispatch or API calls outside the workflow.

### Catalogue follow-up and remaining gates
- Durable BloxSwaps catalogue last observed had 994 items and was still within its one-hour TTL; the two historical itemDetails IDs `cmazobvft0044nu70bs6aukrr` and `cmazobvpb00bgnu70lyj4k41r` remained absent from that cached catalogue. They are unresolved; do not guess their names or values. Recheck after a natural catalogue TTL refresh.
- **#245:** live Telegram alert delivery is demonstrated, but independent external zero-silent-drop proof is not established by internal pagination metrics.
- **#326:** isolated bare-remote tests cover allowlisted checkpoint writes and preservation; wait for a natural production failure that genuinely changes an allowlisted checkpoint to validate the live write path. Never induce a failure.
- **#327:** 80% Telegram budget warning is confirmed. 90% bucket delivery, restart dedupe and pending-delivery recovery still need natural production observations. Never burn requests to reach the warning threshold.
- **#328:** GitHub cron/watchdog remain the primary and only deployed scheduler. A genuinely independent free scheduler still needs external account setup and secret deployment; no connected Cloudflare scheduler action exists in this session. No paid service or unapproved secret was added.
- **Branch governance:** GitHub API reports `main.protected=false` and no repository rulesets. Required CI checks therefore are not enforced as a merge gate. The collaborator permission check says the owner has admin permission, but the available GitHub connector exposes read-only branch-protection/ruleset access; no settings change was possible here. Enable a ruleset requiring successful `MM2 Scanner Tests` and `ROBASE Pricing Tests`, disallow force pushes, and require pull requests.
- Preserve all seven uncertain Telegram delivery IDs and contexts; never clear or blind-resend them.


## Verified scan completion and PR #413 merge — 2026-12-16 00:35 Algeria / 2026-12-15 23:35 UTC

- **PR #413 is merged** as `1f8d2a1da533b5d4ed61143a7291e92b765be725`. The latest exact-head run [#49673503293](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49673503293) passed full isolated tests twice, dashboard JS, repository-wide Ruff, stricter Ruff on all configured typed modules (including `tools/offer_staleness.py`), and mypy.
- Scanner scheduler chain [#49672088750](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672088750) completed **all 16 cycles**, scanner job, durable-state persistence job, and ten-minute continuation job successfully.
- Durable state now records `last_successful_scan=2026-12-15T23:25:05.604220Z`.
- Latest chain restored the offline RBLXValue snapshot fetched at `2026-12-15T12:27:47.737994Z`: 214 Supreme values, 212 Stability values, exact 214/214 mapping. Every cycle reports zero live RBLXValue calls; final run summary reports `requests_this_run=0`.
- Feed/scan evidence: complete pagination with seen-boundary reach and bounded lookahead, canonical identity map 214/214, eight non-weapons excluded, zero raw feed duplicates, zero pending backlog, and all seven uncertain Telegram delivery IDs preserved with their contexts. One or more offer cards were skipped as unmapped/unknown at offer level; no names or prices were guessed. No offer qualified for a Cash alert in this chain, so zero alerts is the correct result.
- Chroma refresh [#49672967519](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672967519) and the main-push live scheduler [#49672919357](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919357) were still in progress at this checkpoint; do not state they finished.
- Main branch after PR #413 is `1f8d2a1da533b5d4ed61143a7291e92b765be725`; its post-merge tests and live-scheduler runs were queued/pending when last checked.
- The next natural RBLXValue scheduled event remains **2026-12-16 00:15 UTC / 01:15 Algeria**. At this checkpoint it had not yet run. Do not manually dispatch the collector or spend/reset the rolling ledger.


## Final implementation closeout — 2026-12-16 00:46 Algeria / 2026-12-15 23:46 UTC

This section supersedes the earlier in-progress notes above wherever a later completion result is recorded below.

### Final merged implementation work
- **PR #410** merged: owner-reported RBLXValue ad view, archive state, budget and recovery status documented without assuming API access was restored.
- **PR #411** merged: production scan and approval-gap checkpoint updated.
- **PR #412** merged as `66283a1884511bdf0aa4cae740dbbc41e163e741`: 12-hour informational older-offer marker based solely on valid source `posted_at`; missing/malformed/future dates omitted, scanner-first-seen is not used. Eligibility/pricing/ranking/dedupe/delivery unchanged. Issue #377 closed. Exact-head CI passed 1,206 tests twice plus Ruff, typed Ruff, mypy, dashboard JS, data integrity and ROBASE Pricing Tests.
- **PR #339** merged as `468afbba51e0366ae1dca02fd4675ba13778a595`: SECURITY.md / CONTRIBUTING.md / live badges. Proposed MIT LICENSE was removed; the repository has no published licence grant.
- **PR #413** merged as `1f8d2a1da533b5d4ed61143a7291e92b765be725`: the offer-age policy module is now in strict Ruff and mypy coverage; exact-head CI passed.
- **PR #414** and **PR #416** merged: canonical checkpoint and corrected Algeria/UTC time labels.
- **PR #415** merged as `3be1a8874c16edcd270415a0bdffb914a70466c5`: README and configuration guide now describe Chroma-only USD pricing, same-offer Supreme non-loss, received-side Stability floor, and actual request budget/schedule.
- **PR #417** merged as `1c2b6d48b02cd47a9a73dc1f06f645c1ef4be339`: prepared independent five-minute Cloudflare Worker fallback and regression tests. Exact-head CI [#49676616351](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49676616351) passed all checks: Node Worker tests, isolated Python suite twice, repository-wide Ruff, strict typed-module Ruff, mypy, dashboard JS, and data-integrity check.
- The Worker is **not deployed or active**. It requires owner Cloudflare account sign-in, setting a fine-grained GitHub token as encrypted Worker secret, deploying with Wrangler, and verifying a scheduled invocation. No credential was committed. It dispatches only when the last trusted successful main scan is at least 25 minutes old, there is no active scan, the workflow is active, and no recent live manual dispatch occurred. Manual disables are respected; dry-runs are excluded from production freshness/cooldown calculations.

### Current production evidence
- Live scheduler chain [#49672919357](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919357) completed scanner, 16/16 cycles, durable state persistence and ten-minute continuation successfully. Durable state records `last_successful_scan=2026-12-15T23:41:53.840980Z`.
- It loaded 214 Supreme values and 212 Stability values from the offline RBLXValue archive; Cash scanning made zero live RBLXValue requests. Identity map 214/214; eight non-weapons excluded; complete pagination/seen-boundary/bounded lookahead; zero raw feed duplicates; zero pending backlog; all seven uncertain Telegram deliveries preserved.
- No Cash offer qualified in that run. Telegram accepted a distinct maintenance notice `cash-price-catalog-unverified` (message_id=13475); this is **not** a trade alert. Latest Chroma catalogue snapshot had 222/222 rows, 201 verified and 21 unverified.
- Earlier real Cash alert #49666534198 delivered to Telegram with conservative profit **$2.60**, message_id=13471; later cycles suppressed repeats.
- Chroma refresh #49672967519 succeeded.
- Main CI after PR #417 merge [#49676966348](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49676966348) was queued at the time of this checkpoint; do not mark post-merge main CI green before it finishes.

### RBLXValue access and budget
- User reported completing the human ad-view step after provider access stopped. That alone does not prove API access resumed.
- Last verified archive: fetched `2026-12-15T12:27:47.737994Z`, provider update `2026-12-15 12:02:30`, 214 Supreme / 212 Stability.
- Ledger: 12 requests, updated `2026-12-15T12:27:47.581824Z`; 18 routine requests remain; 30-request reserve and 60-request hard ceiling remain untouched. No persisted HTTP 403 breaker exists.
- Next scheduled collector: **2026-12-16 00:15 UTC / 01:15 Algeria**. At this checkpoint local time is 00:46 Algeria, so the run is still due. Verify the actual schedule event, authenticated result, budget persistence and new archive before claiming ad-renewal success. No manual dispatch, direct API call, ledger reset or reserve use.

### Remaining non-regression-safe / owner-side gates
- **#245 feed coverage:** internal pagination/candidate accounting and Telegram delivery evidence exist, but an independent external zero-silent-drop proof is not established.
- **#326 failed-scan checkpoint:** integration tests cover partial allowlisted writes and preservation; wait for a natural production failure that genuinely changes an allowlisted checkpoint to verify the live write path. Never induce failure.
- **#327 API budget:** 80% warning confirmed; 90% warning and restart/pending-delivery recovery remain unobserved in natural production. Never force budget usage to trigger them.
- **#328 independent scheduler:** worker implementation/tests merged, but account deployment and first real Cron invocation are still required.
- **Branch protection:** GitHub still reports `main.protected=false` and rulesets `[]`; required CI is not enforced as a merge gate. The available GitHub connector only reads this setting. An attempted browser settings workflow could not start because its automation wallet balance was negative. Owner must enable PR-required protection, require `tests`, and block force pushes/deletions at https://github.com/hg5911959-hue/mm2-trade-scanner/settings/branches.
- **BloxSwaps historical IDs:** `cmazobvft0044nu70bs6aukrr` and `cmazobvpb00bgnu70lyj4k41r` remain absent from the 994-entry cached item catalogue. A later natural TTL refresh is still needed; no name or price should be inferred.
- Preserve all seven uncertain Telegram deliveries and their contexts. Never clear or blindly resend them.


## Post-PR #418 verification — 2026-12-16 00:53 Algeria / 2026-12-15 23:53 UTC

- PR #418 merged as `58af36cc8ab2fb36eaa0f268a610dd75330da045`.
- Exact-head CI [#49677107526](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49677107526) passed the full isolated suite twice, Cloudflare fallback Node tests, repository-wide Ruff, strict typed-module Ruff, mypy, dashboard JavaScript and data integrity.
- Post-merge `main` CI [#49677457987](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49677457987) completed successfully. Dashboard Pages deploy after PR #415 [#49675632675](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49675632675) also completed successfully.
- There are no open pull requests at this checkpoint.
- Latest fully completed scanner chain remains [#49672919357](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49672919357): 16/16 cycles, state persistence and continuation successful, `last_successful_scan=2026-12-15T23:41:53.840980Z`.
- Newer chain [#49673869299](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49673869299) passed both freshness preflights and restored the required offline RBLXValue snapshot; it has entered the BloxSwaps scanner job. At this checkpoint the scanner job is still in progress; no completion or state-persistence claim is made for it yet.
- RBLX archive remains fetched `2026-12-15T12:27:47.737994Z` (214 Supreme / 212 Stability); rolling ledger remains 12 attempts, reserve 30 untouched. The next natural collector remains scheduled for **2026-12-16 00:15 UTC / 01:15 Algeria** and has not yet run at this checkpoint.
- Main remains `protected=false`, no branch rulesets. This is still an owner-side GitHub Settings task; do not claim required CI checks are enforced.


## RBLXValue restored and 16 Dec production verification — 2026-12-16 11:27 Algeria / 10:27 UTC

### RBLXValue access restored after the owner's manual ad view
- The scheduled collector run [#49730591881](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49730591881) completed successfully with event type `schedule`. The API returned a validated new dataset and the archive job published it; this is now positive evidence that access resumed after the owner-reported ad-view step.
- New snapshot: `fetched_at_utc=2026-12-16T05:57:34.727049Z`; source dataset timestamp `2026-12-16 00:02:30`; source total 1,091; 214/214 weapon rows; 214 Supreme values; 212 Stability values.
- The collector used 12 HTTP attempts. The durable rolling ledger now contains 24 timestamps/attempts in the last 24 hours (12 prior + 12 current); six routine requests remain under the 30-request cap. The 30-request reserve and 60-request hard ceiling remain untouched.
- The 80% budget warning was sent and persisted successfully: Telegram message_id **13501**, bucket 80, requests_used=24, pending=null, last_failure=null. The 90% bucket has not been reached; do not manufacture requests to test it.
- The collector's reminder step correctly found no persisted HTTP 403 breaker; no breaker was cleared and no API budget was reset.
- Next scheduled collector cron remains 12:15 UTC and 00:15 UTC. Each future run must continue to fail closed if the rolling budget cannot complete a full changed-source collection. Cash scanning continues to use the offline archive with zero live RBLXValue requests.

### Latest Chroma and scanner verification
- Chroma refresh [#49769805149](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49769805149) completed successfully; all 222 item pages were refreshed, validated and published.
- Scheduler chain [#49771655190](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49771655190) completed scan, durable-state persistence and ten-minute continuation successfully.
- It loaded the new RBLXValue snapshot at about 4.25 hours old; all cycles logged zero live RBLXValue requests. Identity coverage remained 214/214; eight non-weapons excluded; complete pagination with seen-boundary and bounded lookahead; zero raw feed duplicates; zero pending backlog; all seven uncertain Telegram deliveries preserved.
- No offer qualified for Cash alert in that chain; zero alerts was correct.
- Newer chain [#49773567536](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49773567536) passed Chroma preflight but its scanner job was still in progress at this checkpoint. Do not claim it completed until scan, state persistence and continuation are green.
- The durable BloxSwaps catalogue naturally refreshed at `2026-12-16T10:12:43.823Z`; it still contains 994 entries. Both historical IDs `cmazobvft0044nu70bs6aukrr` and `cmazobvpb00bgnu70lyj4k41r` remain absent after this refresh. They remain unresolved; do not guess names or prices.

### PR #419 and main CI
- PR #419 merged as `149a4eda9a4eebd304fabe9fd16d4f020136f8c6`; exact-head CI [#49677851482](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49677851482) passed.
- Post-merge main CI [#49774895846](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49774895846) was still in progress at this checkpoint; verify before claiming post-merge green.
- GitHub still reports `main.protected=false` and no repository rulesets. Required CI checks are not enforced; this remains an owner-side Settings action.

### Remaining gates (not safely automatable from this session)
- **#245:** internal pagination/candidate accounting and successful Telegram delivery evidence do not mathematically prove the external feed never silently drops or reorders a post.
- **#326:** integration tests pass; wait for a naturally occurring failed scan that exercises the real failure-checkpoint workflow. Never induce a production failure.
- **#327:** live 80% warning is confirmed at message_id 13501. The 90% warning, restart deduplication and pending-delivery recovery remain unobserved in natural production; existing unit/integration tests cover the no-blind-resend path.
- **#328:** Cloudflare Worker code/tests are merged, but it is not deployed. A phone-friendly Cloudflare Dashboard deployment guide is added in PR #420; owner account login, secret creation and first scheduled invocation remain necessary.
- **Branch protection:** owner must enable PR-required protection/ruleset, require successful scanner and ROBASE checks, and disallow force pushes/deletions. No available GitHub write action can modify this setting.
- Preserve all seven uncertain Telegram deliveries and contexts. Never clear or blindly resend them.


### Owner-side branch protection instructions
- Added a mobile-friendly ruleset guide at `ops/GITHUB_BRANCH_PROTECTION.md`. It targets only `main`, requires PRs and successful scanner/pricing checks, blocks force pushes/deletions, and avoids mandatory approvals that could lock out a solo maintainer.
- This is documentation only. The repository still reports `main.protected=false` until the owner activates the ruleset in GitHub Settings.


## Post-merge CI and latest scan persistence — 2026-12-16 11:30 Algeria / 10:30 UTC

- Main CI after PR #419 merge [#49774895846](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49774895846) completed successfully.
- Scanner chain [#49773567536](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49773567536) completed its 16/16 scanner cycles successfully. The separate durable-state job also passed and verified `last_successful_scan=2026-12-16T10:27:46.529695Z`; the ten-minute continuation job was still in its final wait at the time of this note.
- Latest scan retained 214/214 identity coverage, eight non-weapons excluded, complete pagination with seen-boundary and bounded lookahead, zero raw feed duplicates, zero pending backlog, and all seven uncertain Telegram deliveries. It made zero live RBLXValue requests and sent no Cash alerts because no offer passed every gate.
- The PR #420 exact-head CI is rerunning after the final documentation additions; do not merge until that exact latest-head run succeeds.


## Parsing, Cash-rule and production checkpoint — 2026-12-17

Main branch checkpoint: `9d97f21c3b15b309870865a68096d8115f6614ac`.

### Merged correctness fixes
- PR #423: the approved RBLXValue budget is now a hard maximum of 60 HTTP attempts per rolling 24 hours, retries included; no 30-request reserve and no ledger reset.
- PR #424: structured BloxSwaps posts fail closed if any row is malformed or has an unknown role. Cash mode requires an itemDetailsId on every row; non-cash legacy parsing retains its name-based compatibility behavior.
- PR #425: removed the extra percentage-margin threshold. The Cash rule is at least three completed Chroma 7D sales and at least $2 conservative profit. Margin is diagnostic metadata; malformed/non-finite margin metadata still fails validation.
- PR #426: cold-start pagination independently parses lastRefreshedAt, createdAt and created_at, using the latest valid timestamp rather than letting one malformed field hide another valid timestamp.
- PR #427: malformed requestedWildcards metadata is no longer silently discarded; supported object fields are preserved for classification.
- PR #428: single-sided prefilter normalizes whitespace in tradeRole, matching the structured adapter.
- PR #430: structured wildcard matching recognizes Ajout(s), Offre(s), Offer(s), and checks every supported label field in wildcard objects.
- PR #431: Cash freshness uses a valid createdAt/created_at fallback when lastRefreshedAt is absent or malformed. If no valid timestamp exists, the offer remains ineligible.
- Superseded duplicate PRs #422 and #429 were closed; no open PRs remained immediately after #431 merge.

### Exact-head validation
- PR #423: scanner suite passed in [#50007080697](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50007080697); ROBASE pricing checks passed in [#50007080636](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50007080636).
- PR #424: scanner suite, full isolated suite twice, Ruff, mypy and dashboard JS passed in run [#50009010824](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009010824); ROBASE pricing checks passed in [#50009010756](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009010756).
- PR #425: scanner checks passed in [#50009110345](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009110345); ROBASE pricing checks passed in [#50009110264](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009110264).
- PR #426: scanner checks passed in [#50009369742](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009369742); ROBASE pricing checks passed in [#50009369780](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009369780).
- PR #427: scanner checks passed in [#50010074541](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50010074541).
- PR #428: scanner checks passed in [#50010370250](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50010370250).
- PR #430: scanner checks passed in [#50010921621](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50010921621).
- PR #431: scanner checks passed in [#50011087922](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011087922); ROBASE pricing checks passed in [#50011087899](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011087899).
- Post-merge main checks passed after PR #425 in [#50009736788](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009736788) and ROBASE pricing passed in [#50009736820](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009736820). Main checks after PR #428 passed in [#50010763609](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50010763609).
- Post-merge main commit #9d97f21 passed the full scanner suite twice (1,217 tests per pass), dashboard JavaScript, Ruff, undefined/unused-name guard and mypy in [#50011469169](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011469169); ROBASE pricing checks passed in [#50011469168](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011469168).
- The latest docs/status PR head passed the same scanner test workflow in [#50012741202](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50012741202).

### Live scanner status and remaining limits
- Chroma 7D refresh [#50009510171](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009510171) completed successfully: 222/222 exact items, 194 cash-eligible rows, Chroma.gg Price (7d) only, every item page no older than 15 minutes. The other 28 rows remain ineligible under the minimum-three-sales and exact weapon-catalogue rules; no prices were guessed. The refreshed snapshot was published to the dedicated `robase-prices` branch.
- Live scheduler run [#50009401843](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009401843) completed successfully, including durable-state upload and verification of the successful-scan timestamp. It used 222/222 price rows and the offline RBLXValue snapshot (214/214 weapon identities, 212 Stability rows, zero live RBLXValue API requests); all feed pages were complete with a seen boundary/lookahead and zero duplicate raw feed records. Every cycle reported zero qualified trade alerts; the first cycle parsed 52 posts, evaluated 40, and rejected six unmatched items. The seven uncertain Telegram deliveries remained quarantined. A maintenance warning for unverified price rows was sent; no trade alert qualified.
- Latest-main scheduler run [#50011469283](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011469283) passed its fresh-price and offline Supreme preflight and is currently running the latest BloxSwaps scanner. Its final result/state-persistence status is not yet verified.
- Polling remains 30 seconds, the workflow permits up to 1000 feed pages, and incomplete pagination is surfaced as an error/maintenance warning rather than marked successful. Missing IDs and malformed rows are retried/fail closed. A post that appears and disappears between polls can still be missed; zero missed offers cannot be guaranteed from the available feed.
- The seven uncertain Telegram deliveries and their contexts remain preserved. No test Telegram message was sent, no RBLXValue API request or ledger change was made, and no uncertain delivery was cleared or resent during this work.
- Branch protection remains disabled (`main.protected=false`). An owner must enable required PR checks/rulesets in GitHub Settings. The Cloudflare Worker remains undeployed pending owner-side Cloudflare account setup/deployment.
- The historical unresolved BloxSwaps IDs `cmazobvft0044nu70bs6aukrr` and `cmazobvpb00bgnu70lyj4k41r` must remain unresolved until their authoritative item identities are supplied; never guess their names or prices.


## Final validation addendum — 2026-12-17

Main checkpoint at start of this addendum: `f8bdef46ef1dd95148ff9e8030bfd1c2892e7246`.

### Additional merged fixes
- PR #433: individual Cash alerts and fallback digests now label the active price as `Chroma.gg Price (7d)` instead of the misleading `ROBASE price`; the Chroma and RBLXValue attributions remain attached correctly.
- PR #434: malformed or unknown trade-role rows can no longer be silently classified as a single-sided post. They reach the strict adapter, are rejected as malformed, and remain eligible for retry/recheck rather than disappearing at the prefilter.

### Additional exact-head checks
- PR #433: scanner tests passed in [#50013720549](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50013720549); ROBASE pricing tests passed in [#50013720183](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50013720183).
- PR #434: full scanner suite twice, dashboard JavaScript, Ruff, undefined/unused-name guard and mypy passed in [#50014164110](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014164110).
- Main after PR #433 passed scanner checks in [#50014220213](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014220213) and ROBASE pricing checks in [#50014220191](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014220191).
- Current main commit `f8bdef46ef1dd95148ff9e8030bfd1c2892e7246` has scanner tests [#50014571778](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014571778) queued and its live scheduler [#50014571805](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014571805) pending at this checkpoint. Do not mark those current-head checks as completed until their runs finish.

### Verified live scan
- Live scheduler [#50011469283](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50011469283), on main commit `9d97f21`, completed successfully across all jobs. It processed nine feed pages / 180 API posts, reported complete pagination with a seen boundary and lookahead, and zero duplicate raw feed records.
- Every cycle reported zero qualified trade alerts and zero trade alerts sent. The first cycle parsed 52 posts, evaluated 40, and rejected six unmatched items; the latest cycle also retained unmatched items in the watch index rather than guessing prices. This is a no-opportunity result, not proof that no offers can ever be missed.
- The offline RBLXValue snapshot was used with 214/214 weapon identities, 212 Stability records, and zero live RBLXValue API requests. The seven uncertain Telegram deliveries remained quarantined.
- Durable scanner state and the successful-scan timestamp were uploaded and independently verified; the next ten-minute scan was dispatched successfully.
- Chroma 7D snapshot [#50009510171](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50009510171) contained 222/222 exact catalogue rows: 199 rows had a usable Cash price, 194 also met the three-completed-sales floor, 23 had no usable Cash price, and five had a price but fewer than three sales. The eight non-weapons remain excluded from the active 214-weapon universe; no price was guessed.
- This completed live scan predates PR #433 and #434. The newer main scan [#50014220116](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014220116) was still in progress and the current-head scheduler [#50014571805](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/50014571805) was pending; verify those before claiming the latest code has completed a live cycle.

The operational limits remain unchanged: 30-second polling can miss a post that appears and disappears between polls; a 1000-page ceiling is surfaced as incomplete rather than success. Main branch protection is still disabled, and the Cloudflare Worker is not deployed because owner-side account/deployment access is unavailable. The project must not be described as a zero-miss, fully hardened 10/10 system until those limits are addressed.


## Verified maintenance checkpoint — 2026-12-23 01:00 UTC

- **#437** merged: atomic state writes now best-effort fsync the parent directory after replacement, improving durability of the renamed state entry while retaining cross-platform fallback behavior.
- **#438** merged as `3af66fe80c525e2fa9d756183f143e4b57807cd0`: directory-descriptor close errors are now treated as best-effort, so a completed atomic replacement is not surfaced as a failed state write. This does not change scan, pricing, alert, Telegram, or RBLXValue behavior.
- Exact-head PR #438 CI run [#51213199135](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51213199135) passed **1,224 tests twice**, dashboard JavaScript validation, Cloudflare fallback scheduler tests, repository-wide Ruff checks, explicit Ruff F checks, stricter typed-module Ruff checks, and mypy. The test workflow also verified that files under `data/` remained untouched.
- Post-merge main test run [#51213759915](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51213759915) and main live scheduler run [#51213759865](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51213759865) were queued/in progress at checkpoint time; do not treat either as completed evidence until their final conclusions are checked.
- Manual production chain [#51210434152](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51210434152) passed the fresh Chroma 7D and offline RBLXValue preflights, restored durable state and both required snapshots, and reached the BloxSwaps scanner step. Its scan step was still running at checkpoint time; no successful scan or Telegram delivery is claimed here.
- Earlier scheduled live run [#51192266452](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51192266452) passed its refresh preflight but failed while restoring the dedicated Chroma 7D snapshot; the scanner correctly skipped execution and persisted the failed-scan checkpoint. This remains a separate production-path issue to investigate; no stale-price scan was allowed.


## Verified maintenance checkpoint — 2026-12-23 12:20 UTC

### Merged watchdog and scheduler reliability fixes
- PR #439 merged: `b9da51e5c3867f038824a6379cb2a49f60643118`. The watchdog rechecks active scanner workflows immediately before sending a stale-success alert, closing the active-run visibility race.
- PR #440 merged: `e043fb4d8409ce48e6ab99de8d196dc91228494b`. Watchdog active-run grace is now 45 minutes, covering the maximum 18-minute price preflight + 20-minute scan + 5-minute persistence window.
- PR #441 merged: `1334d0d8205b8b6edd30f9691a3f1f9ef5e13c49`. The live scheduler now runs the reusable watchdog after each scan attempt and directly dispatches dashboard publication after a successful scan and durable-state persistence. The standalone watchdog schedule and workflow_run hooks remain as backups.
- PR #441 exact-head CI run `51330018250` passed: 1,226 tests twice, dashboard JS validation, Cloudflare fallback scheduler tests, repository Ruff, Ruff F checks, stricter typed-module Ruff, and mypy.
- The standalone watchdog workflow had no recorded run after 10:45 UTC despite remaining active. The direct in-chain watchdog job is intended to remove dependence on that missing workflow_run/schedule delivery; verify its first live execution after the current price refresh completes.

### Test and dashboard maintenance
- Fixed a time-dependent unmatched-name test fixture: timestamps now remain inside the 14-day registry retention window. Commit `8de04298ab6a2ff1299a55ff72ddc1eb191a5167`; CI `51325365460` passed.
- Fixed dashboard export to restore `data/robase_prices.json` from the dedicated `robase-prices` branch before export; the state branch intentionally no longer carries that duplicate snapshot. Commit `d95dd572f2073d5d98e11e444d26e0e17da0db76`; dashboard build/deploy run `51325755711` succeeded and reported 198 priced catalogue rows.
- Main CI after the dashboard change, run `51325755571`, passed 1,225 tests twice plus dashboard JS, Cloudflare scheduler tests, Ruff, and mypy.
- Main CI after PR #440, run `51327773774`, also passed 1,225 tests twice plus the same static checks.

### Latest live scan and data
- Price refresh run `51324855691` succeeded and published a complete 222-item snapshot at `2026-12-23T12:01:09Z`.
- Snapshot audit: 222/222 pages verified; 198 rows have a Chroma.gg 7D price; 193 catalogue rows meet the 3-sale sample floor; 5 priced rows have only one sale and remain ineligible; 24 rows have zero 7-day sales and no price. No missing prices were guessed.
- Live scan run `51324778676` completed successfully: 15/15 cycles, full pagination (37–39 pages / 740–780 posts per cycle), 214/214 weapon identities mapped, 8 non-weapons excluded, zero duplicate raw feed records, zero qualified opportunities, zero Telegram alerts, and zero live RBLXValue requests.
- Durable state persisted successfully; `last_successful_scan.json` records `2026-12-23T12:09:10.125605Z`. Daily metrics then showed 730 scans, 41 alerts sent, and 0 scan failures.
- The seven uncertain Telegram delivery IDs and all seven matching contexts remain intact. No blind resend or ledger clearing occurred.
- Offline RBLXValue snapshot: 214 Supreme values, 212 Stability values, two missing Stability values fail closed. RBLXValue rolling-24h ledger remains 26/60 requests; preserve the 30-request reserve and make no manual/live requests.

### Current in-progress operations at checkpoint
- Main scheduler run `51328826322` is continuing its ten-minute chain after a successful scan and persistence.
- A new Chroma refresh `51330546348` is in progress. The next scheduler run `51330488954` is waiting because the oldest item-page timestamp in the prior snapshot had aged beyond the 25-minute preflight gate. This is the intended fail-closed behavior; do not scan against that aging snapshot.
- Main CI run `51330488908` is in progress after PR #441 merge.
- Once the refresh completes, verify the next scan run contains both new jobs: `Check scanner health after every scan attempt` and `Publish dashboard after successful scan`. Then verify the direct watchdog and dashboard dispatch jobs succeed.
- No known code change is permitted to weaken the 3-sale floor, Chroma.gg 7D-only cash basis, fail-closed Stability handling, zero-live-RBLXValue cash scan rule, or uncertain Telegram delivery protection.


## Verified maintenance checkpoint — 2026-12-23 18:33 UTC

### Dashboard accuracy and deployment
- PR #442 merged as `522b9386e0f1bd0c73310354c41cdb80e9e0fcb3`: public dashboard now reports exact weapon-only Cash eligibility as `eligible/214`, rather than presenting the 222-row full catalogue count as a weapon count. It exports only sanitized counts and reason totals, and shows Unavailable if the eligibility summary is stale, invalid, missing, or does not match the exact raw Chroma snapshot hash.
- PR #442 exact-head CI run [#51405610798](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51405610798) passed **1,229 tests twice**, dashboard JavaScript validation, Ruff checks, and mypy.
- The first post-merge dashboard build exposed a standalone-script import-path issue. PR #443 merged as `dc95994926043dee5c6d06015ecd387a36c0f602`: exporter now bootstraps the repository root when invoked as `python tools/export_dashboard.py`, with a regression test.
- PR #443 exact-head CI run [#51407196909](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51407196909) passed **1,230 tests twice**, dashboard JavaScript validation, repository Ruff, Ruff F checks, stricter typed-module Ruff, and mypy.
- Final dashboard deployment [#51407738637](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51407738637) succeeded. Export log verified `tracked_items=198 eligible_weapons=187`; GitHub Pages reported success at [MM2 Market Intelligence](https://hg5911959-hue.github.io/mm2-trade-scanner/).
- Main CI after PR #442, run [#51406153507](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406153507), passed 1,229 tests twice plus the static checks. Main CI after PR #443 was queued at this checkpoint; exact-head PR CI already passed.

### Live scanner and durable Telegram delivery
- Price refresh [#51400735146](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51400735146) succeeded at `2026-12-23T18:10:21Z`: complete 222/222 Chroma.gg 7D item-page snapshot, no guessed values.
- Scheduler chain [#51400676586](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51400676586) completed every job successfully: 16/16 scanner cycles, durable-state persistence, direct dashboard dispatch, watchdog, and ten-minute continuation.
- That scan delivered **five individually qualified Cash alerts**; Telegram accepted message IDs 14358–14362. Conservative profit estimates were $2.53, $4.69, $4.11, $12.75, and $2.19 (sum **$26.27 estimated**, not realized proceeds). Scanner-first-seen-to-Telegram-acceptance latency ranged from 1.23 to 8.84 seconds. Feed timestamp-to-acceptance ranged from 31.16 to 712.93 seconds, including an offer observed after the price-refresh wait.
- All five alert IDs were persisted in durable `alerted.json`; no repeat sends were observed. Two separate maintenance notices (unknown BloxSwaps item-ID catalogue entry and unverified cash-price catalogue) were also accepted; no missing identity or price was guessed.
- Follow-on scheduler chain [#51405098088](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51405098088) also completed successfully: 16/16 cycles, zero new trade alerts, zero raw duplicate feed records, 214/214 weapon identities mapped, eight non-weapons excluded, zero pending backlog, eight uncertain deliveries preserved, and zero live RBLXValue requests.
- Latest durable state: `last_successful_scan.json` = `2026-12-23T18:27:46.604883Z`; daily metrics = **1,130 scans, 74 accepted trade-alert sends, zero scan failures, zero live RBLXValue requests**.
- The eight uncertain Telegram delivery IDs still have eight matching contexts. They remain quarantined; no clearing or blind resend.

### Verified pricing coverage and RBLXValue budget
- Latest weapon eligibility sidecar: **187/214 weapons eligible**, 27/214 ineligible. The full catalogue has 222 rows; 198 have a positive Chroma.gg 7D price and 193 catalogue rows meet the 3-sale floor. These are distinct denominators; the dashboard now shows the weapon-only 187/214 figure.
- The offline RBLXValue archive used by the scanner contains 214 numeric Supreme values and 212 Stability values; two missing Stability entries continue to fail closed. The latest scan used zero live RBLXValue requests.
- Rolling 24-hour request ledger remains 26/60; normal cap 30 and reserve 30 are unchanged. Forecast at the next configured collection (2026-12-24 00:15 UTC): 13 requests remain active, leaving 17 under the normal cap, enough for the 12-request full collection. No manual request, ledger reset, or reserve spend.
- The next Chroma refresh [#51406211842](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406211842) was still running. Scheduler [#51406153509](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406153509) was waiting at the freshness preflight; no scan was allowed against the aging snapshot.

### Remaining production limits
- Eight uncertain Telegram deliveries remain unresolved and must not be resent blindly.
- The independent Cloudflare Worker scheduler remains undeployed; the in-chain watchdog plus standalone five-minute watchdog improve GitHub-side coverage but cannot wake GitHub Actions if GitHub starts no workflow.
- The 30-second feed polling interval and finite pagination window do not establish a mathematical zero-miss guarantee. Incomplete pagination remains fail-closed.
- 27 of 214 weapon rows remain ineligible because of missing/under-sampled/invalid Chroma.gg 7D evidence. Do not weaken the three-sale floor to increase coverage.
- Keep the current scanner rules unchanged: Chroma.gg Price (7d) only for Cash, at least three completed sales, at least $2 conservative profit, same-offer Supreme non-loss, received-side Stability floor, zero live RBLXValue calls in Cash mode, and all uncertain-delivery protections.


## Scheduler/dashboard verification checkpoint — 2026-12-23 18:38 UTC

- PR #444 merged as `9fe378e4a913aaef673cf22e7de708c20ad7fe56`. The live scheduler's dashboard job now waits for the actual `workflow_dispatch` Pages run, matches the current main SHA and a run ID newer than the prior dispatch, and reports success only after the downstream build/deploy concludes `success`. Missing, failed, cancelled, disabled, or timed-out dashboard runs fail the dashboard job. The ten-minute scanner continuation remains independent and will continue even if dashboard publication fails.
- PR #444 exact-head CI [#51408361243](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51408361243) passed **1,230 tests twice**, dashboard JS validation, Ruff, Ruff F, stricter typed-module Ruff, and mypy.
- Main CI after PR #443, run [#51408065078](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51408065078), passed 1,230 tests twice and all static checks.
- The first runtime check of the new dashboard-wait logic is pending in the next scheduler run [#51408910777](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51408910777), queued on merge commit `9fe378e4a913aaef673cf22e7de708c20ad7fe56`. The currently running scan [#51406153509](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406153509) began before PR #444 and therefore still uses the previous dispatch-only job.
- New Chroma refresh [#51406211842](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406211842) succeeded at `2026-12-23T18:36:56Z`: 222/222 exact cached-slug item pages refreshed, 0 failures, 222 unchanged prices, all pages <=15m old; 198 catalogue rows priced and 193 meet the three-sale catalogue floor. The ROBASE catalogue index endpoint was unavailable, so the refresh safely used the exact 222 previously verified cached slugs; it did not guess new slugs or prices.
- The price snapshot hash changed at 18:36:56, so the prior weapon eligibility sidecar is intentionally treated as stale by the dashboard's exact-hash check until the current scan regenerates it. Scheduler [#51406153509](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51406153509) passed price preflight and started the scanner at 18:37:31; it must persist the refreshed 187/214 weapon-only eligibility summary before the next dashboard deployment can show that count again.


## Final dashboard dispatch guard — 2026-12-23 18:38 UTC

- PR #444 merged as `9fe378e4a913aaef673cf22e7de708c20ad7fe56`.
- Exact-head CI [#51408361243](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51408361243) passed **1,230 tests twice** and all static checks.
- Scheduler dashboard publication now polls the actual Pages workflow run and requires `completed:success`; dispatch acceptance alone no longer produces a green dashboard job. The scanner continuation remains independent.
- Runtime verification is pending in queued scheduler run [#51408910777](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51408910777). The currently active chain predates PR #444, so its dashboard job still uses the prior dispatch-only behavior.


## Verified production and safety checkpoint — 2026-12-23 19:50 UTC

### Dashboard dispatch and deployment reliability
- PR #445 merged as `161db07c0de906936d3c3cc3b1db51cffa922f3a`. Root cause: the scheduler passed unsupported `--arg` / `--argjson` flags to `gh api --jq`, silently preventing run discovery. The query now interpolates the validated prior run ID and main SHA into supported `--jq` syntax, and tests forbid the unsupported flags.
- PR #445 exact-head CI [#51415813914](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51415813914) passed **1,230 tests twice** and all static checks. Main CI after merge [#51416453039](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51416453039) also passed.
- Runtime verification is now successful, not merely inferred from dispatch acceptance: scheduler [#51418922164](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418922164) tracked Pages run [#51421296834](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51421296834) and logged `verified successful Pages build and deployment`. The next scheduler [#51421334998](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51421334998) independently tracked Pages run [#51423155087](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51423155087) and also completed successfully.
- Both latest dashboard builds verified `tracked_items=198 eligible_weapons=187`; latest Pages deployment [#51423155087](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51423155087) succeeded. Public dashboard: [MM2 Market Intelligence](https://hg5911959-hue.github.io/mm2-trade-scanner/).

### RBLXValue request-budget protection restored
- PR #446 merged as `d22305f070e2cdd6ff735621f162283ba1a32aaa`.
- Routine collector is now hard-clamped to **30 requests per rolling 24 hours**; **30 requests remain reserved** for explicitly approved exceptional checks; absolute hard ceiling remains **60**. Workflow environment, scanner configuration, guard constants, and Telegram budget-warning text all agree.
- PR #446 exact-head CI [#51418372768](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418372768) passed **1,233 tests twice**, and ROBASE pricing tests [#51418372834](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418372834) passed. Main CI after merge [#51418921793](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418921793) passed **1,233 tests twice**, dashboard JS validation, Ruff, Ruff F, stricter typed-module Ruff, and mypy.
- The durable request ledger was not reset, rewritten, or manually spent. At 19:46 UTC it retained 39 timestamp entries, of which 26 were still within the rolling 24-hour window (13 had naturally expired). The stored legacy `limit:60` metadata remains untouched; current code enforces the 30-request routine cap. Cash scanner live RBLXValue requests remain **zero**.
- The next routine history collection can use only the normal budget. It may check `/meta`; if a complete paginated refresh cannot fit under 30, pagination is refused. The reserve is not automatically consumed.

### Verified live scanner runs
- Fresh Chroma.gg 7D refresh [#51418985058](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418985058) succeeded: **222/222** item pages verified, 0 page failures, 198 catalogue rows with a positive cash price, 193 catalogue rows meeting the three-sale floor.
- Scheduler [#51418922164](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51418922164) completed all jobs, including 16/16 scan cycles, durable persistence, watchdog, verified dashboard deployment, and continuation. It delivered two Cash alerts accepted by Telegram: message IDs **14370** and **14371**, estimated conservative profits **$3.39** and **$2.95**. Both alert IDs were persisted; no blind resend.
- Follow-on chain [#51421334998](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51421334998) also completed every job, including 16/16 scan cycles and verified dashboard deployment. It delivered two more accepted Cash alerts: message IDs **14372** and **14373**, estimated conservative profits **$7.04** and **$2.52**. Both alert IDs were persisted.
- The latest persisted daily metrics after that chain: **1,242 scan cycles, 81 accepted trade-alert sends, 0 scan failures, 0 live RBLXValue requests**. Last successful scan: `2026-12-23T19:48:14.128050Z`.
- Latest eligibility sidecar matches the dedicated price snapshot: **187/214 weapons eligible**, 27 held ineligible. Identity mapping remains 214/214; eight non-weapons excluded; no raw duplicate feed records; no pending recheck backlog.
- Eight uncertain Telegram deliveries remain quarantined with eight matching contexts. They were not cleared or resent. The earlier unknown BloxSwaps IDs remain unguessed unless the refreshed catalogue proves their identities.

### Current operational continuation and remaining limits
- The next ten-minute scanner chain [#51423354130](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51423354130) was in progress at this checkpoint; the completed chain above remains green.
- Independent Cloudflare Worker scheduling is still not deployed. GitHub-side watchdog coverage is improved, but cannot guarantee wake-up if GitHub starts no workflow.
- Finite feed pagination and 30-second polling do not establish a mathematical zero-miss guarantee. Incomplete pagination remains fail-closed.
- Keep all trading rules unchanged: Chroma.gg Price (7d) only for Cash, at least three completed sales, at least $2 conservative profit, same-offer Supreme non-loss, received-side Stability floor, missing Stability fails closed, zero live RBLXValue calls in Cash mode, and all uncertain-delivery protections.


## Watchdog recovery-window alignment — 2026-12-24 02:06 Algeria / 01:06 UTC

- The stale-success alert threshold is now **30 minutes**, aligned after the scanner scheduler's automatic recovery eligibility at 25 minutes. This leaves one five-minute watchdog polling interval for recovery to begin before the user-facing stale alert.
- Active or queued scan suppression remains **45 minutes** to cover the configured Chroma refresh, scanner runtime, and state persistence window. Recovery cooldowns and manual-disable safeguards were not changed.
- Updated both tests/test_watchdog.py and the legacy watchdog assertions in tests/test_parser.py so the full suite agrees on the 30-minute threshold and five-minute alert window.
- Main commits: 53ef8d3 (watchdog threshold), fc424c4 (dedicated tests), and 298aed9 (legacy regression test correction).
- The first CI run exposed the stale legacy assertion (should_alert(20)); it failed as expected and was corrected. The subsequent main CI run [#51478853909](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51478853909) passed **1,233 tests twice**, dashboard JavaScript, Cloudflare fallback scheduler tests, repository-wide Ruff, strict typed-module Ruff, and mypy. The test suite verified that data/ remained untouched.
- Production scanner chain [#51476206118](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51476206118) passed both freshness preflights and restored the durable state, Chroma 7D snapshot, and offline RBLXValue reference snapshot. Its BloxSwaps scan job was still running at this checkpoint; do not claim scan completion, state persistence, or Telegram delivery until the remaining jobs finish.
- No cash eligibility, pricing, Supreme/Stability, RBLXValue request-budget, Telegram deduplication, or uncertain-delivery behavior was changed. All quarantined delivery state remains protected.


## Watchdog stale-workflow checkout fix and live verification — 2026-12-24 02:20 Algeria / 01:20 UTC

- Production inspection found that a `workflow_run`-triggered watchdog inherited the upstream scanner run's old `github.sha`. Run [#51476206118](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51476206118) therefore checked out commit `22ecba5` instead of the updated mainline watchdog code. It reported the last successful scan as 21.4 minutes old but still sent Telegram message_id **14455** because that old commit retained the 20-minute threshold. This was a false-positive stale alert; the triggering scan was already active/succeeding.
- Fixed `.github/workflows/watchdog.yml` to explicitly check out `ref: main`, so workflow-run events execute the current watchdog code rather than the upstream run's historical SHA. Added a regression test in `tests/test_watchdog.py`; its repository root is captured at module import because each isolated test changes its working directory.
- Latest main CI [#51480063774](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51480063774) passed **1,234 tests twice**, dashboard JavaScript, Cloudflare fallback scheduler tests, repository-wide Ruff, strict typed-module Ruff, and mypy. The test suite verified data/ remained untouched.
- Live scanner chain [#51476206118](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51476206118) completed 16/16 successful cycles, state persistence, continuation, dashboard publication, and its watchdog job. It loaded the offline RBLXValue snapshot (214 Supreme / 212 Stability) with zero live RBLXValue requests, retained 214/214 weapon mapping and all nine uncertain Telegram deliveries, and sent three immediate Cash alerts accepted by Telegram: profits $2.11 / $3.25 / $2.46, message IDs 14452 / 14453 / 14454.
- Subsequent chain [#51479570439](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51479570439) also completed scanner and durable-state persistence successfully (15/15 cycles). It sent one immediate Cash alert for $4.89, accepted as Telegram message_id **14459**; later duplicate observations were suppressed. Nine uncertain Telegram deliveries remained quarantined. Its watchdog job reported no alert due (last successful run age 7.8 minutes). That event still used the intermediate `62be6ce` workflow revision; it did not yet exercise the explicit `ref: main` checkout.
- The first production chain after the checkout fix, [#51481170770](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51481170770), is dispatched from current main `d1e067a`. At this checkpoint it is waiting for its fresh Chroma 7D refresh [#51481248861](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/51481248861); do not claim the new checkout behavior has been observed in a production workflow_run event until that chain completes and the watchdog log confirms it checked out main.
- No pricing, eligibility, stability, Supreme, RBLXValue request-budget, deduplication, or uncertain-delivery rules were relaxed. Do not clear or resend the nine quarantined deliveries.

## RBLXValue renewal blocker and scheduler retry guard — 2026-12-28 00:33 UTC

- Scheduled RBLXValue history run [#52149501696](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52149501696) failed on an HTTP 403 after one reserved request attempt. It persisted a schema-v3 HTTP 403 breaker at `2026-12-27T18:04:33Z`, with automatic block expiry `2026-12-28T06:04:33Z`. The user subsequently confirmed manually viewing the provider ad, but a manual `workflow_dispatch` with `confirm_ad_renewal=true` has not yet been executed.
- The archive snapshot remains `2026-12-26T05:57:24.966109Z`: 214 mapped weapon rows, Supreme values for 214, Stability for 212. Scheduler run [#52194505125](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52194505125) rejected it at age 152,767 seconds (about 42.4h), above the 36h maximum, and withheld the live scan.
- The rolling budget ledger contains two request timestamps in the current 24h window: **28 of the normal 30 requests remain**. The RBLXValue recovery watchdog job [#161404724591](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195424255) explicitly declined automatic dispatch because it requires 30 available requests for a safe full refresh. Do not reset the ledger or consume the 30-request reserve without explicit approval.
- Fixed the scan scheduler continuation guard: the RBLX snapshot gate now publishes `rblx_snapshot_fresh=true` only after successful validation, and automatic retry continuation after a refresh-job failure now requires that output. A stale RBLX snapshot therefore cannot trigger a futile auto-chain; Chroma refresh failures still retain their retry path. Commits: `efb8266` (workflow), `27eefbb` and `52610b4` (regression tests).
- Main CI [#52195328224](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195328224) passed **1,234 tests twice**, dashboard JavaScript validation, Cloudflare fallback scheduler tests, repository-wide Ruff, Ruff F, strict typed-module Ruff, and mypy. Both suite passes verified that `data/` remained untouched.
- First production scheduler run on the new workflow [#52195308356](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/52195308356) correctly failed closed at the stale RBLX gate; no scan or Chroma refresh was run from that event. Do not report scanner recovery until a fresh, fully validated 214-weapon RBLXValue archive exists and a subsequent live scan completes successfully.
