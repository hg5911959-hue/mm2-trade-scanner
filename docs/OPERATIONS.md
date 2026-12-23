# Production operations and workflow guide

This document contains the operational procedures moved from the root README to keep the project entry point concise. It supplements [the README](../README.md) and [configuration reference](CONFIGURATION.md); it does not override production safety rules.

## Required GitHub Actions secrets

Open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `TELEGRAM_BOT_TOKEN`: Telegram bot token.
- `TELEGRAM_CHAT_ID`: your Telegram numeric chat ID.
- `RBLXVALUE_API_KEY`: active API key from the RBLXValue developer dashboard (raw key only, no quotes).

Never commit or share these secrets. The scanner does not print API keys or Telegram bot tokens in logs.

### RBLXValue free-plan compliance and key safety

- RBLXValue daily research snapshots feed the source-separated value-profit shadow analysis only. The shadow workflow is forced to dry-run, has no Telegram credentials, makes no additional API requests, and does not alter production cash alerts. The production cash scanner continues to use ROBASE USD prices only. Include the exact `Data from rblxvalue.com` attribution wherever RBLXValue data is displayed.
- RBLXValue documents one free API key per account. Do not create alternate accounts or spread requests across keys to bypass limits. If a key is compromised or needs replacement, rotate the existing key through the official developer dashboard and update the `RBLXVALUE_API_KEY` repository secret.
- HTTP 429 is a rate-limit response, not a key suspension; the scanner respects retry guidance and its own persistent rolling request budget. HTTP 401 indicates a missing/wrong/rotated key; HTTP 403 may indicate a key that is not activated, expired, or suspended.
- The scanner never stores the API key itself in repository state. The durable `state` branch belongs to this public repository; it is not private storage. Assume every file committed to that branch is publicly readable, and never use it for secrets or private messages.

- `data/supreme_values_audit.json` records the internal RBLXValue API snapshot's completeness counts, missing metadata and same-name identity collisions. Supreme prices are sourced only from `value_source_b`; Stability, Demand and Rarity are sourced only from RBLXValue. Missing or unrecognized received-side Stability blocks the shadow value-profit analysis. The live cash-first scanner does not use these fields; explicit `Untradeable` identity metadata remains blocked.
- The RBLXValue API identifies `value_source_b` as the Supreme Values numeric value. Stability, Demand and Rarity remain RBLXValue fields and are labelled `Stability (RBLXValue)`, `Demand (RBLXValue)`, and `Rarity (RBLXValue)` in internal records. This does not claim direct Supreme website verification. The `/v2/history/{slug}?source=supremevalues` endpoint can be used for source-specific historical value movement where API budget permits.
- Up to six records with missing type, or numeric-valued weapons missing Stability/Demand/Rarity, are checked per UTC day through the documented `GET /v2/items/{slug}` endpoint. The response is accepted only when ID/slug match the catalogue record; successful details fill missing metadata without overwriting known values. Attempts are persisted and unchanged records are not queried repeatedly. This keeps enrichment within the 60-request/day safety budget.
- **Manual Supreme-data editing is intentionally not enabled.** Supreme Values' Terms of Service explicitly prohibit scraping, manually inputting, or copying its value-list data into apps, websites and bots without authorization. We can build an editor for independently sourced, user-owned valuations or corrections, but not a tool for manually copying Supreme's published values unless written permission is obtained.

## Runtime, deduplication, and persistence

