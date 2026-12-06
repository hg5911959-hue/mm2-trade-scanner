# Historical engineering report (archived)

The full historical phase log is preserved at [docs/archive/REPORT.md](docs/archive/REPORT.md).
This root-level pointer remains for compatibility with existing repository checks and old links.
It is not the current operating specification; use [README.md](README.md) and
[docs/CONFIGURATION.md](docs/CONFIGURATION.md) for current behavior.

Baseline test suite: **387 tests** (historical pre-v13 baseline; retained for comparison and not the current suite count).

Latest verified CI on PR #324 head `41713e750bdb87b3927624843ef49ad503f2c915` (2026-12-06): **1,016 tests passed twice**, repository-wide Ruff checks passed, configured mypy passed, dashboard JavaScript validation passed, and the ROBASE Pricing workflow passed. This is PR-head evidence and is not a claim that PR #324 has been merged into main.

The `before-v13` baseline tag remains uncreated because this integration does not expose
a GitHub tag creation operation. Do not substitute a branch and describe it as a tag.
