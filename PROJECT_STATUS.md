# MM2 Market Intelligence — Project Status

Last verified: **2026-12-03 11:21 UTC**

Current release state: **production is running; final release is not yet approved.** PRs #305–#310 are merged. The ROBASE freshness and duplicate-refresh-dispatch defects are fixed in production; the active-check behavior has been verified in live workflow logs.

## GitHub checkpoint

- Main commit before this status update: `ed004d8ca8e635651c46cc16bb4f8ab99e612277`.
- PR #305 — independent ROBASE refresh dispatch: merged.
- PR #306 — bounded ROBASE freshness and safe partial-catalogue mode: merged as `1b3c473eb49788f7370d3992aaed6abb0dd83b97`.
- PR #307 — precise dashboard catalogue-count label: merged as `99b5a3d4bc4b564c22053e94e5735b39bf6bd855`.
- PR #308 — BloxSwaps pagination safety regressions: merged as `c6adefd769097737f904ef56c87af650f7e79182`.
- PR #309 — coordinated ROBASE refresh dispatches and prevented duplicate queue buildup: merged as `cdf4eaa745f5fd1be50a424e1b8fb611ba2d3bce`.
- PR #310 — six additional BloxSwaps pagination/interleaving regression tests: merged as `6f9c8b4f05f3fb8b7f3ddd44a11a59e5a1845b91`.
- PR #308 and PR #309 exact-head test suites: **867 tests passed twice**; repository Ruff, stricter typed-module Ruff, and configured mypy checks passed.
- Post-merge main CI on commit `cdf4eaa745f5fd1be50a424e1b8fb611ba2d3bce`: **867 tests passed twice**, Ruff and configured mypy checks passed.
- Post-merge main CI on PR #310 merge commit `6f9c8b4f05f3fb8b7f3ddd44a11a59e5a1845b91`: **873 tests passed twice**, Ruff and configured mypy checks passed.
- Latest documentation-only main CI on commit `ed004d8ca8e635651c46cc16bb4f8ab99e612277`: **873 tests passed twice**, Ruff and configured mypy checks passed.
- Documentation-only follow-up main CI on commit `90d09a2404ee514214fe4a249f4c83b5e8f052ec`: **867 tests passed twice**, Ruff and configured mypy checks passed.
- PR #309 live ROBASE validation passed on its PR head: **222/222 pages**, 203 verified, 191 cash-eligible, zero failures, using Jina Reader at 20 requests/minute.
- Current-main ROBASE Pricing run `47081918237` completed successfully; its full live validation step was skipped because the post-merge direct refresh had already published a fresh 222-row snapshot.

## Latest ROBASE / Chroma.gg snapshot

Dedicated branch: `robase-prices`

- Snapshot fetched: `2026-12-03T10:08:47Z`.
- Catalogue: **222/222 rows**, complete, zero item-page failures.
- All 222 pages were unchanged in that refresh; no refresh failures. The direct ROBASE path completed the refresh in about 17.5 seconds; no Jina fallback was needed.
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
- No listing qualified for the $2+ Cash-profit and 5% margin gates in this run, so zero trade alerts were expected.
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

### Freshness and API checkpoint at 11:17 UTC

- Dedicated Chroma.gg 7D snapshot fetched at `2026-12-03T11:13:11Z`: 222/222 rows, complete catalogue, zero item-page failures, 191 rows eligible under the current 7D sale/sample and positive-cash-price rule.
- RBLXValue archive remained `2026-12-02T10:34:12Z`, within the 36-hour display-only TTL. The next scheduled archive refresh is at 11:30 UTC.
- Persistent request ledger held 24 historical timestamps, with **0 requests in the rolling last 24 hours** at 11:16 UTC. No active key-block record was present. Do not poll or force API calls; let the scheduled job refresh the info-only archive.
- Production scan run `47093648894` was still in progress at this checkpoint; wait for all 16 cycles and durable state persistence before recording its result.

## Telegram delivery quarantine

Exactly three historical deliveries remain uncertain. Do not delete or automatically resend them:

- `3f62fc661f3ddb99e7206f1e`
- `623932dc3bc736224d9289d3`
- `b2b16167867a2cbce3a20d92`

Resolve only through explicit delivery reconciliation. Preserve Telegram idempotency and the existing quarantine.

## RBLXValue reference snapshot and API budget

- Latest archived RBLXValue snapshot: `2026-12-02T10:34:12Z`; 214 Supreme-based value fields and 212 Stability fields.
- Values come only from RBLXValue's `value_source_b` field; Stability comes from RBLXValue. No direct Supreme scraping.
- At 10:10 UTC on Dec 3, this snapshot was about 23.6 hours old and still within the **36-hour display TTL** enforced by `tools/supreme_telegram_info.py`. The scheduled workflow is configured for 11:30 and 23:30 UTC; a delayed daily refresh does not immediately remove the reference-only block. Cash qualification is unaffected.
- Persistent rolling API ledger: 12 requests in the active 24-hour window out of 60; 48 remain. Twelve older timestamps remain in the stored ledger but are already outside the rolling window.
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
- Minimum cash profit: **$2**; minimum margin: **5%**.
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

Measured on main after PR #306:

| Metric | 2026-11-22 baseline | Current |
|---|---:|---:|
| Tests in recorded baseline / current PR #308 suite | 491 | 867 |
| `scanner.py` lines | 5,878 | 6,562 |
| `scanner.py` size | 271 KB | 294 KB |
| `scan_once` lines | 755 | 433 |
| `fetch_bloxswaps_all` lines | 514 | 32 |
| Top-level functions | 157 | 191 |
| Classes | 7 | 10 |
| Broad `except Exception` blocks in `scanner.py` | 25 | 30 |

The architecture is more modular: `scan_once` is about 43% shorter and `fetch_bloxswaps_all` is a small coordinator. Test coverage has expanded substantially. However, the whole file is larger and broad exception handlers increased by five. Review each boundary carefully; do not replace deliberate best-effort isolation with unsafe exception narrowing.

The configured mypy job checks three typed modules, not the entire legacy `scanner.py`. Full-project typing and additional modularization remain engineering debt. Avoid a large refactor while production verification is active.

## Next actions — continue without losing this checkpoint

1. Verify post-merge main CI run `47094441959` and chained scan run `47093648894` complete successfully, including durable state persistence.
2. Verify the 11:30 UTC RBLXValue reference-only archive refresh; keep API calls within the 60/day fail-closed budget.
3. Continue monitoring the 10-minute scan chain and confirm active-refresh/active-scan checks prevent duplicate work.
4. Expand missed-listing tests for duplicate IDs across pages, empty intermediate cursor pages, feed reorder, new posts arriving during pagination, cursor expiry, and interrupted scans.
5. Measure first-seen-to-Telegram latency across more new listings; current 1.41-second first-seen and 23–49-second feed-refresh observations are samples, not universal guarantees.
6. Review the 30 broad exception boundaries and reduce `scanner.py` complexity incrementally, with tests after every isolated change.
7. Recheck the RBLXValue scheduled archive refresh at 11:30 UTC; reference data remains info-only and the Cash scanner must keep making zero live RBLXValue calls.

**Do not call the project 10/10 or final until the chained production scan, dedicated snapshot restoration, state persistence, missed-listing checks, and final code-quality review are complete.**