- **Trigger cadence:** `.github/workflows/scan-scheduler.yml` starts the scanner from GitHub cron every 10 minutes. It also supports `workflow_dispatch`; `scan.yml` is reusable through `workflow_call` and can be manually dispatched for an intentional run. GitHub may delay scheduled events, so the optional external fallback below can provide an independent trigger.
- **Polling inside each job:** one process runs `scan_once()` every 30 seconds (configurable within 30–60 seconds) for up to 540 seconds. The finish buffer adapts to the slowest completed cycle (at least 60–90 seconds in long sessions, or twice the slowest cycle plus 10 seconds). This keeps more polling time available during fast cycles while avoiding a new cycle too close to shutdown; GitHub may still delay scheduled runs. It handles SIGTERM/SIGINT by completing the current scan cycle before exiting.
- **Concurrency:** `cancel-in-progress: false`; a running scan is not cancelled while it is sending Telegram messages or writing state. GitHub keeps at most one pending run for the concurrency group.
- **Alert budget:** `MAX_ALERTS_PER_SCAN=0` means no scanner-side per-scan count cap; the production workflow uses zero and sends each qualifying offer individually in descending conservative-profit order. Telegram pacing and provider rate limits still apply.
- **Detection timing:** the scanner logs first-observed-to-alert latency for every sent trade. The 30-second poll interval is designed to keep detection near 30 seconds when a post appears between cycles; GitHub scheduling and remote API delays are outside that guarantee.
- **Cold start:** if durable seen state is missing, the scanner paginates the feed rather than baselining only the first page. It evaluates posts verifiably refreshed within the last 60 minutes and seeds older or undated posts as historical baseline. It stops after 25 consecutive timestamped posts older than the cutoff; pinned and undated posts do not advance that boundary. Reaching the 1,000-page cap leaves pagination incomplete and triggers maintenance.
- **Watch window:** the latest 6 hours or 300 watched posts (whichever is smaller) are retained. Non-profitable posts remain eligible for re-evaluation, and pagination searches for watched IDs before stopping at the seen boundary. A changed item/quantity, Stability, or verified cash-price fingerprint causes the same ad to be evaluated again; a newly profitable version can alert again without replaying an unchanged alert. Supreme numeric value changes alone do not change the cash ranking.
- **State compatibility:** existing `alerted.json`, seen-ad, pending-recheck, and uncertain-Telegram state formats are retained and migrated in place. Confirmed alert IDs and seen-ad IDs share a 50,000-entry retention window so dedupe history is not evicted earlier than feed-seen history. New watch-window and last-success checkpoints are additive. A corrupt or unreadable state file fails closed instead of silently resetting deduplication.
- **Durable state source:** the `state` branch is the sole durable source. The scan job has `contents: read`; it restores the branch and uploads a state artifact. A separate `persist-state` job has `contents: write` and updates only the state branch. The legacy Actions Cache restore path has been removed.
- **State checkpoints:** state files are written atomically after each scan cycle; the final state artifact is committed after the polling job. The 2.5-minute timeout margin allows artifact upload to finish.
- **Telegram delivery:** a definite Telegram API rejection clears its pre-send guard so the offer can be retried. A timeout, connection failure, invalid response, or HTTP 5xx is treated as **uncertain delivery**: the listing remains quarantined indefinitely until manually reconciled; it is never automatically resent merely because time passed. Quarantines older than 24 hours trigger a daily review reminder. Messages to the same chat are spaced by 1.1 seconds to respect Telegram's per-chat rate limit. An explicit 429 is retried once after `retry_after`; if it is still rejected, the listing is queued for a later scan instead of blocking the polling session with repeated long waits. Check Telegram before manually clearing its entry in the uncertain state file.
- **Maintenance alerts:** malformed/unreadable cards, missing RSC data, incomplete pagination, unmatched item names, unresolved pending ads after a complete pagination pass, and long-standing Telegram quarantines use persistent cooldowns. They are not gated by a loop-mode environment flag. Missing RSC data is a scan error; HTML-only partial data is never trusted.
- **Watchdog:** the standalone watchdog cron runs every 5 minutes, and the live scheduler also invokes the reusable watchdog after every scan attempt (including skipped/failed attempts). The stale-success threshold remains 20 minutes; active scanner workflows are rechecked immediately before alert delivery and suppress the alert for up to 45 minutes to cover the maximum price-preflight, scan, and persistence window. The repository name is read from `GITHUB_REPOSITORY`.
- **Action security:** GitHub Actions dependencies are pinned to verified immutable commit SHAs with release comments. Dependabot checks GitHub Actions weekly. The scanner job does not have repository-content write permission; only the state-persistence job can write contents.
- **External monitoring:** optionally configure Healthchecks.io and store its ping URL as `HEALTHCHECKS_PING_URL`. The workflow pings on completion and reports failed runs.

## Workflow hardening and external scheduling

