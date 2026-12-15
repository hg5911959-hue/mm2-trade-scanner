# Security Policy

## Supported versions

This repository is a live automation (scanner + scheduled GitHub Actions workflows).
Only the latest commit on `main` is supported; no historical releases are maintained.

## Reporting a vulnerability

Do **not** open a public issue for security-sensitive reports.

Use GitHub's **Private vulnerability reporting** (Security → Report a vulnerability)
when that option is enabled for this repository. If it is unavailable, contact the
repository owner privately through GitHub; do not publish exploit details in a public issue.

Include, if applicable:

1. Affected workflow file or tool (e.g. `.github/workflows/scan.yml`, `tools/*`).
2. Minimum steps or inputs to reproduce.
3. Expected vs. observed behavior.
4. Any logs that show the failure (redact tokens, chat IDs, and item identifiers).

## Scope

In scope:

- Injection into workflow runs via untrusted feed content (BloxSwaps posts, Discord messages, price archives).
- Secret exposure through Actions logs or persisted `data/` snapshots.
- Logic flaws that cause false "profit" qualification (wrong item identity, stale price source, missing same-offer gate).

Out of scope:

- The upstream services scanned (BloxSwaps, RBLXValue, Supreme values, Chroma.gg) — report those to their operators.
- Roblox / Murder Mystery 2 game issues.
- Automated scanner results ("this bot alerted a bad trade") — those are data-quality reports, not vulnerabilities; file a normal issue instead.

## Disclosure timeline

- Reports are triaged as promptly as practical; no response or remediation deadline is guaranteed.
- Credit may be given with the reporter's consent.
