# MM2 Trade Scanner

Automated scanner for public **BloxSwaps MM2 P2P listings**, with concise Telegram alerts. GitHub Actions schedules a scan every 10 minutes; each scan polls the feed every 30 seconds for up to 540 seconds. The loop keeps an adaptive finish buffer (at least 60–90 seconds for long sessions, expanding after a slow cycle) so it can finish the current scan before shutdown. Typical recent runs polled for about 420 seconds; the adaptive policy increases that window when cycles remain fast. GitHub cron can be delayed, so this is a target cadence, not a real-time guarantee.

## Current production architecture (verified 2026-12-06)

The live GitHub Actions scanner runs with `CASH_FILTER=true`. USD cash profit is calculated only from fresh, verified Chroma.gg Price (7d) seller-proceeds data and the exact BloxSwaps item-identity catalogue. Separately, the offline RBLXValue snapshot supplies Supreme `value_source_b` for a same-offer non-loss eligibility gate (received value must be at least the given value) and RBLXValue Stability for the received-side quality floor; missing or unknown required Stability fails closed. Neither field is used as a USD price or to calculate cash profit. Production requires at least three completed Chroma 7d sales and at least **$2.00 conservative cash profit**, with no additional margin gate. Each qualified alert is sent individually, subject to Telegram pacing and duplicate-delivery safeguards. Chroma prices reflect marketplace fees; withdrawal costs and slippage are not included, and profit is not guaranteed.

### ROBASE price methodology

Production cash valuation reads only the **chromas.gg row → Price (7d)** and its matching **Sold (7d)** count. StarPets, bhopp.com, the combined All marketplaces figure, and every 30-day price are excluded from cash valuation and cannot be fallbacks. A price with fewer than three Chroma sales in the 7-day window is visible as low-sample metadata but is blocked from live cash-profit qualification; zero sales means no price is assigned. The selected Chroma 7d price is the source value used by the scanner, not a buyer checkout price or asking price.

The scanner refreshes/revalidates the 222-item ROBASE catalogue before scanning. Each item page must have a complete identity and a fresh verification timestamp. Individual items without a usable selected-market price or with fewer than three selected-market sales are excluded from cash-profit qualification, without forcing the entire catalogue offline. The separate Chroma.gg-only daily archive stores the previous completed day's after-fee history from the 60-day per-market window currently exposed by ROBASE. It grows by one verified day per successful daily run toward 365 days; because ROBASE exposes only about 60 completed days now, a full year will require 305 successful daily additions. It does not feed production cash alerts.

All profit and margin figures are gross estimates based on Chroma.gg Price (7d), which represents seller proceeds after marketplace fees; additional withdrawal costs and slippage are not included. For the latest verified run, outstanding issues, open pull requests, and a durable resume point for future sessions, see [MM2PROJECT_STATUS.md](MM2PROJECT_STATUS.md).

This architecture description is not legal clearance. ROBASE publicly describes its data methodology, but the project has not established a separate written redistribution or automation licence. BloxSwaps' published terms prohibit automated tools that disrupt its service; they do not expressly grant blanket permission for every automated use of its public pages or endpoints. Keep collection read-only, bounded, and respectful of service limits, and seek written permission from the relevant providers before expanding collection or republishing their data.

## Production mode and alert eligibility

The production scanner workflow currently runs with `CASH_FILTER: "true"`. The weekly health report intentionally omits the cash-price summary (`CASH_FILTER: "false"`); this does not change the scanner's production mode. Do not infer the live scanner mode from the weekly-report setting.

Production cash alerts require a complete, fresh ROBASE snapshot (222 catalogue entries) and verified item prices. The workflow refreshes the public ROBASE completed-sales catalogue before scanning, accepts only a still-fresh cached snapshot if refresh fails, and requires the snapshot and each item's last check to be no older than 20 minutes; `CASH_MAX_AGE_DAYS=1` is an additional upper bound, not a relaxation of that stricter gate. The preflight requires at least eight fresh Chroma 7d prices with at least three matching Sold (7d) sales each. A listing is eligible only when all items needed for the calculation can be priced safely, the conservative cash-profit threshold is met, and the BloxSwaps `posted_at`/last-refresh timestamp is present and no older than 60 minutes. Missing, stale, or materially future-dated listing timestamps fail closed. A later listing refresh changes the cash-mode watch fingerprint and triggers re-evaluation.
chromas.gg Price (7d) values with fewer than three completed sales in the 7-day window remain visible as low-sample metadata but are excluded from live cash-profit qualification; they cannot make an alert actionable.

