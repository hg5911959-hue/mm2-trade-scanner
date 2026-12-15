# Contributing to mm2-trade-scanner

Thanks for your interest in improving the scanner. This project is a live
automation with 1,000+ regression tests and scheduled production workflows, so
contributions follow a small set of firm rules.

## Ground rules

1. **Do not change the project's idea.** The scanner scans BloxSwaps P2P trade
   posts, values items from verified price sources, and alerts on Telegram.
   Refactors are welcome; behavior changes need their own reviewed issue first.
2. **Fail closed, never guess.** Unknown item IDs, missing price samples, or
   unavailable sources must reject the candidate — never infer or substitute.
3. **No data pollution.** Tests must never write into `data/`. CI verifies this
   by hashing `data/` before and after the suite, twice.
4. **Secrets stay out of code.** Use Actions secrets (`TELEGRAM_*`,
   `RBLXVALUE_*`). Never commit tokens, chat IDs, or live state.

## Local checks before opening a PR

```bash
# Full isolated suite, twice (matches CI)
python -m unittest discover -s tests

# Repository-wide correctness lint
python -m pip install ruff==0.17.5 && ruff check .

# Typed config modules
python -m pip install mypy==1.18.2
mypy --ignore-missing-imports tools/scanner_config.py tools/scan_modes.py tools/scan_state_actions.py
```

CI (`.github/workflows/tests.yml`) runs the suite twice on Python 3.12,
validates `docs/index.html` inline JavaScript with `node --check`, then runs
Ruff and mypy. A PR is mergeable only when all of that is green.

## Adding or changing a workflow

- Pin third-party actions by full commit SHA (existing workflows do this).
- Keep `permissions: contents: read` unless the job truly needs more.
- Add or update the matching test in `tests/` (e.g. `test_workflow_config.py`).

## Commits and PRs

- One concern per PR; keep diffs focused.
- Describe observed behavior with real values (cycle counts, latency, source
  freshness) instead of vague claims — see `MM2PROJECT_STATUS.md` for the expected
  style.
- Update `MM2PROJECT_STATUS.md` and the relevant `docs/` page when behavior that
  the documents describe changes.

## Licensing

This repository currently has no published license grant. Do not assume that
public availability grants permission to reuse, redistribute, or relicense the
code. The maintainer must publish an explicit license before contributions can
be distributed under a project-wide license.
