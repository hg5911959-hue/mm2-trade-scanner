"""Deterministic trade evaluation using verified Chroma.gg 7-day seller proceeds."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

PRICE_BASIS = "chromas_gg_7d_price"
MARKETPLACE = "chromas.gg"


def _name(value: Any) -> str:
    result = " ".join(str(value or "").split())
    if not result:
        raise ValueError("item name is required")
    return result


def _key(value: Any) -> str:
    return _name(value).casefold()


def _decimal(value: Any, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite decimal") from None
    if not result.is_finite():
        raise ValueError(f"{label} must be a finite decimal")
    return result


def _utc(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{label} is invalid") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{label} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _quantity(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("quantity must be a positive integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError("quantity must be a positive integer") from None
    if parsed <= 0 or str(parsed) != str(value).strip():
        raise ValueError("quantity must be a positive integer")
    return parsed


def build_price_index(
    snapshot: Mapping[str, Any],
    *,
    now: datetime | None = None,
    max_age_seconds: int = 40 * 60,
    min_sales_7d: int = 3,
) -> dict[str, dict[str, Any]]:
    """Return only fresh, verified Chroma.gg 7d rows; fail closed on bad snapshots."""
    if not isinstance(snapshot, Mapping):
        raise ValueError("price snapshot must be an object")
    if snapshot.get("price_basis") != PRICE_BASIS:
        raise ValueError("snapshot is not based on Chroma.gg 7d prices")
    if snapshot.get("catalog_complete") is not True:
        raise ValueError("price catalogue is incomplete")
    captured = _utc(snapshot.get("fetched_at_utc"), "snapshot timestamp")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must include a timezone")
    age = (current.astimezone(timezone.utc) - captured).total_seconds()
    if age < 0 or age > max_age_seconds:
        raise ValueError("price snapshot is stale or from the future")
    if not isinstance(snapshot.get("items"), list):
        raise ValueError("snapshot items must be a list")

    index: dict[str, dict[str, Any]] = {}
    for row in snapshot["items"]:
        if not isinstance(row, Mapping):
            continue
        name = _name(row.get("name"))
        key = _key(name)
        if key in index:
            raise ValueError(f"duplicate item in price snapshot: {name}")
        if row.get("status") != "verified":
            continue
        if row.get("selected_marketplace") != MARKETPLACE:
            continue
        if row.get("price_window_days") != 7:
            continue
        try:
            sales = _quantity(row.get("selected_marketplace_sold_7d"))
            price = _decimal(row.get("cash_price_usd"), "cash price")
        except ValueError:
            continue
        if sales < min_sales_7d or price <= 0:
            continue
        checked_value = row.get("last_checked_at_utc") or snapshot.get("fetched_at_utc")
        checked = _utc(checked_value, f"{name} verification timestamp")
        item_age = (current.astimezone(timezone.utc) - checked).total_seconds()
        if item_age < 0 or item_age > max_age_seconds:
            continue
        index[key] = {
            "name": name,
            "cash_price_usd": price,
            "sold_7d": sales,
            "verified_at_utc": checked.isoformat().replace("+00:00", "Z"),
        }
    return index


def _side_value(
    side: Sequence[Mapping[str, Any]],
    price_index: Mapping[str, Mapping[str, Any]],
    side_name: str,
) -> tuple[Decimal, list[dict[str, Any]], list[str], int]:
    total = Decimal("0")
    lines: list[dict[str, Any]] = []
    missing: list[str] = []
    sales_total = 0
    seen: set[str] = set()
    for entry in side:
        if not isinstance(entry, Mapping):
            raise ValueError(f"{side_name} entries must be objects")
        name = _name(entry.get("name"))
        key = _key(name)
        quantity = _quantity(entry.get("quantity", 1))
        if key in seen:
            raise ValueError(f"duplicate {side_name} item: {name}; combine quantities")
        seen.add(key)
        price = price_index.get(key)
        if price is None:
            missing.append(name)
            continue
        subtotal = price["cash_price_usd"] * quantity
        total += subtotal
        sales_total += int(price["sold_7d"])
        lines.append({
            "name": price["name"],
            "quantity": quantity,
            "unit_net_7d_usd": str(price["cash_price_usd"]),
            "total_net_7d_usd": str(subtotal.quantize(Decimal("0.01"))),
            "sold_7d": int(price["sold_7d"]),
        })
    return total, lines, missing, sales_total


def evaluate_trade(
    give: Sequence[Mapping[str, Any]],
    receive: Sequence[Mapping[str, Any]],
    snapshot: Mapping[str, Any],
    *,
    now: datetime | None = None,
    max_age_seconds: int = 40 * 60,
    min_sales_7d: int = 3,
) -> dict[str, Any]:
    """Compare sides in Chroma.gg 7d seller proceeds; never treat Supreme as cash."""
    if not give or not receive:
        raise ValueError("both give and receive sides must contain at least one item")
    prices = build_price_index(
        snapshot, now=now, max_age_seconds=max_age_seconds,
        min_sales_7d=min_sales_7d,
    )
    give_total, give_lines, give_missing, give_sales = _side_value(give, prices, "give")
    receive_total, receive_lines, receive_missing, receive_sales = _side_value(
        receive, prices, "receive"
    )
    missing = sorted(set(give_missing + receive_missing), key=str.casefold)
    complete = not missing
    delta = receive_total - give_total
    percentage = (delta / give_total * Decimal("100")) if give_total > 0 else None
    if not complete:
        recommendation = "insufficient_data"
    elif delta > 0:
        recommendation = "positive_cash_spread"
    elif delta < 0:
        recommendation = "negative_cash_spread"
    else:
        recommendation = "cash_neutral"
    return {
        "status": "complete" if complete else "incomplete",
        "price_basis": PRICE_BASIS,
        "currency": "USD",
        "give": give_lines,
        "receive": receive_lines,
        "give_net_7d_usd": str(give_total.quantize(Decimal("0.01"))),
        "receive_net_7d_usd": str(receive_total.quantize(Decimal("0.01"))),
        "cash_delta_usd": str(delta.quantize(Decimal("0.01"))) if complete else None,
        "cash_delta_percent": (
            str(percentage.quantize(Decimal("0.01"))) if complete and percentage is not None else None
        ),
        "give_sales_7d_sum": give_sales,
        "receive_sales_7d_sum": receive_sales,
        "missing_or_ineligible_items": missing,
        "recommendation": recommendation,
        "warning": (
            "Historical 7-day seller proceeds are not live buyer quotes or guaranteed sale prices."
        ),
    }
