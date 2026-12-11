# MM2 Market Intelligence — project resume checkpoint

**Updated:** 2026-12-11 20:00 UTC  
**Repository:** `hg5911959-hue/mm2-trade-scanner`  
**Current main:** `4e17290a5c873bd96f9f5de3d33345111b858d0f`  
**State:** production candidate; PR #363 API-reserve correction is pending exact-head CI. Read `PROJECT_STATUS.md` for the full release history.

## Non-regression rules

- Chroma.gg Price (7d) is the only cash-price basis.
- At least 3 completed sales and at least $2 conservative cash profit; no extra margin gate.
- Same-offer RBLXValue `value_source_b` / Supreme totals must be non-loss (received total >= given total).
- Received-side Stability must meet the configured minimum; missing/unverified values fail closed.
- Cash scanning performs zero live RBLXValue requests; use the daily offline snapshot.
- Hard RBLXValue ceiling 60 requests per rolling 24h, with 30 reserved. PR #363 enforces a 30-request normal cap; current ledger has 36 requests and must not be reset.
- No guessed prices, no unknown/expired prices, no items outside the 222 ROBASE weapon set.
- Send qualified Cash alerts immediately and individually.
- Preserve all five uncertain Telegram deliveries and their context. Never blind-resend or clear.
- Do not weaken full-state validation, Telegram idempotency, exact identity/quantity matching, or fail-closed pagination.

## Merged work

- PR #358: authoritative Pet/weapon identity collision hardening.
- PR #360: failure-only checkpoint allowlist persistence.
- PR #361: last-delivered offer fingerprint and cash-profit baseline; values-only re-alerts require >$0.01 profit improvement; material item/quantity changes remain eligible; uncertain sends remain quarantined.
- PR #362: real-Git integration tests for failed-scan checkpoint persistence.
- Main CI after PR #362: 1,127 tests passed twice, Ruff/F and mypy passed.

## Current data

- Chroma: 222/222 pages checked; 214 weapons, 8 non-weapons; 190 positive 7D prices; 186 meet 3-sale minimum; 28 weapon rows fail price/sample gates and stay ineligible.
- RBLXValue snapshot: 214 Supreme values, 212 Stability, 214 exact identities, fetched 2026-12-11 19:41 UTC.
- Current RBLXValue rolling ledger: 36 requests/60 hard ceiling. PR #363 must be green before merge; it caps normal use at30 and preserves30. At the next 23:30 UTC schedule, 24 requests are predicted to remain, leaving 6 slots for the 4 baseline snapshot calls.

## Latest live runs

- [48857120924](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48857120924): 16 cycles, complete pagination, zero raw duplicates, 214/214 identity coverage, 6 Telegram-accepted Cash alerts ($2.60–$8.93), five uncertain sends preserved.
- [48860529509](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48860529509): post-PR #361, 16 cycles, complete pagination, zero raw duplicates, one `already_alerted` skip, no replay of the six earlier alerts, five uncertain sends preserved, state persisted.
- [48861127501](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48861127501): post-PR #362; was still running at checkpoint time. Verify final status and durable state before counting it as a completed live run.

## Remaining gates

- **PR #363:** finish exact-head CI (full suite twice, Ruff/F, mypy); merge only if green. Do not trigger manual RBLXValue collection.
- **#326:** code and isolated bare-Git integration tests are merged. Wait for a naturally failed production scan to validate the failure-only path; do not induce a live failure.
- **#245:** continue repeated feed coverage audit across cursor boundaries, outages, backlog growth, and 24-hour watch expiry. Internal accounting is strong, but do not claim mathematical zero missed external-feed posts.
- **#332:** closed after post-merge idempotency verification.
- **#333:** closed; current Stability gate supersedes the earlier no-Stability wording.

## Immediate next steps

1. Complete PR #363 CI and merge only if all checks pass.
2. Verify the next scheduled RBLXValue refresh at 23:30 UTC respects the 30-request normal cap and 30-request reserve; never reset request timestamps.
3. Verify run #48861127501 completion and state persistence.
4. Keep #326 and #245 open until their operational evidence gates are met.