Key production thresholds and defaults (full environment reference: [docs/CONFIGURATION.md](docs/CONFIGURATION.md)):
- `CASH_MAX_AGE_DAYS=1` (configured in `.github/workflows/scan.yml`)
- `CASH_MAX_LISTING_AGE_SECONDS=3600` (60-minute code default; may be overridden by the workflow environment)
- `CASH_MIN_VERIFIED_ROWS=8`
- `CASH_MIN_PROFIT_USD=2.00` (the small-offer threshold is also $2.00)
- `CASH_MIN_MARGIN_PERCENT=0`
- `MIN_PROFIT_PERCENT=5`

The scheduled scanner runs every 10 minutes as a GitHub Actions target cadence, not a real-time guarantee. Each scan polls for up to nine minutes; GitHub may delay scheduled workflows. Manual scheduler dispatch defaults to dry-run. The hot path polls the newest feed every 30 seconds. Old watch-window entries are rechecked through rotating direct listing-ID lookups (sharing a 50-item per-scan budget with pending rechecks), rather than crawling hundreds of historical cursor pages; cursor lookahead is capped at 25 pages and reserved for unresolved pending IDs.

The tracked `data/cash_prices.csv` and its verifier are legacy/manual-catalogue support. They are not the production ROBASE price snapshot source. The weekly report remains separately configured and does not enable cash pricing by changing scanner settings.

## Trade evaluation

From the scanner user's perspective:

- **BloxSwaps Propose** = items you receive.
- **BloxSwaps Recherche** = items you give.
- Any listing containing **Ajout / Ajouts** or a structured **Offre / Offres / Offer / Offers** requested wildcard is excluded before valuation. The filter reads the individual card and structured `requestedWildcards` metadata; it does not discard a concrete weapon merely because the free-text description contains the word “offers”.
- The ROBASE snapshot contains **222 catalogue entries**. The production identity crosswalk matches weapons against BloxSwaps item metadata only; non-weapons, non-tradable items, and missing or ambiguous identities are excluded.
- Cash USD pricing and profit use only Chroma.gg Price (7d). A separate offline RBLXValue snapshot is also required for two eligibility checks: the same-offer Supreme `value_source_b` non-loss gate and the received-side Stability floor. Missing/unknown required Stability fails closed; give-side Stability is not filtered. The Telegram `REFERENCE INFO ONLY` block is a display section, not a statement that these fields are irrelevant to qualification. Item identity, type, rarity, Chroma status, year hints, and tradability are checked against BloxSwaps metadata; uncertain identities remain excluded.
- The production cash path calculates USD profit only from fresh, verified Chroma.gg Price (7d) values. Same-offer Supreme `value_source_b` must be non-loss (received >= given); received-side RBLXValue Stability must meet the approved floor (Stable or better), and missing/unknown Stability fails closed. Stability is not a give-side filter. Demand is not used in production eligibility. `data/cash_prices.csv` remains a legacy/manual file and is not used by live cash evaluation.
- **Current production mode:** an item must be explicitly tradable in BloxSwaps and map unambiguously to a fresh, verified Chroma 7d price with at least three completed sales. The offer must pass the $2 conservative USD-profit gate, the same-offer Supreme non-loss condition, and the received-side Stability floor. The old Supreme-as-USD / standalone value-profit mode is not used for cash calculation.
- **Estimate-only dry run:** when `DRY_RUN=true`, the scanner may use unverified legacy references for exploratory calculations, applying a ±30% uncertainty band and the resale haircut. Every dry-run cash result is labelled as estimate-only and is hard-blocked from the live alert eligibility gate. This uncertainty band is an engineering assumption, not a statistically measured confidence interval or proof of current market prices. Normal production runs continue to reject unverified rows.
- The scanner never uses BloxSwaps' own Win/Loss label, never uses the visible listing price as an item value, and never invents a missing item value or quantity.
- Production eligibility separately validates BloxSwaps tradability and received-side Stability. Missing or unknown Stability is rejected; no give-side Stability requirement is applied. Tradability is never inferred from item value.

