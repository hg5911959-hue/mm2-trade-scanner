"""Pure throttled warning policy for the RBLXValue normal request budget.

The routine collector is limited to 30 requests per rolling 24 hours. A further
30 requests remain reserved under the 60-request hard ceiling. This module
uses only a caller-supplied ledger count; it performs no I/O or API requests.
"""
from __future__ import annotations

DEFAULT_LIMIT = 30
DEFAULT_HARD_LIMIT = 60
DEFAULT_THRESHOLD_PERCENT = 80
BUCKET_STEP_PERCENT = 10


def budget_state(requests_used, *, limit=DEFAULT_LIMIT, hard_limit=DEFAULT_HARD_LIMIT):
    """Classify usage against the normal cap and hard ceiling.

    Percentages are capped at 100 so legacy usage above the new normal cap
    maps to the single exhausted bucket rather than inventing 120% buckets.
    """
    if (
        isinstance(requests_used, bool)
        or not isinstance(requests_used, int)
        or requests_used < 0
        or isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit <= 0
        or isinstance(hard_limit, bool)
        or not isinstance(hard_limit, int)
        or hard_limit < limit
    ):
        return {
            "state": "invalid",
            "percent_used": None,
            "remaining": None,
            "reserve_remaining": None,
            "limit": None,
            "hard_limit": None,
        }

    percent_used = min(100, requests_used * 100 // limit)
    remaining = max(0, limit - requests_used)
    reserve_remaining = max(0, hard_limit - max(limit, requests_used))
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
        "reserve_remaining": reserve_remaining,
        "limit": limit,
        "hard_limit": hard_limit,
    }


def _bucket(percent_used, *, threshold_percent=DEFAULT_THRESHOLD_PERCENT):
    if percent_used is None:
        return None
    bounded = min(100, percent_used)
    return max(threshold_percent, (bounded // BUCKET_STEP_PERCENT) * BUCKET_STEP_PERCENT)


def warn_decision(
    requests_used,
    *,
    last_warned=None,
    utc_date=None,
    limit=DEFAULT_LIMIT,
    hard_limit=DEFAULT_HARD_LIMIT,
    threshold_percent=DEFAULT_THRESHOLD_PERCENT,
):
    """Return a once-per-day, per-increasing-usage-bucket warning decision."""
    state = budget_state(requests_used, limit=limit, hard_limit=hard_limit)
    if state["state"] == "invalid":
        return {
            "send": False,
            "bucket": None,
            "percent_used": None,
            "reason": "invalid ledger; fail closed",
        }
    percent_used = state["percent_used"]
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
        "reason": "budget exhausted" if state["state"] == "exhausted" else "threshold crossed",
    }
