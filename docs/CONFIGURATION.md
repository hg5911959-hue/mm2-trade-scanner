# Scanner configuration

This guide documents the environment-backed defaults parsed by `tools/scanner_config.py`.
The scanner loads them once at startup and exposes the established module-level constants
for compatibility. Invalid values fail startup with the name of the affected variable;
runtime-only switches are still read by the component that uses them.

## Parsing rules

- Boolean values: `true/false`, `1/0`, `yes/no`, or `on/off` (case-insensitive).
- Integer and decimal settings must be syntactically valid. Floating-point values must be finite.
- Safety bounds are preserved: values outside a documented minimum/maximum are clamped where noted.
- Credentials are read from environment variables and are never written into this document or source control.

## Environment variables

| Variable | Default | Behavior |
|---|---:|---|
| `BLOXSWAPS_URL` | `https://bloxswaps.com/trade-mm2?trade-type=P2P` | Feed page URL |
| `RBLXVALUE_API_KEY` | empty | API credential; keep in a GitHub Actions secret |
| `TELEGRAM_BOT_TOKEN` | empty | Telegram credential; keep in a GitHub Actions secret |
| `TELEGRAM_CHAT_ID` | empty | Telegram destination |
| `MIN_VALUE_DIFFERENCE` | `0` | Minimum value difference |
| `MIN_PROFIT_PERCENT` | `5` | Minimum value-mode profit percentage |
| `MIN_RECEIVE_DEMAND_SCORE` | `4.0` | Value-mode demand threshold |
| `MIN_RECEIVE_STABILITY_SCORE` | `3.0` | Legacy/value-mode numeric stability threshold; production Cash uses the explicit received-side RBLXValue label floor documented below |
| `FAILURE_ALERT_THRESHOLD` | `3` | Consecutive failures before alerting |
| `MAX_ALERTS_PER_RUN` | `0` | Zero means unlimited; negative values clamp to zero |
| `MAX_ALERTS_PER_SCAN` | `0` | Per-scan alert cap; zero means unlimited. Production workflow uses zero. |
| `MAX_ALERTS_PER_SESSION` | `MAX_ALERTS_PER_RUN` | Session alert cap; defaults to the per-run cap. |
| `MM2_SCAN_DURATION_SECONDS` | `0` | Positive values run repeated scan cycles for this many seconds; zero performs one scan. |
| `MM2_SCAN_INTERVAL_SECONDS` | `45` | Delay between repeated scan cycles; minimum 1 second. |
| `TELEGRAM_CHAT_TYPE` | empty | Use `private` for private-chat pacing |
| `ALERT_DELAY_SECONDS` | `3.2` | Requested delay; group pacing retains its 3.2-second floor |
| `MAX_PENDING_RECHECK_PER_SCAN` | `50` | Maximum combined direct lookups for pending and watched BloxSwaps offers per scan; pending items take priority and watch entries rotate oldest-first. |
| `MAX_BACKLOG_RECHECK_PAGES` | `25` | Cursor fallback limit for unresolved pending IDs after the fresh-feed boundary. Watched offers use rotating direct-ID lookups instead; 25 pages cap each pending fallback at 500 posts. |
| `BACKLOG_RECHECK_EVERY_CYCLES` | `4` | Minimum 1 |
| `MAX_FEED_PAGES` | `1000` | Clamped to 1–1000 |
| `CASH_FILTER` | `false` | Enables the cash-only qualification path |
| `RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY` | `6` | Minimum 0 |
| `RBLXVALUE_DAILY_REQUEST_LIMIT` | `30` | Normal rolling 24-hour request budget. The hard ceiling is 60, with 30 requests reserved and unavailable to routine collection. Clamped to 1–30. |
| `RBLXVALUE_META_POLL_ENABLED` | `false` | Enables optional metadata polling |
| `VALUES_TTL_SECONDS` | 12h in value mode; 24h in cash mode | Clamped to 60 seconds–24 hours |
| `BLOXSWAPS_ITEMS_TTL_SECONDS` | `3600` | Minimum 300 seconds |
| `PENDING_TTL_SECONDS` | `604800` (7 days) | Minimum 86400 seconds |
| `MAX_SUCCESS_GAP_SECONDS` | `86400` (24 hours) | Minimum 3600 seconds |
| `SUSPICIOUS_PROFIT_PERCENT` | `100` | Suspicious-profit guard |
| `CASH_MIN_PROFIT_USD` | `2.00` | Minimum estimated cash spread using seller proceeds after marketplace fees; excludes additional costs/slippage; minimum 1.00 |
| `CASH_MIN_PROFIT_USD_SMALL` | `2.00` | Small-offer threshold; minimum 1.00 |
| `CASH_MIN_VERIFIED_ROWS` | `8` | Preflight minimum; minimum 0 |
| `CASH_MIN_MARGIN_PERCENT` | `5.0` | Default margin threshold for runs without an override. The production scan workflow explicitly sets `0.0`, disabling this additional margin gate |
| `CASH_MAX_AGE_DAYS` | `1` | Minimum 1 day; production also enforces the stricter freshness gates |
| `CASH_MAX_LISTING_AGE_SECONDS` | `3600` | Minimum 60 seconds |

## Cash pricing invariant

The configuration layer does not select or transform market prices. Production cash valuation
continues to use only **chromas.gg → Price (7d)** and the matching **Sold (7d)** count from
ROBASE. No 30-day price, StarPets price, or All marketplaces figure is a fallback. The
existing minimum of three completed Chroma sales in the 7-day window remains a separate
cash-eligibility requirement.

ROBASE's Chroma.gg Price (7d) is the seller-proceeds figure after marketplace fees. The scanner applies no additional marketplace-fee haircut. The 5.0% margin value is only the configuration default when no override is supplied; `.github/workflows/scan.yml` explicitly sets `CASH_MIN_MARGIN_PERCENT: "0.0"` in production, so production Cash qualification has no additional margin gate. Its operative minimums are the $2 conservative cash-profit threshold and at least three completed Chroma.gg 7D sales. Displayed cash profit excludes other external costs or slippage.

Production Cash also applies two separate reference-value eligibility gates from the offline RBLXValue snapshot:
- Same-offer Supreme `value_source_b` must be non-loss: total received Supreme value must be greater than or equal to total given Supreme value. No blended/MM2Values fallback is used, and no Supreme number is treated as USD.
- Every received item must have an approved RBLXValue Stability label of `Rising`, `Overpaid for`, `Doing well`, `Improving`, or `Stable`. Missing, unknown, or weaker received-side Stability fails closed; there is no give-side Stability filter. This production label gate is separate from the legacy numeric `MIN_RECEIVE_STABILITY_SCORE` value-mode setting above.

Cash scans never make live RBLXValue API requests; they read the validated offline snapshot, which has a 36-hour maximum-age gate.

## Runtime-only switches

Only operational switches that are intentionally evaluated at the point of use remain outside `ScannerConfig`,
including `DRY_RUN`, `BLOXSWAPS_API_ONLY`, `RBLXVALUE_FORCE_KEY_CHECK`, and
`MM2_TELEGRAM_SCAN_SUMMARY`. Alert limits, scan duration/interval, and the RBLXValue request ceiling
are parsed centrally at startup.
