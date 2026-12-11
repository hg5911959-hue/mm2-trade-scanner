"""Pure qualification gate combining Supreme value non-loss and Chroma 7D cash profit.

The caller must pass items already resolved through the exact ROBASE/RBLXValue
identity crosswalk. This module deliberately has no API, filesystem, scanner,
or Telegram dependencies.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any


CASH_PRICE_BASIS = "chromas.gg Price (7d)"
MIN_CASH_PROFIT_USD = 2.0
MIN_COMPLETED_SALES = 3
DEFAULT_CASH_PRICE_MAX_AGE_SECONDS = 40 * 60

# RBLXValue labels accepted for every weapon the user receives.
MINIMUM_RECEIVE_STABILITY = frozenset({
    "rising", "overpaid for", "doing well", "improving", "stable",
})


def _exact_quantity(item: Mapping[str, Any]) -> int | None:
    low = item.get("quantity_min")
    high = item.get("quantity_max")
    if isinstance(low, bool) or isinstance(high, bool):
        return None
    if not isinstance(low, int) or not isinstance(high, int):
        return None
    if low < 1 or high != low:
        return None
    return low


def _side_total(
    items: Sequence[Mapping[str, Any]],
    cash_items_by_slug: Mapping[str, Mapping[str, Any]],
) -> tuple[Decimal | None, str | None]:
    if not items:
        return None, "trade side is empty"
    total = Decimal("0")
    seen_identities: dict[str, tuple[str, Decimal]] = {}
    for item in items:
        if not isinstance(item, Mapping):
            return None, "malformed item record"
        rblx_slug = str(item.get("rblx_slug") or "").strip().casefold()
        robase_slug = str(item.get("robase_slug") or "").strip().casefold()
        if not rblx_slug or not robase_slug:
            return None, "missing exact item identity"
        if item.get("rblx_value_status") != "numeric":
            return None, "missing or invalid Supreme value"
        raw_supreme = item.get("supreme_value")
        if isinstance(raw_supreme, bool) or raw_supreme is None:
            supreme_value = None
        else:
            try:
                supreme_value = Decimal(str(raw_supreme))
            except (InvalidOperation, TypeError, ValueError):
                supreme_value = None
        quantity = _exact_quantity(item)
        if (
            supreme_value is None
            or not supreme_value.is_finite()
            or supreme_value <= 0
            or quantity is None
        ):
            return None, "invalid Supreme value or uncertain quantity"

        previous = seen_identities.get(robase_slug)
        identity = (rblx_slug, supreme_value)
        if previous is not None and previous != identity:
            return None, "ambiguous duplicate item identity"
        seen_identities[robase_slug] = identity

        price_row = cash_items_by_slug.get(robase_slug)
        if not isinstance(price_row, Mapping):
            return None, "missing Chroma 7D price row"
        if price_row.get("status") != "verified":
            return None, "Chroma 7D price is not verified"
        if price_row.get("tier") != "robase":
            return None, "price row is not from the Chroma 7D catalogue"
        if price_row.get("selected_marketplace") != "chromas.gg":
            return None, "price row is not sourced from chromas.gg"
        sample_count = price_row.get("price_sample_count")
        sample_window = price_row.get("price_window_days")
        if type(sample_count) is not int or sample_count < MIN_COMPLETED_SALES:
            return None, "fewer than 3 completed sales"
        if type(sample_window) is not int or sample_window != 7:
            return None, "price sample window is not 7 days"
        verified_raw = str(price_row.get("verified_at_utc") or "")
        try:
            verified_at = datetime.fromisoformat(verified_raw.replace("Z", "+00:00"))
            current_utc = datetime.now(timezone.utc)
            age_seconds = (current_utc - verified_at.astimezone(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None, "Chroma 7D verification timestamp is missing or invalid"
        if (
            verified_at.tzinfo is None
            or verified_at.utcoffset() != timedelta(0)
            or age_seconds < 0
            or age_seconds > DEFAULT_CASH_PRICE_MAX_AGE_SECONDS
        ):
            return None, "Chroma 7D price is stale or future-dated"

        total += supreme_value * quantity
        if not total.is_finite():
            return None, "Supreme value total is not finite"
    return total, None


def evaluate_dual_gate(
    give_items: Sequence[Mapping[str, Any]],
    receive_items: Sequence[Mapping[str, Any]],
    cash_result: Mapping[str, Any],
    cash_items_by_slug: Mapping[str, Mapping[str, Any]],
    *,
    snapshot_date: str,
    today: str | None = None,
    snapshot_fetched_at_utc: str | None = None,
    max_snapshot_age_seconds: int = 36 * 60 * 60,
    min_cash_profit: float = MIN_CASH_PROFIT_USD,
) -> dict[str, Any]:
    """Return a fail-closed decision and totals for one offer.

    Supreme value uses only the prepared `supreme_value` field, which originates
    from RBLXValue `value_source_b`. No alternate valuation field is inspected.
    Duplicate stacks are multiplied by their exact confirmed quantities.
    """
    expected_day = today or datetime.now(ZoneInfo("Africa/Algiers")).date().isoformat()
    try:
        snapshot_day = date.fromisoformat(snapshot_date)
        expected_day_value = date.fromisoformat(expected_day)
    except (TypeError, ValueError):
        return {"eligible": False, "reason": "invalid Supreme snapshot date"}
    if snapshot_day > expected_day_value or (expected_day_value - snapshot_day).days > 2:
        return {"eligible": False, "reason": "Supreme snapshot is stale"}
    if snapshot_fetched_at_utc:
        try:
            fetched_at = datetime.fromisoformat(
                snapshot_fetched_at_utc.replace("Z", "+00:00")
            )
            current_utc = datetime.now(timezone.utc)
            snapshot_age = (
                current_utc - fetched_at.astimezone(timezone.utc)
            ).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return {"eligible": False, "reason": "Supreme snapshot fetch timestamp is invalid"}
        if (
            fetched_at.tzinfo is None
            or fetched_at.utcoffset() != timedelta(0)
            or snapshot_age < -300
            or snapshot_age > max_snapshot_age_seconds
        ):
            return {"eligible": False, "reason": "Supreme snapshot is stale or future-dated"}
    elif snapshot_date != expected_day:
        return {"eligible": False, "reason": "Supreme snapshot is stale"}

    if not isinstance(cash_result, Mapping):
        return {"eligible": False, "reason": "cash result is missing"}
    if (
        cash_result.get("cash_price_basis") != CASH_PRICE_BASIS
        or cash_result.get("cash_estimate_only") is not False
        or cash_result.get("manual_review") is not False
    ):
        return {"eligible": False, "reason": "cash result provenance is not verified"}
    raw_profit = cash_result.get("cash_profit_worst")
    if isinstance(raw_profit, bool):
        return {"eligible": False, "reason": "cash profit is invalid"}
    try:
        cash_profit = float(raw_profit)
        threshold = float(min_cash_profit)
    except (TypeError, ValueError, OverflowError):
        return {"eligible": False, "reason": "cash profit threshold is invalid"}
    if (
        not math.isfinite(cash_profit)
        or not math.isfinite(threshold)
        or threshold < MIN_CASH_PROFIT_USD
    ):
        return {"eligible": False, "reason": "cash profit or threshold is invalid"}

    for item in receive_items:
        if not isinstance(item, Mapping):
            return {"eligible": False, "reason": "received items: malformed item record"}
        stability = item.get("stability")
        stability_key = stability.strip().casefold() if isinstance(stability, str) else ""
        if stability_key not in MINIMUM_RECEIVE_STABILITY:
            label = stability.strip() if isinstance(stability, str) and stability.strip() else "missing/unverified"
            return {
                "eligible": False,
                "reason": f"received items: Stability below Stable or unverified ({label})",
            }

    give_total, give_error = _side_total(give_items, cash_items_by_slug)
    if give_error:
        return {"eligible": False, "reason": f"given items: {give_error}"}
    receive_total, receive_error = _side_total(receive_items, cash_items_by_slug)
    if receive_error:
        return {"eligible": False, "reason": f"received items: {receive_error}"}

    assert give_total is not None and receive_total is not None
    if receive_total < give_total:
        return {
            "eligible": False,
            "reason": "Supreme value loss",
            "supreme_given": float(give_total),
            "supreme_received": float(receive_total),
            "cash_profit": cash_profit,
        }
    if cash_profit < threshold:
        return {
            "eligible": False,
            "reason": "cash profit below minimum",
            "supreme_given": float(give_total),
            "supreme_received": float(receive_total),
            "cash_profit": cash_profit,
        }
    return {
        "eligible": True,
        "reason": "",
        "supreme_given": float(give_total),
        "supreme_received": float(receive_total),
        "cash_profit": cash_profit,
    }
