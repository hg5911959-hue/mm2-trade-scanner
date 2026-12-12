# Current engineering report

**Canonical operating checkpoint:** [MM2PROJECT_STATUS.md](MM2PROJECT_STATUS.md)  
**Latest functional main commit before this documentation-only cleanup:** `5784aab91911722ba997c134c5399a7b8117287d`

## Latest verified quality gate

PR #384 exact-head CI completed successfully:
- **1,172 tests passed twice**.
- Repository Ruff correctness checks passed.
- Configured mypy checks passed.
- Dashboard JavaScript validation passed.
- The data-directory hash remained unchanged. The post-merge main run [#48907599691](https://github.com/hg5911959-hue/mm2-trade-scanner/actions/runs/48907599691) independently passed the same 1,172-test suite twice and all checks.

The 1,015-versus-1,016 test-count discrepancy in the older report is historical and superseded by later full-suite runs. Baseline test suite: **387 tests** (before-v13 historical baseline, not the current suite size).

## Operational snapshot

- Chroma.gg 7D snapshot fetched at 2026-12-12 00:29:49 UTC; 222/222 catalogue rows present.
- 185/214 weapons pass the price and minimum-sales gates; 24 have no usable 7D price and 5 have fewer than 3 completed sales.
- Latest offline RBLXValue snapshot contains 214 Supreme values and 212 Stability values. Cash scanning makes zero live RBLXValue requests.
- The rolling budget ledger had 24 requests in the last 24 hours at 00:40 UTC; 30-request routine cap, 60-request hard cap, and 30-request reserve remain in force.
- Production chain #48904650439 completed scan, state persistence, and scheduler continuation successfully. Feed pagination, identity coverage, duplicate accounting, pending backlog, and uncertain-delivery quarantine checks were healthy.

## Historical records

The historical engineering phase log is preserved at [docs/archive/REPORT.md](docs/archive/REPORT.md). The former stacked project checkpoints are preserved at [docs/archive/PROJECT_STATUS_HISTORY.md](docs/archive/PROJECT_STATUS_HISTORY.md).

The baseline tag note is historical: the old checkpoint recorded that the integration did not expose a tag-creation operation. Do not describe a branch as a tag.
