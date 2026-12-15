"""Informational stale-offer marker based only on verified feed timestamps."""
from __future__ import annotations

import math
import time

from tools.feed_checkpoint import parse_feed_timestamp

OLDER_OFFER_THRESHOLD_SECONDS = 12 * 60 * 60


def format_offer_staleness_note(
    listing: object,
    *,
    now: float | None = None,
    threshold_seconds: int = OLDER_OFFER_THRESHOLD_SECONDS,
) -> str | None:
    """Return a compact warning for old offers; never infer missing/future ages.

    This is display-only: it does not affect qualification, valuation, ranking,
    deduplication, or delivery. The source posted_at field is authoritative;
    scanner first-seen timestamps are deliberately not used as a fallback.
    """
    if not isinstance(listing, dict):
        return None
    if (
        isinstance(threshold_seconds, bool)
        or not isinstance(threshold_seconds, int)
        or threshold_seconds < 1
        or threshold_seconds > 365 * 24 * 60 * 60
    ):
        return None

    posted_at = parse_feed_timestamp(listing.get("posted_at"))
    if posted_at is None or not math.isfinite(posted_at) or posted_at <= 0:
        return None

    try:
        current = time.time() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        return None
    if isinstance(now, bool) or not math.isfinite(current) or current <= 0:
        return None
    if posted_at > current + 60:
        return None

    age_seconds = current - posted_at
    if age_seconds < threshold_seconds:
        return None

    total_minutes = int(age_seconds // 60)
    days, remainder_minutes = divmod(total_minutes, 24 * 60)
    hours, minutes = divmod(remainder_minutes, 60)
    if days:
        age_label = f"{days}d {hours}h"
    else:
        age_label = f"{hours}h {minutes:02d}m"
    return (
        f"⚠️ OLDER OFFER · feed timestamp is {age_label} old — "
        "confirm availability before trading."
    )
