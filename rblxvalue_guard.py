"""Persistent request budget and circuit breaker for RBLXValue API calls."""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import stat
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tools.scanner_config import CONFIG

BUDGET_FILE = Path("data/rblxvalue_request_budget.json")
BLOCK_FILE = Path("data/api_key_blocked.json")
HARD_DAILY_REQUEST_LIMIT = 60
# The owner-approved routine rolling 24-hour budget now uses the full 60 requests.
# No hidden reserve remains; the hard cap and routine cap are the same.
RESERVED_REQUEST_CAPACITY = 0
NORMAL_DAILY_REQUEST_LIMIT = HARD_DAILY_REQUEST_LIMIT
DAILY_REQUEST_LIMIT = min(
    NORMAL_DAILY_REQUEST_LIMIT,
    CONFIG.rblxvalue_daily_request_limit,
)
BLOCK_STEPS = (21600, 43200, 86400, 172800)
PERMANENT_BLOCK_AFTER = 5
ALERT_INTERVAL_SECONDS = 24 * 60 * 60
ALERT_RETRY_SECONDS = 5 * 60
REQUESTS_THIS_RUN = 0
MAX_GUARD_STATE_BYTES = 256 * 1024


class RblxValueGuardError(RuntimeError):
    """Base exception for safe API guard stops."""


class RblxValueKeyBlocked(RblxValueGuardError):
    """Credential is blocked or currently inside its circuit-breaker window."""


class RblxValueAdRenewalRequired(RblxValueGuardError):
    """The provider requires the user to renew access by viewing its ad."""


class RblxValueBudgetExceeded(RblxValueGuardError):
    """The persistent rolling 24-hour API request budget is exhausted."""


def _now_iso(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).isoformat()


def key_fingerprint(key: str | None = None) -> str:
    secret = (os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key).strip()
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:16] if secret else "missing"


