"""Pure 80%-budget Telegram warning policy for the RBLXValue request budget (#327).

Local-ledger only: this module never performs an API request and never reads
or writes a ledger itself. The caller (workflow or scanner hook) supplies the
rolling request count and decides persistence/delivery.

Fail-closed rules:
- Unknown or malformed ledger values never produce a warning and never
  produce a false "all clear".
- The warning is throttled: once sent for a given UTC day + threshold
  bucket, it is not repeated until the count crosses a higher bucket or the
  UTC day changes.
- Crossing exactly into the threshold (not repeatedly at or above it) is the
  trigger, so a single crossing cannot spam.
"""
from __future__ import annotations

DEFAULT_LIMIT = 60
DEFAULT_RESERVE = 30
DEFAULT_THRESHOLD_PERCENT = 80
# Warn buckets: 80%, 90%, 100% of the limit. Each higher bucket may warn once.
BUCKET_STEP_PERCENT = 10


def budget_state(requests_used, *, limit=DEFAULT_LIMIT, reserve=DEFAULT_RESERVE):
    """Classify the rolling RBLXValue request ledger against the daily budget.

    Returns a dict with:
    - ``state``: ``ok`` | ``warning`` | ``exhausted`` | ``invalid``
    - ``percent_used``: integer percentage (or None when invalid)
    - ``remaining``: limit - requests_used (can be negative)
    - ``below_reserve``: True when fewer than ``reserve`` requests remain

    ``invalid`` covers malformed input (non-int, bool, negative) and callers
    must treat it as fail-closed: no warning, no false clearance.
    """
    if (
        isinstance(requests_used, bool)
        or not isinstance(requests_used, int)
        or isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit <= 0
        or isinstance(reserve, bool)
        or not isinstance(reserve, int)
        or reserve < 0
        or requests_used < 0
    ):
        return {
            "state": "invalid",
            "percent_used": None,
            "remaining": None,
            "below_reserve": None,
            "limit": None,
            "reserve": None,
        }
    percent_used = requests_used * 100 // limit
    remaining = limit - requests_used
    if requests_used >= limit:
        state = "exhausted"
    elif percent_used >= DEFAULT_THRESHOLD_PERCENT:
        state = "warning"
    else:
        state = "ok"
    return {
        "state": state,
        "percent_used": percent_used,
        "remaining": remaining,
        "below_reserve": remaining < reserve,
        "limit": limit,
        "reserve": reserve,
    }


def _bucket(percent_used, *, threshold_percent=DEFAULT_THRESHOLD_PERCENT):
    """Bucket the usage percent so each 10%-step warns at most once per day."""
    if percent_used is None:
        return None
    step = BUCKET_STEP_PERCENT
    floor = max(threshold_percent, (percent_used // step) * step)
    return floor


def warn_decision(
    requests_used,
    *,
    last_warned=None,
    utc_date=None,
    limit=DEFAULT_LIMIT,
    reserve=DEFAULT_RESERVE,
    threshold_percent=DEFAULT_THRESHOLD_PERCENT,
):
    """Decide whether the throttled 80% Telegram warning should be sent now.

    ``last_warned`` is the previously persisted record, e.g.
    ``{"utc_date": "2026-12-07", "bucket": 80}`` or ``None`` when nothing was
    ever sent.

    Returns ``{"send": bool, "bucket": int|None, "percent_used": int|None,
    "reason": str}``. Sends only when:
    - the ledger is valid,
    - usage is at or above ``threshold_percent``,
    - and no warning was already sent for this UTC day at this bucket or a
      higher one.
    """
    state_info = budget_state(requests_used, limit=limit, reserve=reserve)
    if state_info["state"] == "invalid":
        return {
            "send": False,
            "bucket": None,
            "percent_used": None,
            "reason": "invalid ledger; fail closed",
        }
    percent_used = state_info["percent_used"]
    if percent_used < threshold_percent:
        return {
            "send": False,
            "bucket": None,
            "percent_used": percent_used,
            "reason": "below threshold",
        }
    bucket = _bucket(percent_used, threshold_percent=threshold_percent)
    if isinstance(last_warned, dict):
        warned_day = last_warned.get("utc_date")
        warned_bucket = last_warned.get("bucket")
        if (
            warned_day == utc_date
            and isinstance(warned_bucket, int)
            and not isinstance(warned_bucket, bool)
            and warned_bucket >= bucket
        ):
            return {
                "send": False,
                "bucket": bucket,
                "percent_used": percent_used,
                "reason": "already warned for this bucket today",
            }
    return {
        "send": True,
        "bucket": bucket,
        "percent_used": percent_used,
        "reason": (
            "budget exhausted"
            if state_info["state"] == "exhausted"
            else "threshold crossed"
        ),
    }