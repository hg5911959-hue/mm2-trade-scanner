# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-11 21:55 UTC  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Main:** `b20ebc8b61f30d6cf0c0dfc5eeefdb6c33d7fc33`  
**State:** core implementation merged; recent production scan and state persistence verified; run #48872794074 is currently active. Read `PROJECT_STATUS.md` for the detailed historical record.

## Non-regression rules

- Cash pricing is Chroma.gg Price (7d) only.
- At least 3 completed sales and at least $2 conservative cash profit; no extra percentage margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing/unverified fails closed. Do not filter the give side by Stability.
- Cash scanning performs zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue hard cap 60 requests per rolling 24h; normal collection cap 30; 30 reserved. Persistent ledger currently has 36 requests and must not be reset. At 23:30 UTC, 24 are predicted to remain, leaving 6 slots for the four baseline calls.
- Never guess missing, expired, unsupported, unmapped, or insufficiently sampled prices. Only the exact 222-item ROBASE catalogue is eligible (214 weapons + 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve all five uncertain Telegram deliveries and context records. Never clear or blind-resend.
- Preserve exact item identity, quantity, dedupe, pagination, and failed-scan state safeguards.

## Merged changes

- PR #358: Pet/weapon slug collision hardening.
- PR #360: failure-only checkpoint persistence.
- PR #361: durable last-delivered fingerprint and cash-profit baseline; values-only duplicate alerts suppressed; material changes can requalify.
- PR #362: real-Git integration tests for failure-only persistence.
- PR #363: 30-request normal RBLXValue budget with 60 hard cap and 30 reserve; workflow-only edits do not trigger an immediate collection.
- PR #363 exact-head CI: 1,129 tests passed twice, Ruff/F and mypy passed. Main post-merge scanner CI #48863490984 passed.

## Current data

- Chroma snapshot fetched 2026-12-11 20:40:12 UTC; all 222/222 pages passed 900-second freshness validation.
- Identity crosswalk resolves 214/214 weapons; 8 non-weapons are excluded. Of 214 weapons, 190 have a positive Chroma 7D price, 186 meet the minimum 3 completed sales, 24 have no usable 7D price, and 4 have a positive price but fewer than 3 sales. The 28 ineligible weapons remain fail-closed.
- RBLXValue offline snapshot fetched 19:41:07 UTC: 214 Supreme values, 212 Stability values, 214 exact identities.
- Cash scanner live RBLXValue API requests: zero.
- API rolling ledger on `robase-daily-history`: 36 requests; no reset; wait for timestamps to age out before the 23:30 UTC schedule.

## Verified production runs

- [48867291702](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48867291702): 16 cycles; one qualified Cash alert accepted by Telegram; profit $3.38; first-seen-to-alert 30.54s, feed-refresh-to-alert 92.88s.
- [48869075477](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48869075477): 16/16 cycles; complete pagination + bounded lookahead; 0 raw duplicates; 214/214 identity; pending backlog 0; no new Cash opportunity qualified; all five uncertain deliveries preserved. Maintenance notice was for 25 raw catalogue rows without usable 7D prices (24 weapons and one non-weapon), not Telegram delivery failure. Durable state persisted and timestamp verified at 20:48:22.945 UTC.
- [48872794074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48872794074): current run; Chroma freshness gate passed; scanner step active. Verify full completion and state/API-ledger persistence before counting it.

## Remaining gates

1. **#245 feed coverage:** continue live audits over cursor boundaries, outages, backlog growth, and 24h watch expiry. Internal accounting is strong but does not prove an external zero-miss guarantee.
2. **#326 failed-scan persistence:** implementation and isolated Git integration tests are merged; wait for a naturally failed production scan. Do not induce failure.
3. **#327 API warning:** old pure-policy PR #341 is not compatible with the new normal 30-request cap; revise it to warn at 24/30 and wire throttled notification/persistence safely. No live API requests from Cash scanning.
4. **#328 fallback scheduler:** still open; review independently to avoid unsafe concurrency changes.
5. **#364 docs checkpoint:** this branch updates both status files; merge only after exact-head checks pass.
6. Verify the 23:30 UTC RBLXValue refresh uses <=30 rolling requests and preserves the reserve; never reset the ledger.