def _read_json(path: Path) -> dict[str, Any]:
    """Read a bounded regular file without following symlinks or resetting corruption."""
    try:
        flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0))
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise RblxValueGuardError(
            f"[rblxvalue-state] cannot safely open safety state file {path.name}; refusing API request"
        ) from exc

    try:
        with os.fdopen(descriptor, "rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise RblxValueGuardError(
                    f"[rblxvalue-state] safety state file {path.name} is not a regular file; refusing API request"
                )
            if metadata.st_size > MAX_GUARD_STATE_BYTES:
                raise RblxValueGuardError(
                    f"[rblxvalue-state] safety state file {path.name} exceeds the size limit; refusing API request"
                )
            raw_bytes = handle.read(MAX_GUARD_STATE_BYTES + 1)
        if len(raw_bytes) > MAX_GUARD_STATE_BYTES:
            raise RblxValueGuardError(
                f"[rblxvalue-state] safety state file {path.name} exceeds the size limit; refusing API request"
            )
        try:
            raw = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise RblxValueGuardError(
                f"[rblxvalue-state] safety state file {path.name} is not valid UTF-8; refusing API request"
            ) from exc
    except RblxValueGuardError:
        raise
    except OSError as exc:
        raise RblxValueGuardError(
            f"[rblxvalue-state] cannot read safety state file {path.name}; refusing API request"
        ) from exc

    try:
        value = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} is invalid JSON; refusing API request"
        ) from exc
    if not isinstance(value, dict):
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has an invalid root; refusing API request"
        )
    return value


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    """Atomically replace state without following a predictable temporary path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _validated_block_state(path: Path) -> dict[str, Any]:
    """Validate persisted breaker state; malformed safety state must fail closed."""
    state = _read_json(path)
    if not state:
        return {}
    schema_version = state.get("schema_version")
    if type(schema_version) is not int or schema_version not in (2, 3):
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has an unsupported schema; refusing API request"
        )
    fingerprint = state.get("key_fingerprint")
    if not isinstance(fingerprint, str) or len(fingerprint) != 16 or any(
        char not in "0123456789abcdef" for char in fingerprint
    ):
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has an invalid key fingerprint; refusing API request"
        )
    permanent = state.get("permanent")
    if not isinstance(permanent, bool):
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has an invalid permanent flag; refusing API request"
        )
    try:
        until_raw = state["blocked_until_epoch"]
        seconds_raw = state["blocked_seconds"]
        if isinstance(until_raw, bool) or isinstance(seconds_raw, bool):
            raise TypeError("boolean timestamp/duration")
        until = float(until_raw)
        consecutive = state["consecutive_blocks"]
        seconds = float(seconds_raw)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has invalid block timing; refusing API request"
        ) from exc
    if (
        not (until > 0 and until < float("inf"))
        or isinstance(consecutive, bool)
        or not isinstance(consecutive, int)
        or consecutive < 1
        or not (seconds > 0 and seconds < float("inf"))
        or seconds not in BLOCK_STEPS
    ):
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has invalid block timing; refusing API request"
        )
    # Schema 2 used the historical three-rejection permanent lock. Schema 3
    # uses the intended 6h -> 12h -> 24h -> 48h -> permanent escalation.
    permanent_after = 3 if schema_version == 2 else PERMANENT_BLOCK_AFTER
    expected_permanent = consecutive >= permanent_after
    expected_seconds = BLOCK_STEPS[min(consecutive - 1, len(BLOCK_STEPS) - 1)]
    if permanent != expected_permanent or seconds != expected_seconds:
        raise RblxValueGuardError(
            f"[rblxvalue-state] safety state file {path.name} has inconsistent block escalation; refusing API request"
        )
    return state


def _active_block(now: float, key: str, block_path: Path) -> dict[str, Any] | None:
    state = _validated_block_state(block_path)
    if not state:
        return None
    fingerprint = key_fingerprint(key)
    if state.get("key_fingerprint") != fingerprint:
        # A rotated credential must not inherit the previous key's breaker.
        try:
            block_path.unlink()
        except FileNotFoundError:
            pass
        return None
    until = float(state["blocked_until_epoch"])
    return state if until > now else None


def is_key_blocked(*, now: float | None = None, key: str | None = None,
                   block_path: Path | None = None) -> bool:
    current = time.time() if now is None else float(now)
    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    return _active_block(current, secret, block_path or BLOCK_FILE) is not None


def mark_key_blocked(reason: str, *, now: float | None = None, key: str | None = None,
                     block_path: Path | None = None) -> dict[str, Any]:
    current = time.time() if now is None else float(now)
    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    path = block_path or BLOCK_FILE
    old = _read_json(path)
    fingerprint = key_fingerprint(secret)
    same_key = old.get("key_fingerprint") == fingerprint
    consecutive = int(old.get("consecutive_blocks", 0)) + 1 if same_key else 1
    permanent = consecutive >= PERMANENT_BLOCK_AFTER
    seconds = BLOCK_STEPS[min(consecutive - 1, len(BLOCK_STEPS) - 1)]
    state = {
        "schema_version": 3, "blocked_at_utc": _now_iso(current),
        "blocked_until_utc": None if permanent else _now_iso(current + seconds),
        "blocked_until_epoch": 1e30 if permanent else current + seconds,
        "blocked_seconds": seconds, "permanent": permanent,
        "consecutive_blocks": consecutive, "key_fingerprint": fingerprint,
        "reason": str(reason)[:120],
        "last_alert_attempt_epoch": old.get("last_alert_attempt_epoch") if same_key else None,
        "last_alert_sent_epoch": old.get("last_alert_sent_epoch") if same_key else None,
    }
    _atomic_json(path, state)
    return state


def mark_key_success(*, key: str | None = None, block_path: Path | None = None) -> bool:
    """Reset consecutive credential rejections after a successful API response."""
    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    path = block_path or BLOCK_FILE
    state = _read_json(path)
    if not state or state.get("key_fingerprint") != key_fingerprint(secret):
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    return True

def claim_block_alert(*, now: float | None = None, key: str | None = None,
                      block_path: Path | None = None) -> bool:
    current = time.time() if now is None else float(now)
    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    path = block_path or BLOCK_FILE
    state = _read_json(path)
    if not state or state.get("key_fingerprint") != key_fingerprint(secret):
        return False
    if state.get("permanent"):
        if state.get("permanent_notice_sent"):
            return False
        try:
            last_permanent_attempt = float(state.get("permanent_notice_attempt_epoch") or 0)
        except (TypeError, ValueError):
            last_permanent_attempt = 0
        if last_permanent_attempt > 0 and current - last_permanent_attempt < ALERT_RETRY_SECONDS:
            return False
        state["permanent_notice_attempt_epoch"] = current
        state["permanent_notice_attempt_at_utc"] = _now_iso(current)
        _atomic_json(path, state)
        return True
    try:
        last_sent = float(state.get("last_alert_sent_epoch") or 0)
    except (TypeError, ValueError):
        last_sent = 0
    if last_sent > 0 and current - last_sent < ALERT_INTERVAL_SECONDS:
        return False
    try:
        last_attempt = float(state.get("last_alert_attempt_epoch") or 0)
    except (TypeError, ValueError):
        last_attempt = 0
    if last_attempt > 0 and current - last_attempt < ALERT_RETRY_SECONDS:
        return False
    state["last_alert_attempt_epoch"] = current
    state["last_alert_attempt_at_utc"] = _now_iso(current)
    _atomic_json(path, state)
    return True


def mark_block_alert_sent(*, now: float | None = None, key: str | None = None,
                          block_path: Path | None = None) -> bool:
    """Record successful Telegram delivery; failed attempts remain retryable."""
    current = time.time() if now is None else float(now)
    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    path = block_path or BLOCK_FILE
    state = _read_json(path)
    if not state or state.get("key_fingerprint") != key_fingerprint(secret):
        return False
    state["last_alert_sent_epoch"] = current
    state["last_alert_sent_at_utc"] = _now_iso(current)
    if state.get("permanent"):
        state["permanent_notice_sent"] = True
        state["permanent_notice_sent_at_utc"] = _now_iso(current)
    _atomic_json(path, state)
    return True


def ensure_request_capacity(
    required: int,
    *,
    now: float | None = None,
    key: str | None = None,
    budget_path: Path | None = None,
    block_path: Path | None = None,
    limit: int | None = None,
    workflow: str | None = None,
) -> int:
    """Fail before pagination when the remaining routine budget cannot finish it."""
    if isinstance(required, bool) or not isinstance(required, int) or required < 1:
        raise RblxValueGuardError(
            "[rblxvalue-state] required request capacity must be a positive integer"
        )
    if isinstance(now, bool):
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is invalid; refusing collection"
        )
    try:
        current = time.time() if now is None else float(now)
        datetime.fromtimestamp(current, UTC)
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is invalid; refusing collection"
        ) from exc
    if not math.isfinite(current) or current <= 0:
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is non-finite; refusing collection"
        )

    current_workflow = str(workflow or os.environ.get("GITHUB_WORKFLOW") or "local").strip()
    if (
        not current_workflow
        or len(current_workflow) > 100
        or any(ord(char) < 32 for char in current_workflow)
    ):
        raise RblxValueGuardError(
            "[rblxvalue-state] workflow identifier is invalid; refusing collection"
        )

    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    _active = _active_block(current, secret, block_path or BLOCK_FILE)
    if _active:
        raise RblxValueKeyBlocked(
            f"[rblxvalue-key-blocked] API key circuit breaker active until {_active.get('blocked_until_utc')}; no collection started"
        )

    state = _read_json(budget_path or BUDGET_FILE)
    raw_timestamps = state.get("request_timestamps_epoch", [])
    if not isinstance(raw_timestamps, list):
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget timestamps are not a list; refusing collection"
        )
    if "request_workflows" not in state:
        raw_workflows = ["legacy/unknown"] * len(raw_timestamps)
    else:
        raw_workflows = state["request_workflows"]
        if not isinstance(raw_workflows, list) or len(raw_workflows) != len(raw_timestamps):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget timestamps/workflows are invalid; refusing collection"
            )

    cutoff = current - 86400
    recent_count = 0
    for stamp_raw, workflow_name in zip(raw_timestamps, raw_workflows):
        if not isinstance(workflow_name, str) or (
            not workflow_name.strip()
            or len(workflow_name) > 100
            or any(ord(char) < 32 for char in workflow_name)
        ):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget workflow identifier is invalid; refusing collection"
            )
        if isinstance(stamp_raw, bool):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains a boolean timestamp; refusing collection"
            )
        try:
            stamp = float(stamp_raw)
            datetime.fromtimestamp(stamp, UTC)
        except (TypeError, ValueError, OverflowError, OSError) as exc:
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains an invalid timestamp; refusing collection"
            ) from exc
        if not math.isfinite(stamp) or stamp <= 0:
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains a non-finite timestamp; refusing collection"
            )
        if stamp > cutoff:
            recent_count += 1

    if limit is None:
        cap = DAILY_REQUEST_LIMIT
    else:
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget limit must be an integer; refusing collection"
            )
        cap = min(HARD_DAILY_REQUEST_LIMIT, max(1, limit))

    available = max(0, cap - recent_count)
    if available < required:
        raise RblxValueBudgetExceeded(
            "[rblxvalue-budget-insufficient] paginated collection needs "
            f"{required} more request(s), but only {available} routine request(s) remain "
            f"({recent_count}/{cap}); refusing pagination before additional API calls"
        )
    return available


def reserve_request(
    *, now: float | None = None, key: str | None = None,
    budget_path: Path | None = None, block_path: Path | None = None,
    limit: int | None = None, workflow: str | None = None,
) -> int:
    """Persist one attempted HTTP request before network I/O; retries count too."""
    global REQUESTS_THIS_RUN
    if isinstance(now, bool):
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is invalid; refusing API request"
        )
    try:
        current = time.time() if now is None else float(now)
    except (TypeError, ValueError, OverflowError) as exc:
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is invalid; refusing API request"
        ) from exc
    if not math.isfinite(current) or current <= 0:
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is non-finite or non-positive; refusing API request"
        )
    try:
        datetime.fromtimestamp(current, UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget clock is outside the supported range; refusing API request"
        ) from exc

    current_workflow = str(workflow or os.environ.get("GITHUB_WORKFLOW") or "local").strip()
    if (
        not current_workflow or len(current_workflow) > 100
        or any(ord(char) < 32 for char in current_workflow)
    ):
        raise RblxValueGuardError(
            "[rblxvalue-state] workflow identifier is invalid; refusing API request"
        )

    secret = os.environ.get("RBLXVALUE_API_KEY", "") if key is None else key
    path = budget_path or BUDGET_FILE
    active = _active_block(current, secret, block_path or BLOCK_FILE)
    if active:
        raise RblxValueKeyBlocked(
            f"[rblxvalue-key-blocked] API key circuit breaker active until {active.get('blocked_until_utc')}; no request sent"
        )
    state = _read_json(path)
    cutoff = current - 86400
    raw_timestamps = state.get("request_timestamps_epoch", [])
    if not isinstance(raw_timestamps, list):
        raise RblxValueGuardError(
            "[rblxvalue-state] request budget timestamps are not a list; refusing API request"
        )

    # Missing workflow metadata identifies a legacy ledger. An explicitly
    # present but empty/malformed list is corruption, not a legacy migration.
    if "request_workflows" not in state:
        raw_workflows = ["legacy/unknown"] * len(raw_timestamps)
    else:
        raw_workflows = state["request_workflows"]
        if not isinstance(raw_workflows, list) or len(raw_workflows) != len(raw_timestamps):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget timestamps/workflows are invalid; refusing API request"
            )

    timestamps: list[float] = []
    workflows: list[str] = []
    for value, workflow_name in zip(raw_timestamps, raw_workflows):
        if not isinstance(workflow_name, str) or (
            not workflow_name.strip() or len(workflow_name) > 100
            or any(ord(char) < 32 for char in workflow_name)
        ):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget workflow identifier is invalid; refusing API request"
            )
        if isinstance(value, bool):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains a boolean timestamp; refusing API request"
            )
        try:
            stamp = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains an invalid timestamp; refusing API request"
            ) from exc
        if not math.isfinite(stamp) or stamp <= 0:
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget contains a non-finite timestamp; refusing API request"
            )
        # Keep future timestamps too: a clock-skewed ledger must consume budget,
        # not silently grant extra requests until wall-clock time catches up.
        if stamp > cutoff:
            timestamps.append(stamp)
            workflows.append(workflow_name)

    if limit is None:
        cap = DAILY_REQUEST_LIMIT
    else:
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise RblxValueGuardError(
                "[rblxvalue-state] request budget limit must be an integer; refusing API request"
            )
        cap = min(HARD_DAILY_REQUEST_LIMIT, max(1, limit))

    def _persist() -> None:
        _atomic_json(path, {
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": cap,
            "request_timestamps_epoch": timestamps,
            "request_workflows": workflows,
            "request_counts_by_workflow": {
                name: workflows.count(name) for name in sorted(set(workflows))
            },
            "updated_at_utc": _now_iso(current),
        })

    if len(timestamps) >= cap:
        _persist()
        raise RblxValueBudgetExceeded(
            f"[rblxvalue-budget-exhausted] rolling 24-hour request budget reached ({len(timestamps)}/{cap}); refusing API call"
        )
    timestamps.append(current)
    workflows.append(current_workflow)
    _persist()
    REQUESTS_THIS_RUN += 1
    return len(timestamps)

def requests_this_run() -> int:
    return REQUESTS_THIS_RUN


def reset_run_counter() -> None:
    global REQUESTS_THIS_RUN
    REQUESTS_THIS_RUN = 0


def log_request_count() -> None:
    print(f"[rblxvalue-budget] requests_this_run={REQUESTS_THIS_RUN}; daily_limit={DAILY_REQUEST_LIMIT}")


def is_ad_renewal_required(status: int, detail: str) -> bool:
    """Recognize the provider's human ad-renewal gate, not credential revocation."""
    if int(status) not in (200, 401, 403):
        return False
    text = str(detail or "").casefold()
    markers = (
        "watch an ad", "watch ad", "watch the ad", "watch the ads", "watching an ad",
        "watching ads", "watching the ad", "watching the ads",
        "view an ad", "view ad", "view the ad", "view the ads", "viewing an ad",
        "viewing ads", "viewing the ad", "viewing the ads",
        "watch advertisement", "watch advertisements", "view advertisement",
        "view advertisements", "advertisement required", "advertising required",
        "ad required", "ads required", "ad verification required",
        "watch a video", "watch video ad", "ad renewal", "ad-view",
        "ad view", "ad-supported access", "advertisement to continue",
        "advertisements to continue", "ads to continue",
        "renew access by watching", "access expires after 12 hours",
        "12 hour ad", "12-hour ad", "12h ad", "every 12 hours",
    )
    if any(marker in text for marker in markers):
        return True
    # Providers sometimes phrase the gate as an expired API/session that can
    # be renewed by viewing ads, without using the exact "watch an ad" wording.
    has_ad_reference = any(term in text for term in (" ad ", " ads ", "advert", "advertising"))
    has_renewal_action = any(term in text for term in (
        "renew", "renewal", "12 hour", "12-hour", "12h", "watch", "view",
        "continue access", "restore access", "required", "complete", "verification",
        "activate", "reactivate", "unlock", "enable",
    ))
    challenge_response = any(term in text for term in (
        "cloudflare", "captcha", "challenge-platform", "cf-chl-", "cf-mitigated",
    ))
    return has_ad_reference and has_renewal_action and not challenge_response