### Legacy manual CSV catalogue (not used by production)

The following rules apply only to the legacy `data/cash_prices.csv` and its offline verification tool. This CSV is not read by the production scanner, does not update ROBASE prices, and does not affect live alert eligibility. Production uses the complete, fresh ROBASE snapshot described above. Supreme numeric values remain separate from all cash prices.

To review the legacy CSV for an offline experiment:

1. Paste a marketplace list into a UTF-8 text file, one item per line.
2. Preview with `python tools/verify_cash_prices.py --input prices.txt --dry-run`, then run without `--dry-run` after reviewing skipped names. Large price changes are refused by default; use `--force` only after manual review.
3. Treat the result as a manual reference only; it does not change the production ROBASE snapshot.

The verifier matches exact normalized names first and only then tries removing a trailing `knife`, `gun`, or `sword`. Unknown and ambiguous names are skipped. It never creates or deletes catalogue entries, never divides a multi-quantity total into a guessed unit price, and writes atomically. The tracked CSV is visible to repository readers. The production workflows no longer consume a `CASH_PRICES_CSV` secret.

### Quantity handling

Every parsed item carries `quantity`, `quantity_source`, `quantity_min`, `quantity_max`, `listed_price`, and a raw text excerpt. Quantity provenance is one of:

- `structured`: quantity from BloxSwaps RSC/API data or a `data-*` quantity attribute.
- `explicit`: a readable quantity marker in the item's own HTML segment, image alt text, `aria-label`, or `title`.
- `implicit_single`: no quantity marker or malformed quantity hint exists in the isolated item segment, so the item is a single item.
- `uncertain`: quantity markers conflict, are malformed, or disagree with structured data.

The parser supports `x2`, `X2`, `×2`, `2x`, `2×`, split `x` + `2` nodes, Arabic-Indic digits, non-breaking spaces, nested badge elements, and supported `data-*` attributes. It isolates each item between adjacent weapon images and Propose/Recherche boundaries; it does not borrow badges from parent/sibling containers that include another weapon or the opposite side. A decimal listing price such as `750.0` is never interpreted as a quantity.

BloxSwaps' page includes Next.js RSC `initialPage.items` data. The scanner uses its per-item `quantity` and `tradeRole` as the primary source, then compares it with the visible HTML. A disagreement becomes `uncertain`, not a silent choice. The first live card used for regression testing is saved, with owner identifiers redacted, at `tests/fixtures/bloxswaps-live-sample.html`.

If a quantity is uncertain, the scanner computes a conservative best/worst profit interval:
- If the worst-case profit is still positive, it can send a normal trade alert.
- If only the best-case profit is positive, it is held for recheck/manual review and is not advertised as a WIN.
- If even the best-case profit is not positive, it does not send a trade alert.

In production, Telegram alerts show owner/listing links, every item, verified Chroma.gg Price (7d) USD values, and conservative cash profit. Routine scan-result summaries stay in GitHub Actions logs. The compact `REFERENCE INFO ONLY` section displays Supreme (`value_source_b`) and RBLXValue Stability with source attribution, but those fields remain non-USD reference values: Supreme enforces the same-offer non-loss gate and Stability enforces the received-side quality floor. Offers with uncertain quantities or identities are rejected; the conservative cash-profit gate remains at least $2.00. Parser diagnostics remain in GitHub Actions logs.

### Legacy manual cash-price catalogue

`data/cash_prices.csv` is retained for compatibility and offline/manual verification only. Editing it does not update the production ROBASE snapshot or change production alert eligibility. The live scanner refreshes `data/robase_prices.json` from ROBASE before scanning and uses only fresh, verified item prices. If you maintain the legacy CSV for a separate experiment, keep names canonical, mark unverified estimates as `unverified`, and never treat historical rows as current market facts.

