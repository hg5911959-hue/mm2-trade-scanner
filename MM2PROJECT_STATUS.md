# MM2 Market Intelligence — canonical resume checkpoint

**Updated:** 2026-12-11 22:00 UTC  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Main:** `d4233dff4d4e176b4fad6b69fff756221c6ee000`  
**State:** PRs #358–#365 are merged; latest production run #48872794074 completed successfully with a $5.47 Cash alert accepted by Telegram in 0.77s from scanner first-seen. Main CI and the next production chain after PR #365 are still being verified. Read `PROJECT_STATUS.md` for the full historical record.

## Non-regression rules

- Cash pricing is Chroma.gg Price (7d) only.
- At least 3 completed sales and at least $2 conservative cash profit; no extra margin gate.
- Same-offer Supreme from RBLXValue `value_source_b` must be non-loss (received >= given).
- Received-side Stability must meet the approved-label floor; missing/unverified fails closed. Do not filter the give side by Stability.
- Cash scanning performs zero live RBLXValue API requests; use only the daily offline snapshot.
- RBLXValue hard cap 60 requests per rolling 24h; normal collection cap 30; 30 reserved. Persistent ledger currently has 36 requests and must not be reset. At 23:30 UTC, 24 are predicted to remain, leaving 6 normal-budget slots for four baseline calls.
- Never guess missing, expired, unsupported, unmapped, or insufficiently sampled prices. Only the exact 222-item ROBASE catalogue is eligible (214 weapons + 8 non-weapons excluded).
- Qualified Cash alerts are immediate and individual.
- Preserve all five uncertain Telegram deliveries and context records. Never clear or blind-resend.
- Preserve exact item identity, quantity, dedupe, pagination, and failed-scan state safeguards.

## Merged changes

- PR #358: Pet/weapon slug collision hardening.
- PR #360: failure-only checkpoint persistence.
- PR #361: durable last-delivered fingerprint and cash-profit baseline; values-only duplicate alerts suppressed; material changes can requalify.
- PR #362: real-Git integration tests for failure-only persistence.
- PR #363: 30-request normal RBLXValue budget with 60 hard cap and 30 reserve.
- PR #364: canonical project resume checkpoint.
- PR #365: pure 80/90/100% warning policy for the 30-request normal budget. Telegram delivery wiring remains open.
- PR #365 exact-head CI: 1,146 tests passed twice; Ruff/F and mypy passed.

## Current data

- Chroma snapshot fetched 2026-12-11 20:40:12 UTC; all 222/222 pages passed freshness validation.
- Identity crosswalk resolves 214/214 weapons; 8 non-weapons excluded. Of 214 weapons, 190 have a positive Chroma 7D price, 186 meet the 3-sale minimum, 24 have no usable 7D price, and 4 have a positive price but fewer than 3 sales. The 28 ineligible weapons remain fail-closed.
- RBLXValue offline snapshot fetched 19:41:07 UTC: 214 Supreme values, 212 Stability values, 214 exact identities.
- Cash scanner live RBLXValue requests: zero.
- API rolling ledger on `robase-daily-history`: 36 requests; no reset. Wait for timestamps to age out before the next scheduled refresh.

## Verified production runs

- [48867291702](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48867291702): 16 cycles; one qualified Cash alert accepted; profit $3.38; first-seen-to-alert 30.54s; feed-refresh-to-alert 92.88s.
- [48869075477](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48869075477): 16/16 cycles; complete pagination + bounded lookahead; 0 raw duplicates; 214/214 identity; pending backlog 0; no new Cash opportunity qualified; five uncertain sends preserved; state persisted.
- [48872794074](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48872794074): full chain success; 16 cycles; up to 12 pages / 240 posts; zero raw duplicates; 214/214 identity; one Cash alert accepted by Telegram for $5.47; scanner first-seen-to-alert 0.77s; feed-refresh-to-alert 43.62s; next cycle suppressed duplicate; five uncertain historical deliveries preserved; state persisted at 20:57:45.625 UTC; API safety artifact uploaded; zero live RBLXValue requests.

## Remaining gates

1. **#245 feed coverage:** continue live audits across cursor boundaries, outages, backlog growth, and 24h watch expiry. Internal accounting is strong but does not prove an external zero-miss guarantee.
2. **#326 failed-scan persistence:** implementation and isolated Git integration tests are merged; wait for a naturally failed production scan. Do not induce failure.
3. **#327 API warning:** pure policy merged in PR #365; Telegram delivery and durable warning-state integration remain to be implemented and tested.
4. **#328 fallback scheduler:** still open; review independently to avoid unsafe concurrency changes.
5. Verify post-PR #365 main CI run #48874490383 and production chain #48874502206 / Chroma refresh #48874522651.
6. Verify the 23:30 UTC RBLXValue refresh uses <=30 rolling requests and preserves the reserve; never reset the ledger.

