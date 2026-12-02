# MM2 Market Intelligence — Project Status

Last verified: **2026-12-02 23:48 UTC**

Current release state: **production is running; final release is not yet approved.** PR #305 is merged. PR #306 is open and is the remaining production-freshness fix.

## Current GitHub checkpoint

- Main commit: `c8945ceb9274bc50c0cffa5340a9addc8c399bc9`
- PR #305 — independent ROBASE refresh dispatch: **merged**.
- PR #306 — bounded ROBASE freshness and safe partial-catalogue mode: **open, mergeable**.
- PR #306 head: `02a3a8ac1b20d43f8b745d8641b57bc3a36714b1`
- PR #306 latest-head scanner CI: **861 tests passed twice; Ruff and configured mypy checks passed**.
- PR #306 exact-head ROBASE live validation: **pending**. Do not merge until this check passes on the exact head above.

## Production facts

### ROBASE / Chroma.gg

Latest published price snapshot:

- Fetched: `2026-12-02T23:38:12Z`
- Catalogue: **222/222 rows**, complete, zero item-page failures.
- Item verification timestamps: `23:26:25Z` through `23:38:12Z`.
- Source: **Chroma.gg Price (7d) only**.
- Minimum sample: **3 completed sales in 7 days**.
- No guessed, substituted, or stale price is eligible.

Important catalogue distinction, confirmed against `tools/robase_identity.py` and the 994-entry BloxSwaps identity catalogue:

- 222 is the number of ROBASE catalogue rows, **not 222 weapons**.
- **214 actual weapon identities** map exactly; zero weapon identities are missing or ambiguous.
- The other **8 rows are pets/non-weapons** (`<3` and seven Chroma Fire pets) and are excluded from weapon matching.
- Of the 214 weapons, **188 currently meet price + 3-sale eligibility**, 5 have a low sales sample, and 21 have zero 7D sales.
- The catalogue-level count of 192 price/sample-qualified rows includes 4 pet rows; those pets remain excluded from weapon trades. Do not report 192 as the number of eligible weapons.

### Latest completed production scan

Run: `46996724483`

- **16/16 scan cycles succeeded**.
- **16/16 pagination passes completed**, each with `complete=True` and `seen_boundary=True`.
- Pagination ranged from 13–15 pages / 260–300 API posts.
- ROBASE loaded 222/222; 200 rows had a verified price, 22 had no price because of zero sales.
- No stale-page scan-cycle failures occurred in this run.
- No Cash opportunity qualified, so no Cash alert was sent.
- Three uncertain Telegram deliveries remained quarantined; no automatic resend occurred.
- State persistence completed at `2026-12-02T23:48:29Z`.

A preceding run, `46995046142`, demonstrated the remaining 23-minute freshness defect: 12/16 cycles succeeded and 4 later cycles failed as pages aged. That run also produced one valid Cash alert of **+$2.58**, accepted by Telegram; first-seen-to-alert was **1.49 seconds**. The later cycle failures are why PR #306 remains necessary even though the latest scan completed successfully with a newer snapshot.

Daily state metrics at the latest persisted checkpoint:

- Scans: 2,281
- Alerts sent: 91
- Scan failures: 123 (daily cumulative; includes earlier stale-price failures)
- Live RBLXValue API requests by the cash scanner: 0

### Telegram delivery quarantine

Exactly three message deliveries remain uncertain and must not be deleted or automatically resent:

- `3f62fc661f3ddb99e7206f1e`
- `623932dc3bc736224d9289d3`
- `b2b16167867a2cbce3a20d92`

Resolve these only through an explicit delivery reconciliation. Do not retry blindly.

### Informational value snapshot

The scanner loads the daily RBLXValue archive for Telegram reference information only:

- Snapshot: `2026-12-02T10:34:12Z` (13.11 hours old at the latest scan).
- 214 mapped Supreme-based values from RBLXValue's `value_source_b` field.
- 212 Stability values from RBLXValue.
- Informational only; these values do not filter or qualify Cash trades.
- No direct Supreme scraping. No live RBLXValue API calls in the production cash scan.

