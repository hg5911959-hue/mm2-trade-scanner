# MM2 Market Sniper

A separate, read-only research workflow. It does not alter the production
BloxSwaps scanner, cash eligibility, Telegram delivery state, or API request ledger.

## Method

- Buy-side candidate: lowest current USD listing in the public BloxView API.
- Cash exit reference: only the verified ROBASE \`chromas.gg Price (7d)\` value.
- Require exact item name, weapon kind, Chroma status, a complete 222-row ROBASE
  snapshot, fresh source timestamps, and at least three completed Chroma.gg sales.
- A gross spread of at least $2 is labelled REVIEW; smaller positive spreads are
  WATCH. No candidate is called guaranteed or executable profit.
- Ambiguous item variants, stale/missing prices, unknown identities, and
  under-sampled sales fail closed.

BloxView permits free personal and commercial use with attribution, requires its
marketplace links to be retained as provided, prohibits republishing its data as
a competing price-comparison service, and prohibits fetching more often than
once every five minutes. See https://bloxview.net/api-terms. The scheduled
workflow runs every 15 minutes and includes the required “Prices by BloxView”
attribution in every report.

## Run locally

\`\`\`bash
python -m tools.market_sniper --fetch --snapshot data/robase_prices.json
\`\`\`

The command caches the API response locally and will not fetch again within five
minutes. GitHub Actions uploads a 14-day report artifact; it does not send alerts
or place trades.

## Important limits

BloxView prices are asking prices, not guaranteed checkout costs. ROBASE's
Chroma.gg Price (7d) is a completed-sales seller-proceeds reference, not a
guaranteed future sale. Gross spread excludes buyer-side checkout fees,
withdrawal fees, slippage, account restrictions, delivery failures, and taxes.
With $0 capital this scanner can identify leads but cannot execute a cash
arbitrage purchase; free inventory or external capital would be needed. Confirm
every listing and trade manually.