- **Action integrity:** every third-party GitHub Action is pinned to a verified full commit SHA with a trailing release-version comment. Dependabot checks `github-actions` weekly.
- **Test isolation:** `tests.yml` runs `python -m unittest discover -s tests` on pushes to `main` and on pull requests. The production scan job no longer runs tests, so a test failure cannot prevent a scheduled scan. The old `source-diagnostics.yml` workflow has been removed.
- **Global log redaction:** `scanner.py` redacts the exact configured Telegram bot token, Telegram chat ID, and RBLXValue API key (only when at least six characters), plus Telegram bot URLs, `rbx_` keys, and Bearer credentials. Both stdout and stderr are filtered before output reaches `scanner.log` or the public Actions artifact.
- **Durable state replacement:** when scanner data changes, `persist-state` compares staged `data/` with `origin/state` and skips an unchanged tree. Otherwise it creates `state-new` as an orphan branch and force-pushes it to `state`, leaving a single-commit state history. Empty or missing state artifacts are ignored so they cannot erase durable data. The workflow-level concurrency group covers both scan and persistence jobs, preventing overlapping state writes.
- **Faster coverage:** the scanner cron runs every 10 minutes; each job has a 540-second polling deadline, 30-second intervals, and a 15-minute timeout; the adaptive finish buffer determines when the final cycle may start. Every scan cycle checks the hot feed; the deep backlog pass runs every fourth cycle or immediately after a genuine price/snapshot change (up to 50 due IDs, with a 25-page pending cursor fallback and a 1,000-page overall safety ceiling). The watchdog default stale threshold is 20 minutes.
- **Optional external scheduler fallback:** the GitHub-side request is an HTTP `POST` to `https://api.github.com/repos/hg5911959-hue/mm2-trade-scanner/actions/workflows/scan-scheduler.yml/dispatches` with `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, and JSON body `{"ref":"main","inputs":{"dry_run":"false"}}`. A compatible scheduler must use a fine-grained personal access token restricted to this repository with **Actions: Read and write only**; do not grant Contents or other permissions. Store the token only in a verified encrypted secret facility and never expose it in a URL, workflow YAML, execution log, or chat. Schedule the POST every 10 minutes at a five-minute offset from GitHub's `:03, :13, :23, :33, :43, :53` cron slots (for example, `:08, :18, :28, :38, :48, :58`). GitHub cron remains the primary trigger. The reusable `scan.yml` workflow uses concurrency group `mm2-trade-scanner-v2` with `cancel-in-progress: false`, so overlapping dispatches are serialized rather than cancelling an active scan.

  **cron-job.org security caveat:** cron-job.org's [FAQ](https://cron-job.org/en/faq/) confirms free minute-level scheduling and custom HTTP headers/bodies, but its [Terms of Service](https://cron-job.org/en/tos/) say the service is not intended for confidential data and warn users not to transmit security-critical secrets in headers or payloads. Its public documentation does not establish a dedicated encrypted secret vault. Therefore, do not enter a GitHub PAT into cron-job.org unless its secret-storage and request-log handling are independently confirmed. The endpoint and schedule above describe the GitHub integration contract; no external scheduler has been configured.

## Logs and manual operations

- Manual run: **Actions → MM2 Trade Scanner → Run workflow**.
- Telegram connection test: **Actions → Telegram Connection Test → Run workflow**. This sends one explicit test message without changing scanner state or triggering a trade scan.
- Logs: open the workflow run and download the `mm2-scanner-diagnostics` artifact.
- External scheduler fallback: use the workflow-dispatch endpoint and payload documented above. Do not use repository-dispatch for this repository; no workflow currently subscribes to that event. Do not enter a GitHub PAT into cron-job.org unless its secret-storage and request-log handling have been independently verified; the provider's published terms currently warn against transmitting security-critical secrets in headers or payloads. Never put the PAT in the repository, workflow YAML, request URL, logs, or chat.
- `history.csv` records detected opportunities and calculated values; it cannot confirm that a Roblox trade was accepted or completed.

## SQLite market history and public dashboard

The production cash scanner maintains a separate `data/public_dashboard_history.sqlite3` store for the dashboard. It contains only sanitized public BloxSwaps listings and cash-qualified opportunities; it has no Supreme/RBLXValue value tables and rejects Discord or other non-BloxSwaps sources. State validation enforces the exact two-table schema, trusted BloxSwaps links, cash-only opportunity records, bounded row counts and SQLite integrity before the public state branch is updated. Listings are retained for 90 days and opportunities for 180 days.

The legacy `data/market_history.sqlite3` remains ephemeral and is removed before public-state persistence because it can contain third-party value history. The dashboard reads only `public_dashboard_history.sqlite3`; if that file is missing or invalid, it reports history as unavailable while the independent ROBASE catalogue can still load.

**Privacy:** private Discord messages, listings, and opportunities are excluded from the public store and dashboard. The state branch belongs to the public repository, so private-server content and Supreme/RBLXValue-derived values must never be written there.

### GitHub Pages dashboard

The static dashboard is in `docs/index.html`. `.github/workflows/dashboard-pages.yml` retains its successful-workflow trigger and manual dispatch; the live scheduler additionally dispatches it directly after a successful scan and durable-state persistence. The workflow restores the SQLite database from `state`, exports a public-safe `dashboard-data.json`, and deploys it with GitHub Pages. It shows a searchable ROBASE catalogue with the verified chromas.gg 7-day USD price, 7-day sales and non-pricing 30-day sales metadata, BloxSwaps copies/holders where published, recent public listings, and cash-mode USD opportunities only. Supreme-derived value lists and histories are not included in the public export unless redistribution permission is explicitly obtained. If GitHub Pages is disabled and the workflow token receives HTTP 403, a repository administrator must enable it once at **Settings → Pages → Build and deployment → Source: GitHub Actions**; until then, the workflow still builds and uploads the dashboard artifact.

One-time repository setting required:
1. Open **Settings → Pages**.
2. Under **Build and deployment → Source**, choose **GitHub Actions**.
3. Save. The next successful scanner run will publish the dashboard. You can also run **Actions → Publish MM2 Market Dashboard → Run workflow** manually.

The dashboard is static and uses no paid API, external analytics, or third-party JavaScript. It never includes API keys, Telegram credentials, or private Discord records.

## Optional legacy Discord message import (not used by production)

A conservative parser remains for manually supplied Discord exports, but the production scanner does not connect to Discord and does not require a Discord bot. BloxSwaps is the only live listing feed. The optional parser accepts only explicit two-sided trade statements, normalizes offered/requested items into the scanner schema, aggregates repeated item quantities, and rejects ambiguous or malformed messages. Discord message IDs are namespaced so they cannot collide with BloxSwaps IDs or be sent into BloxSwaps cursor/pending queries.

Discord integration requires an official bot that is a member of the source server with read-only channel/history permissions and Message Content Intent. If the bot cannot be added, direct collection remains inactive. A private/manual import is supported through the GitHub Actions secrets `DISCORD_MANUAL_MESSAGES_JSON` and `DISCORD_MANUAL_MESSAGES_JSON_2`: add it under **Settings → Secrets and variables → Actions** as a JSON object containing a `messages` array (up to 2,000 rows). Example shape:

```json
{
  "messages": [
    {
      "message_id": "123456789012345",
      "guild_id": "1125462206151143464",
      "channel_id": "123456789012345",
      "author": "Trader",
      "content": "Trading: 2x Icebreaker | Looking for: Candy",
      "url": "https://discord.com/channels/1125462206151143464/123456789012345/123456789012345",
      "created_at_utc": "2026-11-13T12:00:00+00:00"
    }
  ]
}
```

The secret is merged into the temporary collector file for that run; its contents are not printed or written to the public state branch. The parser then validates each message and rejects ambiguous trades.

**Private-data boundary:** raw Discord message JSON is processed only inside the scan job and is removed from the state artifact before persistence. Discord offers and opportunities are also excluded from the public SQLite history, public CSV history, and GitHub Pages dashboard. The bot does not send messages, moderate, or use a user token/self-bot.

## Reliability controls: breaker, alert cap and dry-run

- RBLXValue credential rejections are tracked by the SHA-256 key fingerprint only. Consecutive 401/credential-specific 403 responses escalate the lockout (6h, 12h, 24h, 48h, then permanent after the fifth rejection); a successful API response or key rotation resets the counter. Cloudflare/CAPTCHA challenge 403 responses are not classified as invalid credentials. After a permanent block, no more requests are made with that fingerprint; rotate the existing key through the official dashboard if it was genuinely rejected.
- Production sets `MAX_ALERTS_PER_SCAN=0`, which means every qualified offer is sent as its own Telegram alert in descending conservative-profit order; the digest path is not used. `ALERT_DELAY_SECONDS=3.2` spaces messages to reduce Telegram flood risk. The zero cap removes scanner-side truncation, but it cannot guarantee that the upstream feed exposes every listing or that external services never rate-limit or fail.
- Use **Actions → MM2 Trade Scanner → Run workflow → dry_run=true** to evaluate offers without sending Telegram messages or writing alerted/delivery state. The log prints only listing IDs and the profit for the active mode (game value or cash USD). The default is false. Dry-run suppresses maintenance and failure notifications too.
- Global log redaction includes Discord bot credentials and both manual-import secrets. Never paste a Discord bot token or raw message JSON into an issue, commit, or log.

## Manual Discord import: two-secret workflow

You can combine two JSON imports without a bot. Create or update repository secrets named `DISCORD_MANUAL_MESSAGES_JSON` and `DISCORD_MANUAL_MESSAGES_JSON_2`. Each secret must be a JSON object with a `messages` array; use the row schema shown above. The workflow independently validates both secrets, so one malformed secret does not discard the other. Rows older than seven days are ignored, IDs are deduplicated, and the merged import is capped at 2,000 rows. Only counts and freshness metadata are logged; raw message bodies are removed before the state artifact is uploaded and never enter the public state branch.

Before updating a secret, validate the local JSON file:

```bash
python tools/check_discord_import.py discord-messages.json
```

The checker validates the schema and row cap and reports the file size. It warns above 45 KB to leave headroom below GitHub's 48 KB secret limit. Paste the JSON file contents into either secret in **Settings → Secrets and variables → Actions**, save, and run the scanner. Keep each secret below the size limit. The workflow records only the newest-message timestamp and a stale flag; if the newest imported message is older than 48 hours, it logs `[discord-manual] import is stale` and includes that status in the weekly report without sending a per-scan alert.

## Uncertain Telegram deliveries — manual review only

The files `data/telegram_uncertain.json` and `data/telegram_uncertain_context.json` are safety state, not a retry queue. A read-only review design and operator procedure are documented in [docs/telegram-quarantine-review.md](telegram-quarantine-review.md).

- Never delete, edit, reset, or bulk-reconcile an unresolved ID.
- Never automatically resend an uncertain message. A timeout or lost response does not prove Telegram rejected the send.
- A report must read the state files only and write its output somewhere outside durable scanner state.
- If evidence is incomplete or the Telegram result is ambiguous, leave the ID and its context quarantined.
- The existing maintenance-alert cooldown and confirmed-delivery reconciliation behavior must remain unchanged.

## Daily metrics and weekly health report

- `data/metrics.json` stores UTC daily counters: scans, scan failures, sent/deferred alerts, RBLXValue requests, breaker duration and empty parses. It is written atomically and retains the latest 14 days. It is optional during state validation for compatibility with existing state branches.
- **MM2 Weekly Health Report is currently disabled** (`if: false` in its workflow). Do not expect a Sunday Telegram report until its separate workflow is reviewed and safely re-enabled. This does not affect the production cash scanner or the isolated RBLXValue Supreme value-profit shadow.

## Scheduled scanning and pending rechecks

- `.github/workflows/scan-scheduler.yml` owns the 10-minute cron and calls the reusable `scan.yml` workflow. `scan.yml` remains available for manual `workflow_dispatch` runs and reusable `workflow_call` execution. The shared concurrency group prevents overlapping scanner sessions.
- Unresolved BloxSwaps listing IDs remain in `data/pending_recheck.json` with their original first-seen/expiry timestamps. A separate `data/pending_recheck_schedule.json` controls when they are rechecked: 5 minutes, 15 minutes, 30 minutes, 1 hour, then 6 hours. New listings continue through the normal recent-feed cursor on every scan; only old unresolved IDs are backoff-limited.
- Legacy pending state without a schedule is immediately eligible for one migration recheck. The schedule file is optional for older state branches and is validated before persistence.

- `.github/workflows/watchdog-scheduler.yml` owns the five-minute watchdog cron and invokes the reusable `watchdog.yml` workflow. The watchdog checks both queued and running scans and reports stale successful-scan timestamps; its alert reminder window is 30 minutes.

## Dashboard publication

The dashboard workflow checks GitHub Pages before deployment. If the Pages site does not exist, it attempts to initialize a workflow-based Pages site using the job-scoped `pages: write` token permission. If GitHub rejects site initialization because repository-administrator access is required, the build artifact is still retained and deployment is safely skipped with a warning.

- The scanner scheduler also starts a scan after a successful `MM2 Scanner Tests` run on `main`. Failed test runs are ignored. This provides a post-deployment verification scan in addition to the 10-minute cron and manual dispatch.

- The scheduler's `Check scanner health after every scan attempt` job invokes `watchdog.yml` with `if: always()` after scan/preflight, so the check runs even when a scan is skipped or fails. The independent five-minute watchdog cron remains as a backup. The watchdog performs a final active-run recheck before any stale alert and uses the 45-minute active-run grace.

- The scanner scheduler checks whether its own cron workflow or the watchdog cron workflow was disabled by GitHub. With the narrowly scoped `actions: write` token, it attempts to re-enable only those two known workflows; failure is non-fatal to the scan and is logged as a warning.

- Pending rechecks run every fourth scan cycle by default (`BACKLOG_RECHECK_EVERY_CYCLES=4`), with at most 50 IDs per backlog pass (`MAX_PENDING_RECHECK_PER_SCAN`) and a 25-page cursor fallback (`MAX_BACKLOG_RECHECK_PAGES`) for unresolved pending IDs; the overall cursor safety ceiling is 1,000 pages. Both stop early when target IDs are found. A genuine Robase cash-price change or verified value-snapshot change triggers an immediate deep recheck. Fast cycles skip historical backlog work while continuing to scan the hot feed, so old unresolved listings do not delay new offers. The newest due IDs are prioritized because they are closest to the feed head. Low-priority missing-value/stability IDs are seeded into the seen set while remaining in the recheck queue, preventing repeated hot-loop parsing. Deferred offers, definite Telegram send failures, uncertain quantities, and unparsed feed cards retain priority retry reasons and remain visible to the hot path. IDs absent from the accessible public feed history remain queued for later attempts rather than being silently discarded.

## Cash blocker intelligence

The scanner records each listing held for a missing, unverified, or expired cash price in the UTC day's `cash_blockers` map in `data/metrics.json`. Each normalized item is counted once per listing per scan. Co-occurrence groups are retained alongside item totals so the estimated unlock percentage is calculated from actual blocked-listing combinations rather than double-counting listings. Metrics retain the latest 14 UTC days and are written atomically; state validation rejects malformed blocker data.

Run `python tools/next_to_verify.py` to see the 15 most frequent blockers, their current catalogue price and verification age, and the cumulative share of blocked listings that would become evaluable if the top N items were verified. The weekly Telegram report includes the top 10. It prints only the ranked subset, never the full catalogue.

Production cash-price routine:
1. The scheduled workflow refreshes the ROBASE completed-sales snapshot automatically before scanning.
2. Confirm the preflight passes and the snapshot is complete and no older than one day.
3. Run `python tools/next_to_verify.py` while the ROBASE snapshot is fresh to rank current cash-price blockers using the same catalogue as the scanner; duplicate item names are shown as ambiguous rather than assigned a potentially wrong price.

Supreme numeric values are never converted into cash prices; the USD catalogue remains a separate, manually verified source.


### Test isolation and workflow permissions

Every unittest case uses its own temporary working directory. Tests that need catalogue data use synthetic fixtures under `tests/fixtures`; no test reads or writes the repository's real `data/` directory. CI runs `python -m unittest discover -s tests` twice and checks `git status --porcelain data` after each pass. `tests/test_no_data_pollution.py` hashes every file in the real data directory before and after a mocked scan.

Scanner and tool path defaults are module constants or explicit function arguments so tests can patch them. Workflow permissions default to read-only; write access is scoped to state persistence, schedule enablement, repository keepalive, or Pages deployment. Third-party Actions are pinned to full 40-character commit SHAs, and workflow steps must never echo secrets.

## ROBASE daily-chart shadow valuation

The Chroma.gg daily archive is kept separate from the production rolling 7-day cash-price catalogue. The optional shadow mode reads yesterday's **ROBASE Chroma.gg daily after-fee price** only; it does not compare marketplaces, change production valuation, or send Telegram messages. ROBASE currently exposes about 60 days of Chroma daily points, so the persistent archive grows toward 365 days as new completed days are appended.

To run it manually:
1. Open **Actions → ROBASE Daily Chart Shadow Validation → Run workflow**.
2. Start the workflow; it always invokes the scanner with `dry_run=true` and `robase_daily_chart_shadow=true`.
3. Inspect the `[daily-shadow]` lines in the reusable scanner job log.

The general **MM2 Trade Scanner** workflow also exposes the shadow input, but the dedicated workflow is safer because it has no live-mode option.

Safety rules:
- The shadow flag defaults to false; scheduled production scans continue using the existing live catalogue.
- Enabling shadow mode forces `DRY_RUN=true`, even if the caller supplies a conflicting value.
- It loads only the previous completed Algeria calendar day from the separate `robase-daily-history` branch.
- The shadow catalogue is an in-memory deep copy. All prices are disabled first; only exact weapon slugs with at least 3 sales on that day become eligible.
- Missing or low-sample observations never fall back to the current rolling price. Non-daily catalogue entries are disabled in the shadow copy.
- It reuses the existing BloxSwaps identity checks and cash-profit calculation, then exits before offer-state processing or Telegram delivery.
- An incomplete archive, identity map, or catalogue causes a fail-closed shadow result.

This is a diagnostic mode, not a production price switch. Production valuation remains unchanged until shadow results are reviewed and separately approved.