## PR #306 — required before final release

The 23-minute runtime page-age limit was too short for a 222-page free Reader refresh, the ten-minute scan cadence, and a nine-minute scan window. Pages could expire during the scan and cause later cycles to fail before evaluating offers.

PR #306 implements:

1. A **40-minute hard per-item runtime freshness bound**.
2. A **30-minute preflight threshold** that enters partial-catalogue mode before a page can expire during the scan window.
3. Strict publication validation remains unchanged: every page in a newly published snapshot must have been checked within 15 minutes.
4. In partial mode, only expired or malformed rows are downgraded; other individually fresh rows remain eligible. Invalid timestamps are never accepted as prices.
5. The same policy is applied to both live and reusable scanner workflows.
6. Regression tests cover 34-minute acceptance, 41-minute rejection, malformed timestamp handling, and preserving Surclassements/Déclassements while excluding Ajouts/Offres.

Latest-head test status: 861 tests passed twice; Ruff and mypy checks passed. The exact-head live ROBASE test is still pending. Merge only after all required checks pass on the exact PR head.

## Trading and scanner rules — do not regress

- Scan BloxSwaps independently of the price refresh job.
- Use only exact mapped ROBASE weapon identities; reject any listing with an unknown/out-of-catalogue item.
- Preserve item quantities and duplicates.
- Exclude Ajouts and Offres wildcard listings; retain Surclassements and Déclassements.
- Chroma.gg Price (7d) is the only cash-price source.
- Minimum completed-sales sample: 3.
- Minimum cash profit: **$2**; minimum margin: **5%**.
- Never show buyer price or resale haircut in the alert.
- RBLXValue value and Stability remain informational only.
- Never send unknown or unverified prices.
- Preserve Telegram idempotency and the three uncertain-delivery quarantine records.

## Comparison with the earlier 2026-11-22 baseline

Measured directly against baseline commit `baede287b9aab55af5ed71b99037b01553e65326`:

| Metric | 2026-11-22 baseline | Current main after PR #305 |
|---|---:|---:|
| Tests passing in the recorded baseline | 491 | 857 |
| `scanner.py` lines | 5,878 | 6,562 |
| `scanner.py` size | 271 KB | 294 KB |
| `scan_once` lines | 755 | 433 |
| `fetch_bloxswaps_all` lines | 514 | 32 |
| Top-level functions | 157 | 191 |
| Classes | 7 | 10 |
| Broad `except Exception` blocks in `scanner.py` | 25 | 30 |

The current architecture is materially more modular: `scan_once` is about 43% shorter and `fetch_bloxswaps_all` is now a small coordinator over extracted helpers. Test coverage has expanded substantially. However, the whole file is larger and the broad-exception count increased by five; do not claim the current version is better in every metric. These remain review items.

The configured mypy job currently checks three typed modules, not the entire legacy `scanner.py`. Full-project typing and a further review of broad exception boundaries remain engineering debt, not a reason to weaken production safety.

## Next actions — continue from here

1. Wait for PR #306's exact-head ROBASE live validation; do not merge a stale-head result.
2. If all checks pass, merge PR #306 using its exact head SHA.
3. Verify the first production scan after merge: 16/16 cycles, complete pagination, no stale-page cycle failures, state persisted, and no duplicate Telegram delivery.
4. Verify the next published ROBASE snapshot remains 222/222 complete and recalculate the 214-weapon / 188-eligible counts.
5. Rename the dashboard metric `Cash-eligible items` to a precise catalogue-level label, because the 192 row count includes four non-weapon pet rows.
6. Update this file again with the post-merge production run and final results.
7. Only then complete the final code-quality review and provide the final project rating.

**Do not call the project 10/10 or final until the exact-head PR #306 checks and post-merge production verification are complete.**
