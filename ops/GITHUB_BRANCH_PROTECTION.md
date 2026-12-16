# Protect the production branch (mobile-friendly)

The repository currently reports `main.protected=false` and has no rulesets. Until this is changed, GitHub does not enforce CI as a merge gate.

## Recommended ruleset

1. Open the repository in GitHub and go to **Settings** → **Rules** → **Rulesets**.
2. Choose **New ruleset** → **New branch ruleset**.
3. Name it `Protect main`, set **Enforcement status** to **Active**, and target the branch `main`.
4. Do not add broad bypass actors. Keep bypass empty unless you deliberately need an emergency administrator bypass.
5. Enable these rules:
   - **Restrict deletions**.
   - **Block force pushes**.
   - **Require a pull request before merging**.
   - **Require status checks to pass**.
   - **Require branches to be up to date before merging**.
6. In required checks, select the successful scanner test job (`tests` from **MM2 Scanner Tests**) and the successful pricing test job from **ROBASE Pricing Tests** if it is listed as a separate workflow check. Select the checks from the GitHub Actions app, not similarly named third-party checks.
7. Do not require an approval count for this solo-maintainer repository; that could prevent the owner from merging their own PRs.
8. Save the ruleset.

## Verify

- Return to **Settings** → **Rules** → **Rulesets** and confirm `Protect main` is **Active** and targets only `main`.
- Open the repository's **Branches** page. Confirm the main branch now reports protection/ruleset enforcement.
- A pull request should be blocked from merging when a required check fails or is still pending.
- Do not test this by intentionally breaking or failing a production workflow. The required checks are already exercised on normal PRs.

## Rollback

If a ruleset blocks legitimate maintenance, edit or temporarily disable only `Protect main` from the same Rulesets page. Do not delete the scanner workflows or loosen the production price/eligibility gates as a workaround.
