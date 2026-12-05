# Chroma.gg daily pricing policy

The active cash-price source is **ROBASE's Chroma.gg marketplace data only**.

## Production and shadow paths

- Production cash evaluation uses the ROBASE Chroma.gg **7-day** price after the Chroma.gg fee.
- The isolated daily-chart shadow uses the previous completed Algeria-local calendar day's Chroma.gg price after the Chroma.gg fee.
- The daily selector never falls back to all-marketplace, Starpets, Bhopp, a rolling 7-day value, or an imputed price.
- An absent or null Chroma.gg series is treated as zero sales with a blank price only when the same fresh 7-day ROBASE snapshot also reports zero Chroma.gg sales and no price for that weapon. If the 7-day snapshot reports sales or a price, an absent daily series is a data-integrity failure. Missing dates within a valid series are recorded as zero sales and blank price; the archive never records a fabricated $0 price.
- A daily observation with fewer than 3 Chroma.gg sales is low-sample and is not cash-alert eligible.
- Missing, malformed, stale, or incomplete daily history fails closed. Dates outside the source's exposed Chroma history window are not backfilled as zero sales.

## Exact weapon universe

The current ROBASE snapshot contains 222 rows, but the exact BloxSwaps weapon identity map contains **214 weapons**. The other 8 rows are non-weapons (seven Chroma Fire pets and the `<3` pet). Weapon-only cash and daily-shadow coverage is measured against 214; the full 222-row snapshot must not be described as 222 weapons.

The optional trade evaluator still accepts the full 222-row catalogue. Its scope must be reconciled deliberately before it is unified with the weapon-only production scanner.

## Daily archive transport and completeness

- The daily archive uses the free, unauthenticated Jina Reader transport for the ROBASE homepage fee text and item daily-chart JSON endpoint; it does not depend on direct GitHub-runner access to ROBASE item pages.
- Requests are rate-limited to one every 3.2 seconds, with bounded retries and response-size limits. No paid API, token, or marketplace fallback is used.
- The worklist is built from a fresh, complete 222-row ROBASE catalogue and a fresh BloxSwaps catalogue. Both must be no older than 36 hours.
- Only the exact 214 weapon identities are fetched and archived. The live ROBASE API exposes only about 60 days of per-market Chroma observations even though its generic item envelope spans 365 days; the 365-day envelope must not be mistaken for 365 days of Chroma history. The initial CSV therefore contains 214 × 60 = **12,840 rows**, ending on the previous completed Algeria-local day. The persistent archive then grows by one verified day per successful daily run toward a 365-day history.
- A missing Chroma.gg series is accepted only for an item whose verified 7-day Chroma snapshot also has no sales and no price. Missing data for an item with verified 7-day Chroma sales fails closed.

## Screenshot verification

The BaT screenshot for 24 November 2026 is used as a fixed regression check for the Chroma.gg daily point: **9 sales at $2.67 after fee**. The daily-history workflow fails if that Chroma.gg point does not match.

## Legacy data

The historical all-marketplace archive is retained only as a legacy audit artifact. It is not used by production cash pricing or the active daily-chart shadow selector.

The daily series remains an isolated dry-run shadow input; it does not replace the production 7-day cash-price source or emit trade alerts.
