# Chroma.gg daily pricing policy

The active cash-price source is **ROBASE's Chroma.gg marketplace data only**.

## Production and shadow paths

- Production cash evaluation uses the ROBASE Chroma.gg **7-day** price after the Chroma.gg fee.
- The isolated daily-chart shadow uses the previous completed Algeria-local calendar day's Chroma.gg price after the Chroma.gg fee.
- The daily selector never falls back to all-marketplace, Starpets, Bhopp, a rolling 7-day value, or an imputed price.
- If ROBASE omits the Chroma.gg series for a valid item page, the archive records zero sales and a blank price for each day; it never records a $0 price. Such days remain unavailable/ineligible.
- A daily observation with fewer than 3 Chroma.gg sales is low-sample and is not cash-alert eligible.
- Missing, malformed, stale, or incomplete daily history fails closed.

## Exact weapon universe

The current ROBASE snapshot contains 222 rows, but the exact BloxSwaps weapon identity map contains **214 weapons**. The other 8 rows are non-weapons (seven Chroma Fire pets and the `<3` pet). Weapon-only cash and daily-shadow coverage is measured against 214; the full 222-row snapshot must not be described as 222 weapons.

The optional trade evaluator still accepts the full 222-row catalogue. Its scope must be reconciled deliberately before it is unified with the weapon-only production scanner.

## Screenshot verification

The BaT screenshot for 24 November 2026 is used as a fixed regression check for the Chroma.gg daily point: **9 sales at $2.67 after fee**. The daily-history workflow fails if that Chroma.gg point does not match.

## Legacy data

The historical all-marketplace archive is retained only as a legacy audit artifact. It is not used by production cash pricing or the active daily-chart shadow selector.

The daily series remains an isolated dry-run shadow input; it does not replace the production 7-day cash-price source or emit trade alerts.