`CASH_SELL_HAIRCUT_PCT` (15%) applies only to the legacy estimate-only path; production Chroma.gg cash valuation does not apply a resale haircut or buyer-price adjustment. Live minimum gross cash profit is $2.00 and minimum cash ROI is 0%.

### Item names and duplicate values

- Exact normalized Supreme names are preferred.
- `aliases.json` contains reviewed manual aliases (alias → canonical Supreme name).
- Exact normalized names and reviewed aliases are supported. Automatic singular/plural and fuzzy name matching are disabled; ambiguous identities are rejected rather than guessed.
- A new unmatched name is reported through a cooldown-controlled maintenance alert and is rechecked. `python tools/suggest_aliases.py` compares BloxSwaps catalogue names with Supreme names and produces review-only candidates; it never writes suggestions automatically. Apply only a manually reviewed JSON mapping with `--approve reviewed-aliases.json`.
- If several Supreme source rows normalize to the same name, all numeric variants are retained. The scanner uses the **higher** value when you give an item and the **lower** value when you receive it, avoiding optimistic duplicate-name valuation.

Production never treats a Supreme number as a USD price. Each item must map to one exact, unambiguous RBLXValue/Supreme identity, have a valid numeric `value_source_b` for the same-offer non-loss calculation, and have a fresh, verified Chroma.gg Price (7d) row with at least three completed sales for USD-profit calculation. Missing Supreme values, missing cash prices, stale prices, and ambiguous identities fail closed; none are treated as zero or guessed.

## Data sources and pagination

RBLXValue API v2 is the transport used to obtain the source-specific Supreme field `value_source_b`. Production uses that field only for the same-offer non-loss eligibility check; it is never a USD cash price or a fallback for Chroma.gg. The blended `value` and `value_source_a` (MM2Values) are not substituted. The received-side Stability floor is read exclusively from RBLXValue; Demand is not used in production eligibility. RBLXValue's `range` metadata is not used to widen or replace the Supreme scalar value. The optional source-separated value-profit analysis remains a read-only, dry-run shadow workflow: it sends no Telegram alerts and does not mutate production cash-scanner state. The scanner does not scrape Supreme Values' website; the active pipeline reads the Supreme field only through RBLXValue API v2. A written Supreme Values authorization dated 2026-11-26 is recorded with source attribution. Issue #330 records the owner's decision to use the numerical fields for this private/personal scanner and to accept public storage of the numerical snapshots and artifacts in this public repository. This is the owner's product decision, not a legal opinion or a blanket commercial/redistribution licence; do not broaden the use or repackage the dataset. The public site's [Terms of Service](https://supremevalues.com/tos) restrict collection and reuse without authorization; the unused direct-site collector prototype and its tests have been removed. The bot's Telegram messages and public dashboard display the required `Data from rblxvalue.com` attribution for free-plan API usage.

- The separate `RBLXValue Daily Weapon History` workflow runs twice daily at 12:15 and 00:15 UTC (13:15 and 01:15 Algeria in winter), after the provider's roughly 12-hour source refresh. It restores a persistent rolling 30-request routine budget, a 60-request hard ceiling with a protected 30-request reserve, and a credential circuit breaker. It uses conditional ETag revalidation, checks source-version consistency, and skips item pagination only when the live metadata timestamp and source item count both match the validated snapshot. The production Cash scanner makes zero live RBLXValue API requests and reads only the published offline snapshot for the non-loss/Stability gates and source-attributed display. Optional source-separated value-profit analysis remains dry-run-only and sends no Telegram alerts.
- The site item catalogue is loaded from `https://api.bloxswaps.com/items` and cached for **1 hour**.
- The first BloxSwaps page is read from its HTML/RSC payload, then every new RSC post is converted through the site's item catalogue—even if its HTML card could not be parsed. Parsed HTML is cross-checked for quantity and contributes visible-price/raw-text diagnostics. Further pages are fetched from `https://api.bloxswaps.com/trade-posts` with `cursor` and `pageSize=20`.
- The hot path scans new/refreshed posts until 25 consecutive seen posts establish the feed boundary; pinned posts do not advance that streak. Old pending/watch IDs cannot hold this boundary open. The hot feed is checked every cycle. The deeper backlog pass runs every fourth cycle (up to 50 due IDs); unresolved pending IDs have a 25-page cursor fallback (500 posts), while the overall cursor safety ceiling remains 1,000 pages. It runs earlier when ROBASE cash prices or a verified value snapshot genuinely change. It stops as soon as the selected pending/watch IDs are found; unresolved IDs remain queued when the accessible feed history is exhausted.
- RSC and HTML items are matched by catalogue ID or unique normalized name, never by list position. If identity cannot be established uniquely, quantity becomes `uncertain`. A newly observed `itemDetailsId` triggers one forced catalogue refresh, rate-limited to once per minute; unknown IDs are never assigned guessed names or values.
- Cloudflare/CAPTCHA challenge pages and HTTP 403 access denials are reported explicitly rather than treated as an empty feed.

