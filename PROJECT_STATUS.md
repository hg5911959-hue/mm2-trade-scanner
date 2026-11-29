# MM2 Trade Scanner — Current Project Status

**Last verified:** 2026-11-29 01:31 UTC (PR #298 CI run #2631, production run #938, 340-post cursor audit, and quarantine source recheck verified)  
**Production branch:** `main`  
**Current main commit:** `26801450c4d024ba17621620c22d98ffaf36c040`

This file is the current hand-off checkpoint. It records verified production behavior and the next safe work items. Do not treat an open draft PR as production code.

## Production invariants — do not change casually

- **Feed:** structured BloxSwaps API v2; do not silently fall back to HTML scraping.
- **Cash price source:** ROBASE snapshot, selecting **Chroma.gg Price (7d)** and **completed sales (7d)** only. No 30-day price, StarPets, or all-marketplaces fallback in production.
- **Minimum sample:** at least 3 completed Chroma.gg sales in the 7-day window. Unverified, stale, missing, and low-sample rows remain blocked.
- **Trade decision:** exact BloxSwaps/ROBASE weapon identity; cash filter enabled; minimum estimated profit USD 2; minimum margin 5%. Supreme Value and Stability are informational only and never cash filters.
- **Supreme/ Stability reference:** sourced through the RBLXValue official API archive. Telegram display uses Supreme `value_source_b` and RBLXValue Stability. The production cash scan does not call the RBLXValue API.
- **Third-party data-rights:** The user shared written authorization from Supreme Values administration dated **2026-11-26**. Its stated scope permits accessing, extracting, processing, and displaying public Supreme price-list, Demand, Rarity, and Stability data for the MM2 project, subject to no distortion, no ownership/IP/trademark claims, and clear attribution. The archive records matching authorization metadata and attribution. The copy previously shared did not show a signature or independent verification, so retain the original correspondence as the proof of permission and keep the stated conditions enforced. Supreme's public terms otherwise prohibit reuse in applications/bots without permission; RBLXValue's terms disclaim ownership of third-party source data, so API access or attribution alone is not a substitute for the direct Supreme authorization. Sources: [Supreme Values terms](https://supremevalues.com/tos), [RBLXValue terms](https://rblxvalue.com/policy/tos), [RBLXValue API field documentation](https://docs.rblxvalue.com/v2/getting-started).
- **Delivery:** individual Telegram alerts, persisted delivery guard before send, uncertain deliveries quarantined, definite failures queued for retry. Never automatically resend an uncertain delivery.
- **Pagination:** preserve the 1,000-page overall safety ceiling and 25-page pending-cursor fallback. Do not lower page limits without evidence that cursor/boundary handling remains complete.
- **State:** preserve the separate `state` branch and validated persistence workflow. Do not reset dedupe, seen, pending, watch, or quarantine state during refactors.

## Changes merged into main

- **PR #289:** stricter Ruff checks and mypy for the typed configuration modules.
- **PR #290:** unmatched-name retention policy (14 days), preserving active and invalid-timestamp records.
- **PR #291:** prune the unmatched registry at scan start, including scans with no new unmatched names. Registry read/write failures are non-blocking for live scanning.
- **PR #292:** dashboard now displays cash-eligible catalogue items and every blocked item with its reason. It distinguishes missing Chroma data, zero 7-day sales, and low sample. Also corrected README price/fee wording, pagination documentation, and centrally parsed configuration documentation. Added a Node syntax check for dashboard JavaScript to PR CI.
- **PR #293:** suppress only the transient `ROBASE price not freshly verified` message from identity diagnostics in cash mode. Genuine missing/low-sample cash-price gaps remain visible.
- **PR #294:** extracted feed diagnostics and listing deduplication/history persistence from `scan_once`, preserving private-history fail-open and public-history fail-closed behavior.
- **PR #295:** extracted `mark_alerted`, `mark_pending`, and `mark_seen_ad` into typed, tested helpers in `tools/scan_state_actions.py`. The new module is included in strict Ruff and mypy checks.
- **PR #297:** replaced the fixed long-session finish buffer with an adaptive reserve: a 60–90 second baseline, expanded to at least twice the slowest completed cycle plus 10 seconds. It keeps the 540-second deadline and 30-second polling interval; it does not alter feed pagination or offer selection.
- Old PR #288 was closed as superseded by the current-main version in PR #294.

## Latest verified production data

### ROBASE cash catalogue

- Snapshot fetched: **2026-11-29 01:16:01 UTC** during production run #938.
- **222/222** catalogue items; snapshot complete; **0** item-page failures; 222 item pages were unchanged from the prior verified snapshot.
- **201** rows have a Chroma.gg 7-day price; **200** are cash-eligible (price present and at least 3 completed 7-day sales).
- **22** are blocked: **1** low-sample and **21** without Chroma.gg 7-day price. The minimum 3-sale rule and 7-day-only price basis remain unchanged.
- Dashboard deployment for the current dashboard change completed successfully.

### RBLXValue reference archive

- Latest archive fetched: **2026-11-28 19:00:58 UTC**.
- 214/214 exact weapon identities; 214 Supreme values; 212 Stability values; 156 blended estimates.
- The persisted rolling-24-hour ledger shows **36/60** requests used (**24 remaining**) at **19:00:58 UTC**. The production scan itself used **0** RBLXValue API requests.
- At the end of run #936 (01:03:53 UTC), the archive was about **6.05 hours** old; the API dataset's `last_updated` remained **2026-11-28 12:02:34 UTC**, about **13.02 hours** old. The snapshot remained informational only and was not queried during cash scanning. The daily-history workflow is configured for **11:30 and 23:30 UTC**; the next scheduled capture is **11:30 UTC**.

### Durable scanner state

- Unmatched-name registry: **538** entries after 60 expired diagnostic entries were pruned.
- Pending rechecks: **0**.
- Telegram uncertain-delivery quarantine: **3** unresolved IDs. A read-only recheck at **2026-11-29 01:30 UTC** found that all three BloxSwaps source-post endpoints now return authoritative HTTP 404. This confirms the source listings are no longer available but does **not** prove whether Telegram delivered the messages. Keep all three records quarantined for audit; never auto-resend or delete them.
- Latest persisted metrics are split by UTC date: **2026-11-28** — **2,105** scans, **334** alerts, **0** scan failures; **2026-11-29** through run #938 (**01:23:47 UTC**) — **134** scans, **19** alerts, **0** scan failures. State branch checkpoint commit: `0fa3c30daf9ef154ffa6221de6746afbf77dcd6c`.

## Earlier completed live scans

**Run `46180861602`**, commit `4ce51c5e9c188b3b682f50ac41b7324554d63659`:

- 14/14 scan cycles succeeded in 420 seconds.
- Every cycle reached the seen boundary and logged `complete=True`; feed depth ranged from 4 to 11 pages.
- Slowest cycle: **19.7 seconds**.
- One cash trade alert was accepted by Telegram: estimated profit **$3.91**, confirmed in about 0.52 seconds. A separate maintenance message was also accepted.
- No delivery failure or new uncertain delivery; the two historical quarantine IDs remained quarantined.
- The transient ROBASE freshness message was not added to the unmatched identity registry.

**Previous run `46180242825`**, commit `534195bb8c146a836bde337dda637d6c8646256c`:

- 14/14 cycles succeeded in 420 seconds; every cycle reached the seen boundary and logged `complete=True`.
- One cash trade alert was accepted: estimated profit **$6.72**, confirmed in about 0.44 seconds.
- No delivery failure or new uncertain delivery.

Both runs had zero scan-cycle failures and zero pending rechecks.

**Adaptive-policy validation:** run `46181949487` on current `main` commit `26801450c4d024ba17621620c22d98ffaf36c040` completed successfully:

- **16/16** cycles in **480 seconds**, compared with the previous fixed-reserve baseline of 14 cycles / 420 seconds.
- All 16 cycles logged `complete=True` and `seen_boundary=True`; page depth ranged from 3 to 12 pages (**83 pages / 1,660 API posts** total).
- The parser saw **886 candidate cards**; 54 additions and 166 offers were excluded by category, 505 remained after wildcard filtering, and owner profiles were parsed for **505/505** of those listings.
- Slowest cycle: **20.3 seconds**; median: **2.4 seconds**.
- Three cash trade alerts were accepted by Telegram, with estimated profits **$2.28**, **$2.28**, and **$2.25**. Confirmed delivery latency was about **0.52–0.54 seconds** each.
- The scan-results summary was also accepted. No send errors, no new uncertain deliveries, and no pagination warnings.
- Persisted state after the run: **1,696** scans, **238** alerts sent, **0** scan failures, **0** pending rechecks, **538** unmatched-name entries, and the same **2** historical quarantine IDs.

This validates the first adaptive live run. Repeatability has since been confirmed by successful scan and persistence jobs in runs #927–#930. Runs #930–#935 have continued to complete 16/16 scan cycles with pagination boundaries confirmed. Runs #932–#935 completed their scan, persistence, and ten-minute continuation jobs successfully. Run #935's continuation job was independently rechecked at 00:56 UTC and confirmed successful.

## Historical repeatability checks after the first adaptive run

**Run #929** (ID `46203065361`), on main commit `26801450c4d024ba17621620c22d98ffaf36c040`:

- **15/15** scan cycles succeeded in **463.1 seconds**.
- All **15/15** pagination passes logged `complete=True` and `seen_boundary=True`.
- **6** trade alerts were accepted; Telegram Bot API accepted **7** messages total.
- The run, state-persistence job, and chain-continuation job all completed successfully.

**Run #930** (ID `46203857096`), on the same main commit:

- **16/16** scan cycles succeeded in **480.0 seconds**.
- All **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **4** trade alerts were accepted; Telegram Bot API accepted **4** messages.
- Across the run, **64 pages / 1,280 API posts** were processed. Candidate accounting balanced exactly: **636** cards = **50 Ajouts + 93 Offres + 29 single-sided posts + 464** remaining after the wildcard filter; direct owner-profile parsing succeeded for **464/464**.
- The **4** Telegram confirmations took **369.1–438.5 ms** (mean **411.7 ms**). Feed-refresh-to-alert latency had a **8.50-second median** and **147.86-second maximum**; the maximum is retained as a latency outlier to monitor.
- The watch recheck directly confirmed **54** watched listings as unavailable via HTTP 404 and removed them; pending rechecks remained **0**.
- Scan and state-persistence jobs completed successfully. The chain-continuation job was still waiting for its scheduled ten-minute handoff at the time of verification.
- Persisted state commit: `821bf5b5ba82d532e8855051474bbefb14be45b5`.

## Historical live verification — run #931

**Run #931** (`46204657050`) completed successfully on main commit `26801450c4d024ba17621620c22d98ffaf36c040`:

- **16/16** cycles succeeded in **480 seconds**; state persistence succeeded and the ten-minute chain handoff completed.
- **74 pages / 1,480 API posts** were processed; every pagination pass logged `complete=True` and `seen_boundary=True`.
- Candidate accounting balanced exactly: **654** cards = **52 Ajouts + 157 Offres + 88 single-sided posts + 357** remaining after the wildcard filter; owner-profile parsing succeeded for **357/357**.
- **2** trade alerts were accepted. Telegram confirmation times were **313–406.8 ms**; feed-refresh-to-alert latency was **21.77–129.87 seconds**.
- **58** watched listings were removed only after authoritative direct HTTP 404 checks. Pending rechecks remained **0**; all **3** uncertain Telegram deliveries remained quarantined.
- Persisted state commit: `3a020229ff671ed0f0a8bcc05dcfd3187a8db9ad`; last-success checkpoint: **2026-11-29 00:13:11 UTC**.

## Latest live verification — runs #932–#938

**Run #934** (`46207090879`) completed all scan, persistence, and chain-continuation jobs successfully on production `main`:

- **16/16** scan cycles succeeded in **480 seconds**; all **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **321 pages / 6,420 API posts** were processed. Candidate accounting balanced exactly: **1,348** cards = **63 Ajouts + 854 Offres + 58 single-sided posts + 373** remaining after the wildcard filter; owner-profile parsing succeeded for **373/373**.
- **2** trade alerts were accepted; Telegram confirmation times were **514.4–549.3 ms**, with feed-refresh-to-alert latencies of **50.79 and 51.30 seconds**.
- **46** watched listings were removed only after direct HTTP 404 checks; pending rechecks remained **0** and the same **3** uncertain Telegram deliveries remained quarantined.

**Run #935** (`46207904739`) completed scan, state-persistence, and chain-continuation jobs successfully (rechecked at **00:56 UTC**):

- **16/16** scan cycles succeeded in **480 seconds**; all **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **102 pages / 2,040 API posts** were processed. Candidate accounting balanced exactly: **672** cards = **34 Ajouts + 209 Offres + 62 single-sided posts + 367** remaining after the wildcard filter; owner-profile parsing succeeded for **367/367**.
- **1** trade alert was accepted; feed-refresh-to-alert latency was **7.92 seconds**. Telegram request confirmations were **393.2–444.5 ms**.
- **55** watched listings were removed only after direct HTTP 404 checks; pending rechecks remained **0** and all **3** uncertain deliveries remained quarantined.

Runs **#932 and #933** also completed successfully. Run #936 is the latest verified production run (details below); persisted metrics through its completion show **102 scans, 15 alerts, and 0 scan failures** for 29 November. State branch checkpoint commit: `4d2f3f610a57a9cb76e5d1063dbca2b3afd7677d`.

**Run #936** (`46208713063`) completed all scan, persistence, and ten-minute chain-continuation jobs successfully on production `main` commit `26801450c4d024ba17621620c22d98ffaf36c040`:

- **16/16** scan cycles succeeded in **480 seconds**; all **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **161 pages / 3,220 API posts** were processed (page depth increased from 8 to 12). Candidate accounting balanced exactly: **904** cards = **32 Ajouts + 398 Offres + 77 single-sided posts + 397** remaining after wildcard filtering; direct owner-profile parsing succeeded for **397/397**.
- **6** trade alerts were accepted by Telegram. Request confirmations took **463.5–502.6 ms**; feed-refresh-to-alert latency ranged **6.19–179.09 seconds** (median **27.40 seconds**; the maximum remains a latency outlier to monitor).
- **72** watched listings were removed only after authoritative direct HTTP 404 checks; pending rechecks remained **0** and all **3** uncertain deliveries remained quarantined.
- The run produced and persisted state/diagnostic artifacts; the state-persistence job and ten-minute chain-continuation job both succeeded. The complete run finished successfully at **01:25:37 UTC**, and automatic run **#939** started at **01:25:34 UTC** on unchanged production `main`. No scan failures; production RBLXValue requests remained **0**.

**Run #937** (`46209523160`) completed its scan, state persistence, and ten-minute chain continuation successfully on unchanged production `main` commit `26801450c4d024ba17621620c22d98ffaf36c040`:

- **16/16** scan cycles succeeded in **480 seconds**; all **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **161 pages / 3,220 API posts** were processed. Candidate accounting balanced exactly: **904** cards = **32 Ajouts + 398 Offres + 77 single-sided posts + 397** remaining after wildcard filtering; owner-profile parsing succeeded for **397/397**.
- **6** trade alerts were accepted; Telegram request confirmations were **463.5–502.6 ms**. Feed-refresh-to-alert latency ranged **6.19–179.09 seconds** (median **27.40 seconds**).
- **72** watched listings were removed only after direct HTTP 404 checks; pending rechecks remained **0**; all **3** uncertain Telegram deliveries remained quarantined.

**Run #938** (`46210322521`) completed its scan and state-persistence jobs successfully on the same unchanged `main` commit; the ten-minute continuation job was still in progress at the last check:

- **16/16** cycles succeeded in **480 seconds**; all **16/16** pagination passes logged `complete=True` and `seen_boundary=True`.
- **138 pages / 2,760 API posts** were processed. Candidate accounting balanced exactly: **796** cards = **27 Ajouts + 346 Offres + 44 single-sided posts + 379** remaining after wildcard filtering; owner-profile parsing succeeded for **379/379**.
- **2** trade alerts were accepted; Telegram request confirmations were **283.4–314.7 ms** and feed-refresh-to-alert latency was **15.92 and 19.37 seconds**. A separate scan-summary message was also accepted.
- Pending rechecks remained **0**; all **3** uncertain Telegram deliveries remained quarantined. The state artifact's last-success checkpoint is **2026-11-29 01:23:47 UTC**.

### Bounded independent source-ID check

At **01:22:39 UTC**, a read-only cursor walk captured **340 BloxSwaps posts** (100 + 100 + 100 + 40) using four successive pages. The first-page snapshot was compared with run #937's persisted `seen_ads`; the completed 340-ID sample was then compared with run #938's persisted ledger. Of the 340 sampled IDs, **288** were present in run #938's `seen_ads`; **52** were absent. Direct detail lookups classified all 52: **48** had explicit `OFFER`, `UPGRADE`, or `DOWNGRADE` wildcard flags and were therefore excluded by the existing policy; **4** returned authoritative HTTP 404. No active, two-sided, no-wildcard post remained unexplained in this bounded sample. One clean post absent from #937, `cmx15b2qp0rlqm401nww920zr`, was discovered by #938 at **01:16:04 UTC** and persisted in `seen_ads` and `watch_ads` without a pending retry. This demonstrates the expected next-scan catch-up for a post arriving during the final #937 polling window. The audit is substantially stronger than a first-page check and matches #937's 340-post depth, but it is still a bounded live snapshot rather than a proof over every historical or future source post; cursor pages can change while the upstream feed is active.

## Code structure and validation

- `scanner.py`: **6,562 lines** on current `main`.
- `scan_once`: **433 lines** on current `main`; keep its non-idempotent Telegram delivery coordinator intact unless a proposed extraction preserves every caller patch point and has dedicated regression tests.
- Feed reporting, listing persistence, and scan-state mutations now live in focused helpers.
- CI runs the full isolated test suite twice, checks that tests do not mutate `data/`, runs repository-wide Ruff checks, stricter Ruff checks on typed utility modules, mypy on those modules, and the ROBASE pricing tests.
- PR #299 MM2 Scanner Tests and ROBASE Pricing Tests passed on head `bb5e8de5242a8c82815c08cc80eff20d0e156580` (835 scanner tests). PR #298 heads `a95f2629c211e9eae339143fabf71d5caf5e4a5b` and `80e45043d7bd0a7434fa2a89e98fad767dca7bab` passed runs #2630 and #2631 respectively, including the full isolated suite twice, data-immutability, dashboard JavaScript, repository-wide Ruff, stricter typed-module Ruff, and mypy. Later status-only commits on PR #298 are independently CI-gated; consult the PR checks for the latest head. No manual production workflow dispatch was used.

## Remaining work — continue in this order

1. The adaptive chain is confirmed operational through run #938: scan, persistence, and continuation all succeeded, and run #939 started automatically. Run #939 was in progress at the last verification. Continue monitoring scheduled runs; do not manually dispatch production scans.
2. The **3** quarantined Telegram deliveries remain unresolved at the transport layer. A fresh read-only check now returns HTTP 404 for all three source post IDs: `cmwyy8scj08oynj01ftuljcdn`, `cmx0zh39c0qdwm401n7kw92aj`, and `cmwuw7ijs02zkm601w99t5ob1`. This means there is no active listing to replay, but it does not prove whether Telegram delivered the original requests. Only Telegram-side message history can settle that; keep the records quarantined and never auto-resend or delete.
3. Maintain the Chroma.gg **7-day** price and completed-sales basis, the 3-sale minimum, and all blocked-item reasons. Do not fall back to 30-day, StarPets, or All marketplaces.
4. Continue the independent feed-coverage benchmark across multiple cursor pages and successive runs. The bounded first-page audit described above resolved the one ordinary post absent at #937: run #938 discovered and persisted it. This is useful evidence, but not yet a full source-to-scanner coverage proof; diagnostics artifacts still do not contain a complete per-post source-ID ledger.
5. Continue refactoring only when test monkeypatch compatibility and exact behavior can be preserved. Existing tests patch `scanner.parse_structured_initial_page`; keep that function in `scanner.py` rather than moving it into `tools/feed_pages.py` as part of a superficial line-count reduction.
6. Preserve the original 2026-11-26 Supreme Values authorization and enforce its scope: no distortion, no ownership/IP/trademark claims, and explicit attribution. Do not broaden the data fields or reuse scope beyond what the authorization states.
7. Revisit unmatched alias coverage only with exact, verified BloxSwaps/ROBASE identities. Never guess mappings.

## Other open PRs — not production changes

- **PR #203:** isolated RBLXValue blended-value shadow research. It does not alter live cash alerts; do not merge it into production valuation without a separate decision.
- **PR #159:** broad reliability/private-state migration draft on an old base and currently non-mergeable. Its checklist predates the 2026-11-26 authorization record and may also predate later artifact-sanitization changes; re-audit any individual item before reusing its changes. Do not merge it as-is.
- **PR #100:** separate cash-market/order-book and Discord ingestion work. Experimental and not part of the current BloxSwaps cash scanner path.


**Do not call the project 10/10 yet.** The latest production scan and persistence are verified, but the bounded source audit is not exhaustive and the three Telegram uncertain-delivery records still require independent delivery evidence. No PR has been merged and production `main` remains unchanged.
