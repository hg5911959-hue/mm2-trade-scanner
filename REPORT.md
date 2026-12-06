# Historical engineering report (archived)

The full historical phase log is preserved at [docs/archive/REPORT.md](docs/archive/REPORT.md).
This root-level pointer remains for compatibility with existing repository checks and old links.
It is not the current operating specification; use [README.md](README.md) and
[docs/CONFIGURATION.md](docs/CONFIGURATION.md) for current behavior.

Baseline test suite: **387 tests** (historical pre-v13 baseline; retained for comparison and not the current suite count).

Latest verified CI on main-based documentation PR #331 head `bfa9c260b49c6b592a8c093289030707c6677ce9` (2026-12-06): **1,013 tests passed twice**, repository-wide Ruff checks passed, configured mypy passed, and dashboard JavaScript validation passed. PR #324 adds three workflow tests and its head `41713e750bdb87b3927624843ef49ad503f2c915` passed **1,016 tests twice**, plus the ROBASE Pricing workflow. Neither PR is merged. Claude's earlier local count of 1,015 vs PR #324 CI's 1,016 remains an unresolved one-test discrepancy.

The `before-v13` baseline tag remains uncreated because this integration does not expose
a GitHub tag creation operation. Do not substitute a branch and describe it as a tag.