## Operational guides

Detailed workflow procedures, GitHub Actions secrets, state persistence, retries, dashboard publication, Discord manual-import boundaries, reliability controls, metrics, and shadow-mode instructions are maintained in [docs/OPERATIONS.md](docs/OPERATIONS.md). Configuration variables and defaults are in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Item identity and cash-source safety

The following section documents the legacy value-mode implementation only; it is not used by the production cash scanner.

- BloxSwaps catalogue metadata (slug, rarity, weapon type, and chroma flag) is carried with each item ID. A missing catalogue ID is never rescued by a similarly named weapon.
- The source-separated shadow analysis retains exact item identity and the scalar Supreme price from `value_source_b`. Stability, Demand and Rarity are RBLXValue-only quality fields. Missing or ambiguous identities and missing required quality fields fail closed. The cache schema is versioned so an older snapshot without required metadata is refreshed before use. Same-display-name records are never merged into a synthetic high/low range.
- Resolution uses exact source slug, exact normalized name plus catalogue identity, or a unique base-name match constrained by rarity and type (for catalogue labels such as Latte). Reviewed aliases are allowed; automatic fuzzy and plural matching are disabled.
- If more than one Supreme identity remains possible, the item is rejected. A missing Supreme numeric value alone does not block cash evaluation when the identity is unique and a verified USD price exists.
- RBLXValue encodes some Common/Uncommon/Rare xN T1-item notation as a small integer. Values below 10 in those categories are treated as tier-item counts, not ordinary Supreme value units. Higher numeric exceptions remain eligible.
- Supreme price bounds use the scalar `value_source_b` identically on both sides. RBLXValue `range` metadata is not treated as a Supreme price range; another item with the same name is never used to construct bounds.

## Limitations and safety

- BloxSwaps' public RSC/API contract and HTML markup can change. The live fixture and regression tests protect known layouts, not every future layout.
- The scanner uses a maximum of 1,000 cursor pages per scan. If there are more than 1,000 new posts before a seen boundary, the maintenance warning indicates that the scan was capped.
- GitHub cron starts can be delayed. A 10-minute schedule can miss short-lived offers; it cannot guarantee detection before another trader accepts them.
- Supreme Values are estimates delivered by a third-party provider. A fresh RBLXValue response does not guarantee Supreme itself has just changed its upstream data.
- No Roblox password, browser cookie, or account session token is needed.

## Optional Market Intelligence extensions

See [MARKET_INTELLIGENCE.md](MARKET_INTELLIGENCE.md) for the standalone Discord/RSS import and advisory AI utilities. They are **not invoked by the scheduled production scanner** and do not supply prices or approve trades.

The one-time 2026-11-21 weapon identity review inputs are retained under [docs/archive/weapon-review-2026-11-21](docs/archive/weapon-review-2026-11-21/README.md). They are historical review artifacts, not live prices or production configuration.


## Historical engineering records

- [Archived engineering report](docs/archive/REPORT.md) — historical phase log and superseded implementation notes; use this README and [configuration guide](docs/CONFIGURATION.md) for current behavior.

- [Architecture and module boundaries](docs/ARCHITECTURE.md) — current extracted modules, compatibility rules and remaining refactor candidates.
