# Current engineering report

## Live incident — 2026-12-13 18:10 UTC

Production remains fail-closed because the offline RBLXValue Supreme snapshot was fetched at 2026-12-11 19:41:07 UTC (about 46.5 hours old), beyond the 36-hour production limit. The dedicated Chroma 7D snapshot is complete (222/222) but was fetched at 14:07:05 UTC on Dec 13 (about 4.1 hours old), beyond the 30-minute limit. Neither snapshot is eligible for live alerts.

**PR #394 is merged** (`da9c0ac87a99ac92593c2dda907ba27c67a18867`). **PR #395 is also merged** (`9c516ce127aeca6eb4266fde46d3ff16d0f2a6ce`); it adds the local read-only Telegram quarantine report. Run `python -m tools.telegram_uncertain_report --directory data` after restoring the `state` branch data locally. The report excludes URLs, source ad IDs, and Telegram message content and never mutates state. **PR #396 is now merged** (`3bdab68a1562b6a8a92c88adf11f3e78d7675498`); the `Telegram Uncertain Delivery Report (read-only)` workflow lets an authorized repo user run it from Actions and download a one-day artifact with no state writes or Telegram calls. The live scheduler now validates the offline RBLXValue archive before starting the Chroma refresh or scanner. Its first post-merge run [#49142653961](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142653961) rejected the stale Supreme snapshot (165,989 seconds old), skipped both the Chroma refresh and scanner jobs, and entered the normal ten-minute retry path. No live scanner cycle or trade alert was started by that run. The subsequent automatic retry [#49144872774](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144872774) again rejected the stale snapshot (167,243 seconds old), skipped the scanner, and continued the retry loop without API requests or trade alerts.

Exact-head PR #394 CI [#49142410107](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142410107) and post-merge main CI [#49142654016](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142654016) both passed **1,182 tests twice**, Ruff, mypy, dashboard JavaScript, and data-integrity checks.

The earlier RBLXValue collector failures [#49059611216](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49059611216) and [#49085169211](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49085169211) failed before any API dataset request because the temporary validator was missing its sibling import. PR #391 fixed both workflow jobs, but the provider path still needs a natural successful collection. The watchdog's 12-hour recovery cooldown from the 08:05 UTC dispatch expires at 20:05 UTC; if the watchdog runs and the shared budget check passes, it may dispatch automatically. The next configured RBLXValue cron is 23:30 UTC. Do not force a manual dispatch or reset the budget. If HTTP 403 occurs, a human must view the provider's required ad and explicitly confirm renewal; no ad interaction is automated.

The rolling ledger has 30 stored historical timestamps but zero requests in the last 24 hours; 30 routine requests are available while the hard cap remains 60 and the 30-request reserve is protected. No manual API call, ledger reset, or reserve use occurred. The durable state branch currently contains six uncertain Telegram IDs and six matching context records (the previous checkpoint said five); none overlaps the confirmed alerted-ID set, so all six remain quarantined and untouched.

A natural failed scan [#49118140525](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49118140525) passed failed-checkpoint validation; its persistence audit was unchanged, so the changed-checkpoint write path still needs a naturally occurring case.

**Canonical operating checkpoint:** [MM2PROJECT_STATUS.md](MM2PROJECT_STATUS.md)  
**Functional main SHA at this checkpoint:** `3bdab68a1562b6a8a92c88adf11f3e78d7675498`

Post-merge main CI after #396 [#49144354862](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144354862) and the latest documentation-only checkpoint update [#49144870878](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49144870878) both passed **1,188 tests twice** plus Ruff, mypy, dashboard JavaScript, and data integrity.

## Latest verified quality gates

- PR #386: **1,175 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #388: **1,178 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #389: **1,179 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #391: **1,180 tests passed twice**; Ruff, mypy, dashboard JavaScript, data-directory integrity, and ROBASE Pricing Tests passed.
- PR #392: **1,180 tests passed twice**; ROBASE Pricing Tests passed.
- PR #393: **1,181 tests passed twice**; ROBASE Pricing Tests passed.
- PR #394: **1,182 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-integrity checks passed.
- PR #395: **1,187 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-integrity checks passed.
- PR #396: **1,188 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-integrity checks passed.
- PR #389 post-merge main CI run [#48975033679](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48975033679) completed successfully.
- Post-merge main CI after #392, run [#49138457420](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138457420), passed **1,181 tests twice**, Ruff, mypy, dashboard JavaScript, and data integrity.
- Post-merge main CI after #393, run [#49138929384](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138929384), passed 1,181 tests twice.
- Post-merge main CI after #394, run [#49142654016](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49142654016), passed 1,182 tests twice plus Ruff, mypy, dashboard JavaScript, and data integrity.
- Historical 1,015-versus-1,016 discrepancy is superseded. Historical pre-v13 baseline: **387 tests**.

## Operational snapshot — 2026-12-12

- Chroma 7D refresh #48971867192 succeeded at 12:02 UTC; a later refresh and dependent scanner chain were still in progress at 12:35 UTC.
- Last fully inspected 222-item snapshot: 185/214 weapons pass, 24 have no usable Chroma 7D price, and 5 have fewer than 3 completed sales.
- Offline RBLXValue snapshot fetched 2026-12-11 19:41:07 UTC: 214 Supreme values, 212 Stability values. No newer Dec 12 snapshot was published.
- Scheduled RBLXValue event #48930411020 failed safely at the 30/30 routine cap. The next API request was refused before transmission; the 30-request reserve was preserved.
- One budget warning was sent and durably recorded at bucket 100 (message ID 13182); pending is null. The intended 80% bucket and production restart-dedupe remain unverified.
- That scheduled event began at 04:22:59 UTC, inconsistent with the configured 11:30/23:30 UTC cron. Schedule timing remains under investigation.
- Latest persisted daily metrics: 861 scans, 19 alerts, 0 scan failures, 0 live RBLXValue requests; watch index 4,292; oldest watch age ~21.1h. Among 18 valid alert-age samples, average feed age at alert was ~3m25s and average scanner-observed delay ~1.2s.

## Open verification gates

- #245: cursor/feed coverage and zero-silent-drop guarantee remain unproven.
- #326: natural failed scan #49118140525 passed checkpoint validation and the persistence audit was unchanged; the changed-checkpoint write path still needs a natural case that actually changes checkpoint data. Do not induce one.
- #327: schedule timing, 80% bucket, and production restart dedupe remain open.
- #328: external fallback scheduler not deployed; Cloudflare Workers Free requires explicit owner approval.
- #330: weekly report remains disabled pending authorization.
- #377: Telegram stale marker remains a proposal only.
- #383: ineligible weapon list is not yet surfaced in the weekly report.
- Six uncertain Telegram IDs and six matching context records are currently persisted; the earlier checkpoint's count of five was incomplete. #387's manual-review procedure is now supported by the read-only #395 report; no automatic clearing or resend.
- `scanner.py` remains a 7,026-line monolith. Continue small behavior-preserving extractions.
- `market_intelligence/` contains trading, portfolio, downgrade-planner, and AI-advisor modules but is not wired into production. Any future wiring must start behind feature flags in shadow/report-only mode.

## Historical records

Historical engineering phases are preserved in [docs/archive/REPORT.md](docs/archive/REPORT.md) and [docs/archive/PROJECT_STATUS_HISTORY.md](docs/archive/PROJECT_STATUS_HISTORY.md).
