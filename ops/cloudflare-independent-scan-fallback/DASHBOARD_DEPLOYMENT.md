# Cloudflare Dashboard deployment (phone-friendly)

This guide deploys the already-tested independent scan fallback without installing Node.js or using a terminal. It does **not** automate the provider's ads, access trade data, or call RBLXValue/Chroma/Telegram.

## Before starting

- Sign in to your own Cloudflare account. The Worker is designed for the Cloudflare Free plan, subject to the account's current quotas.
- Create a GitHub fine-grained personal access token restricted to **only** `hg5911959-hue/mm2-trade-scanner`.
- Give it the repository permission **Actions: Read and write**. Do not grant Contents, Administration, or broader organization access.
- Never paste the token into GitHub source files, chat, issues, or the Worker code editor.

## Deploy from the Cloudflare dashboard

1. Open the Cloudflare dashboard and choose **Workers & Pages**.
2. Select **Create application** → **Create Worker**. Give it the name `mm2-independent-scan-fallback`.
3. Deploy the starter Worker, then choose **Edit code**.
4. Replace the starter source with the complete contents of [`src/index.mjs`](./src/index.mjs) from this directory in the repository. Save and deploy.
5. Open the Worker **Settings** → **Variables and Secrets**.
6. Add this plain-text variable:
   - Name: `GITHUB_REPOSITORY`
   - Value: `hg5911959-hue/mm2-trade-scanner`
7. Add this encrypted secret (not a plain-text variable):
   - Name: `GITHUB_TOKEN`
   - Value: your fine-grained GitHub token from the prerequisites.
8. Open **Settings** → **Triggers** → **Cron Triggers** and add:
   - `*/5 * * * *`
9. Save the settings and deploy the Worker again if the dashboard requests it.

## Verify safely

- Open the Worker URL with `/health`. It should return `ok`.
- Open **Logs** and confirm the first scheduled invocation returns a safe result such as `latest_success_is_fresh`, `scan_already_active`, or `dispatch_cooldown`.
- Do not force a stale state or test by creating a fake failed scan. Wait for real conditions; when the latest successful scan becomes at least 25 minutes old and there is no active scan or recent live dispatch, the Worker may dispatch the existing GitHub scanner workflow.
- Verify any `dispatched` result against GitHub Actions. GitHub's scanner concurrency and durable state remain authoritative.
- The Worker must not log the token. If logs show an HTTP error, fix the permission/configuration instead of broadening token scope.

## Rollback

- In Cloudflare **Workers & Pages** → this Worker → **Settings** → **Triggers**, remove the Cron Trigger or disable the Worker.
- The native GitHub schedule and in-repository watchdog remain the primary scheduler; removing this optional Worker does not disable them.
- Revoke the fine-grained token in GitHub if it is no longer needed.

## Important limitations

- This Worker is not active until the account owner completes deployment and a real Cron invocation is observed.
- It is only a missed-scan trigger, not an independent price collector or a guarantee against BloxSwaps feed omissions.
- Keep the token scoped to this repository and Actions permission only.
