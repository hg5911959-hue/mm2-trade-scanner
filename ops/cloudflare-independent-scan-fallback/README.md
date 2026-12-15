# Independent MM2 scan fallback (Cloudflare Worker)

This optional Worker is an independent trigger, not a replacement for the
GitHub Actions ten-minute schedule or its in-repository watchdog. It runs every
five minutes and dispatches the existing live scanner workflow only when all
checks pass:

1. `.github/workflows/scan-scheduler.yml` exists and is `active`; manual
   disable is respected.
2. No main-branch scanner run is queued or in progress.
3. No main-branch manual dispatch occurred within the last 20 minutes.
4. The latest successful main-branch scan is at least 25 minutes old and has
   a valid completion timestamp.

It dispatches the existing main-branch workflow with `dry_run=false` and
`auto_chain=true`. GitHub scanner concurrency and durable state remain the
final serialization/idempotency layer.

## Security boundary

The Worker does not read scanner state, listings, market prices, RBLXValue,
Chroma, or Telegram. Its only credential is a GitHub fine-grained token stored
as a Cloudflare Worker secret. Grant access only to this repository with
**Actions: Read and write**. Do not put the token in source control,
`wrangler.toml`, issues, or logs.

The Worker fails closed on unavailable/disabled workflows, invalid API
payloads, missing successful scans, future-dated timestamps, GitHub API errors,
or missing configuration. It never clears a breaker, resets the RBLXValue
budget, or makes provider API requests.

## Deployment (owner account setup required)

The source and tests are prepared, but the Worker is **not active** until the
repository owner deploys it into their own Cloudflare account.

1. Sign in to a Cloudflare account on the Free plan and install Node.js plus
   Wrangler 4 locally.
2. From this directory run `npx wrangler@4 login`.
3. Create a GitHub fine-grained token restricted to
   `hg5911959-hue/mm2-trade-scanner`, with Repository permission
   **Actions: Read and write**.
4. Store it only in Cloudflare's encrypted Worker secret store:
   `npx wrangler@4 secret put GITHUB_TOKEN`.
5. Deploy with `npx wrangler@4 deploy`.
6. Verify Cloudflare registered the `*/5 * * * *` Cron Trigger.
7. Confirm the first invocation logs a safe decision such as
   `latest_success_is_fresh`, `scan_already_active`,
   `dispatch_cooldown`, or `dispatched`, then verify a truly stale scan
   recovers in GitHub Actions.

This Worker has not been deployed or activated; do not count the independent
scheduler acceptance gate as complete until the real deployment and at least
one scheduled invocation are verified.

## Local tests

Requires Node.js 20 or later:

```bash
node --test test/*.test.mjs
```

Tests mock GitHub's REST API and perform no network calls.
