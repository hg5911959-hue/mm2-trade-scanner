# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-12  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Latest functional main commit before this documentation-only cleanup:** `5784aab91911722ba997c134c5399a7b8117287d`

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
- **#375** — clarified the cron-job.org PAT-storage security risk; no external scheduler was configured.
- **#376** — removed contradictory documentation that suggested storing a PAT in cron-job.org; regression test added.
- **#378** — added a strict Chroma eligibility formatter for the exact 214 weapons and their failed gates. It runs only when the report's cash-summary mode is enabled; weekly report remains disabled and `CASH_FILTER=false`.
- **#380** — added daily watch-index size and oldest-entry-age metrics plus weekly growth/peak reporting. No watch TTL, pruning, pagination, or selection behavior changed.
- **#384** — separated feed first-seen from scanner first-seen; per-alert ages are recorded in `history.csv`, daily metrics, and the weekly summary. Missing, invalid, and future timestamps are excluded rather than treated as zero.
- PR #384 exact-head CI: **1,172 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity checks passed.
- Post-merge main CI [#48907599691](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48907599691) completed successfully: 1,172 tests passed twice, all Ruff/mypy/JS checks passed, and the data-directory hash was unchanged.

## Current verified data

- Latest dedicated Chroma snapshot: `2026-12-12T00:29:49Z`; all 222 catalogue rows are present and the refresh reports success.
- Current weapon eligibility from that snapshot: **185/214** pass the price and sample gates; **24** have no usable Chroma.gg Price (7d); **5** have fewer than 3 completed sales. The older 24+4 / 186 count is superseded by this newer snapshot.
- The five under-sampled weapons are Chroma Blizzard (1 sale), Chroma Snow Dagger (2), Chroma Snowcannon (1), Chroma Sunset (1), and Constellation (2). Do not relax the minimum-sales gate.
- The 24 with no usable 7D price: Cane, Chroma Alienbeam, Chroma Bauble, Chroma Constellation, Chroma Evergreen, Chroma Evergun, Chroma Ornament, Chroma Raygun, Chroma Snowstorm, Chroma Sunrise, Chroma Traveler's Gun, Chroma Vampire's Gun, Chroma Watergun, Cookiecane, Cotton Candy, Cowboy, Ghost, Glitch1, Glitch2, Golden, Laser, Phaser, Prince, Shadow.
- Latest offline RBLXValue snapshot: fetched `2026-12-11T19:41:07Z`; 214 Supreme values and 212 Stability values. Missing Stability remains fail-closed.
- Read-only budget check at 00:40 UTC: 36 timestamps stored, 24 within the rolling 24h window; normal cap 30, hard cap 60, reserve 30. `rblxvalue_budget_warning.json` is still absent.
- Next scheduled RBLXValue slot: **2026-12-12 11:30 UTC / 12:30 Algeria**. Do not manually dispatch or reset the ledger to force the warning.

## Verified production evidence

- Run [#48904650439](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48904650439) completed successfully, including scan, state persistence, and scheduler continuation.
- Repeated feed pages reported `complete=True`, `seen_boundary=True`, and one bounded lookahead page. Identity coverage was 214/214; 8 non-weapons excluded; raw duplicate count 0; pending backlog 0; all five uncertain Telegram deliveries preserved.
- Watch index moved from about 6,021 to 5,944 while oldest age stayed near 24h. This supports TTL turnover but does not prove zero silent drops.
- The Cash scanner logged `requests_this_run=0` for RBLXValue. One immediate qualified alert was sent during the run.
- The first production scan after PR #380 is still being checked for persisted watch-growth metrics; the first scan after PR #384 is also pending. Do not claim runtime verification until those runs complete.

## Remaining verification and work

1. **#245 — feed coverage:** keep auditing cursor boundaries, outages, backlog growth, and 24h expiry. Metrics improve observability but do not prove an external zero-miss guarantee.
2. **#326 — failed-scan persistence:** implementation and isolated Git integration tests are merged. Wait for a naturally failed production scan; do not induce one.
3. **#327 — RBLXValue budget warning:** after the next scheduled run, verify <=30 routine requests, at most one correctly bucketed warning, persisted pending/sent state, no duplicate after restart, and the 30-request reserve. Do not reset or manually spend the ledger.
4. **#328 — fallback scheduler:** no external service deployed. Cloudflare Workers Free is a researched candidate (encrypted secret binding and free Cron Triggers), but requires explicit approval and a test plan before account setup/deployment. cron-job.org PAT storage is not verified safe.
5. **#377 — Telegram stale marker:** separate feed age and scanner-observed latency are implemented; the proposed Telegram stale marker remains unimplemented until its threshold and wording are approved.
6. **#383 — ineligible-weapon weekly list:** #378 provides the formatter, but the weekly report intentionally has `CASH_FILTER=false` and tests forbid loading the cash catalogue in that mode. The safe path is a sanitized precomputed eligibility summary in state; do not bypass the existing test or enable the weekly workflow.
7. **#330 — weekly report authorization:** weekly-report workflow remains disabled. Do not enable it without resolving the existing approval gate.
8. **Source canaries:** Chroma refresh already validates 222 fresh item pages and the exact Chroma.gg 7D schema; RBLXValue validates metadata, pagination, item dictionaries, and unique slugs. Required-field schema canaries and response fixtures remain to be added.
9. **Scanner modularity:** continue one small behavior-preserving extraction per PR. Keep public entry points and workflow commands unchanged; run the full suite twice.
10. **Quarantined Telegram deliveries:** design a read-only report and manual-review procedure for the five uncertain deliveries. Nothing is cleared automatically.
11. **Documentation:** this file is the single canonical checkpoint. Historical stacked checkpoints are archived under `docs/archive/`; `PROJECT_STATUS.md` is only a compatibility pointer.
12. **Code quality and planned features:** expand mypy/Ruff module by module without mass reformatting. `market_intelligence/` is not yet wired into production; any integration must start in feature-flagged shadow/report-only mode. Telegram search and buy→swap→sell suggestions must use only verified data and the offline Supreme snapshot.

## Safety reminders

- Never induce a live failure or manually dispatch RBLXValue just to test a notification.
- Never reset the rolling API ledger.
- Never clear or resend the five uncertain Telegram deliveries.
- Never enable the weekly report or external scheduler as a side effect of documentation work.