def is_key_error(status: int, detail: str) -> bool:
    text = str(detail or "").casefold()
    # The 12-hour ad gate is a renewable access condition, not a dead key.
    if is_ad_renewal_required(status, detail):
        return False
    # A generic "account suspended/inactive" message is not proof that the
    # API credential itself is invalid. Require explicit credential context.
    key_context = any(marker in text for marker in (
        "api key", "api-key", "apikey", "access key", "credential", "token",
    ))
    invalid_marker = any(marker in text for marker in (
        "invalid", "inactive", "suspended", "deactivated", "revoked", "expired",
        "not activated", "not been activated", "has not activated", "not active", "unactivated", "activation required", "disabled",
    ))
    if int(status) == 403 and any(marker in text for marker in ("cloudflare", "captcha", "challenge-platform", "cf-chl-", "cf-mitigated")):
        return False
    return int(status) == 401 or (key_context and invalid_marker)


def raise_for_key_error(status: int, detail: str, *, key: str | None = None, now: float | None = None) -> None:
    if is_ad_renewal_required(status, detail):
        raise RblxValueAdRenewalRequired(
            "[rblxvalue-ad-renewal] RBLXValue access needs its 12-hour ad renewal. "
            "Watch the provider's ad, then allow the next scheduled API run; "
            "the API key is not marked invalid and no credential breaker is applied."
        )
    if is_key_error(status, detail):
        reason = f"HTTP {status}" if int(status) in (401, 403) else "invalid/inactive/suspended credential"
        state = mark_key_blocked(reason, key=key, now=now)
        if state.get("permanent"):
            block_description = "no API requests until the key fingerprint changes"
        else:
            hours = max(1, int(float(state.get("blocked_seconds", 0)) // 3600))
            block_description = f"circuit breaker set for {hours} hours"
        raise RblxValueKeyBlocked(
            f"[rblxvalue-key-blocked] RBLXValue credential rejected ({reason}); {block_description}"
        )

def jittered_delay(delay: float) -> float:
    base = max(0.0, float(delay))
    return base + random.uniform(0.0, min(1.0, max(0.05, base * 0.1)))
