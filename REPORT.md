# Current engineering report

## Live incident — 2026-12-13 17:12 UTC

The production scanner remains fail-closed because its offline RBLXValue snapshot is stale (last fetched 2026-12-11 19:41:07 UTC). Two scanner runs recorded 16 failed cycles each with zero live RBLXValue requests and no trade alerts. The Dec 13 collector run failed before the API step because its temporary validator was copied without the sibling `alert_freshness.py` import. **PR #391 is now merged** (`f985970778cd3670379846f6d9d78ea26efc3d46`); exact-head CI passed 1,180 tests twice, Ruff, mypy, dashboard JavaScript, data integrity, and ROBASE Pricing Tests. The optional ROBASE chart shadow also attempted to restore a Chroma snapshot older than its 30-minute limit. **PR #392 is now merged** (`69861f20409ff522df101430eccbae1ae153461d`); exact-head CI passed 1,180 tests twice and ROBASE Pricing Tests. Its new preflight skips stale optional inputs without weakening production checks.

The Chroma 7D snapshot is complete (222/222) but was last fetched at 14:07:05 UTC and is stale at this checkpoint. The RBLXValue request ledger and 30-request reserve remain intact; no ledger reset or manual API call was made. The merged RBLX workflow change does not trigger a collection on push because the workflow's push filter only watches `tools/rblxvalue_daily.py`; the next configured collection slot is 23:30 UTC (00:30 Algeria on Dec 14). The five uncertain Telegram deliveries remain quarantined. Production recovery still requires fresh validated RBLXValue and Chroma 7D snapshots. Post-merge main CI run [#49138457420](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138457420) completed successfully at 17:10 UTC with 1,181 tests passed twice plus Ruff, mypy, dashboard JavaScript, and data-integrity checks. PR #393 is now merged (`a0613386875b429dc2bc0de3cdee42ce7abeba53`): the optional chart shadow also requires a successful RBLXValue workflow run within 36 hours, matching the scanner's Supreme snapshot freshness contract. Exact-head CI passed 1,181 tests twice and ROBASE Pricing Tests.


**Canonical operating checkpoint:** [MM2PROJECT_STATUS.md](MM2PROJECT_STATUS.md)  
**Main SHA at this checkpoint:** `a0613386875b429dc2bc0de3cdee42ce7abeba53`

## Latest verified quality gates

- PR #386: **1,175 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #388: **1,178 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #389: **1,179 tests passed twice**; Ruff, mypy, dashboard JavaScript, and data-directory integrity passed.
- PR #391: **1,180 tests passed twice**; Ruff, mypy, dashboard JavaScript, data-directory integrity, and ROBASE Pricing Tests passed.
- PR #392: **1,180 tests passed twice**; ROBASE Pricing Tests passed.
- PR #393: **1,181 tests passed twice**; ROBASE Pricing Tests passed.
- PR #389 post-merge main CI run [#48975033679](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48975033679) completed successfully.
- Post-merge main CI after #392, run [#49138457420](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138457420), passed **1,181 tests twice**, Ruff, mypy, dashboard JavaScript, and data integrity.
- Post-merge main CI after #393 is run [#49138929384](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/49138929384); it was still in progress at 17:12 UTC.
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
- #326: wait for a naturally failed production scan to verify failure-only persistence; do not induce one.
- #327: schedule timing, 80% bucket, and production restart dedupe remain open.
- #328: external fallback scheduler not deployed; Cloudflare Workers Free requires explicit owner approval.
- #330: weekly report remains disabled pending authorization.
- #377: Telegram stale marker remains a proposal only.
- #383: ineligible weapon list is not yet surfaced in the weekly report.
- Five uncertain Telegram deliveries remain quarantined. #387 documents manual review; no automatic clearing or resend.
- `scanner.py` remains a 7,026-line monolith. Continue small behavior-preserving extractions.
- `market_intelligence/` contains trading, portfolio, downgrade-planner, and AI-advisor modules but is not wired into production. Any future wiring must start behind feature flags in shadow/report-only mode.

## Historical records

Historical engineering phases are preserved in [docs/archive/REPORT.md](docs/archive/REPORT.md) and [docs/archive/PROJECT_STATUS_HISTORY.md](docs/archive/PROJECT_STATUS_HISTORY.md).
