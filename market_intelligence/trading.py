"""Deterministic trade evaluation using verified Chroma.gg 7-day seller proceeds."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Mapping, Sequence

PRICE_BASIS = "chromas_gg_7d_price"
MARKETPLACE = "chromas.gg"
EXPECTED_CATALOG_COUNT = 222
_ALLOWED_CATEGORIES = {"Ancient", "Godly", "Chroma", "Legendary", "Rare", "Uncommon", "Common", "Unique", "Classic"}
_SLUG_RE = re.compile(r"[a-z0-9-]{1,100}$")


def _name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("item name must be a string")
    result = " ".join(value.split())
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
    if type(max_age_seconds) is not int or max_age_seconds <= 0:
        raise ValueError("max_age_seconds must be a positive integer")
    if type(min_sales_7d) is not int or min_sales_7d <= 0:
        raise ValueError("min_sales_7d must be a positive integer")
    if snapshot.get("price_basis") != PRICE_BASIS:
        raise ValueError("snapshot is not based on Chroma.gg 7d prices")
    if snapshot.get("catalog_complete") is not True:
        raise ValueError("price catalogue is incomplete")
    expected_count = snapshot.get("catalog_expected_count")
    if type(expected_count) is not int or expected_count != EXPECTED_CATALOG_COUNT:
        raise ValueError("price catalogue does not declare the exact 222-item universe")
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
    seen_names: set[str] = set()
    seen_slugs: set[str] = set()
    seen_bloxswaps_slugs: set[str] = set()
    for row in snapshot["items"]:
        if not isinstance(row, Mapping):
            raise ValueError("price catalogue contains a non-object item row")
        name = _name(row.get("name"))
        key = _key(name)
        if key in seen_names:
            raise ValueError(f"duplicate item in price snapshot: {name}")
        seen_names.add(key)
        slug = row.get("robase_slug")
        if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
            raise ValueError(f"invalid ROBASE source slug: {name}")
        if slug in seen_slugs:
            raise ValueError(f"duplicate ROBASE source slug: {name}")
        seen_slugs.add(slug)
        bloxswaps_slug = row.get("bloxswaps_slug")
        if not isinstance(bloxswaps_slug, str) or not _SLUG_RE.fullmatch(bloxswaps_slug):
            raise ValueError(f"missing or invalid BloxSwaps weapon identity: {name}")
        if bloxswaps_slug in seen_bloxswaps_slugs:
            raise ValueError(f"duplicate BloxSwaps weapon identity: {name}")
        seen_bloxswaps_slugs.add(bloxswaps_slug)
        category = row.get("robase_category")
        if category not in _ALLOWED_CATEGORIES:
            raise ValueError(f"invalid ROBASE weapon category: {name}")
        if row.get("source") != f"https://robase.gg/item/{slug}":
            raise ValueError(f"ROBASE source identity mismatch: {name}")
        if row.get("price_basis") != PRICE_BASIS:
            raise ValueError(f"item has an invalid Chroma.gg 7d price basis: {name}")
        if row.get("status") != "verified":
            raise ValueError(f"price catalogue contains an unverified item row: {name}")
        if row.get("price_window_days") != 7:
            raise ValueError(f"invalid Chroma.gg 7d sample window: {name}")
        market_rows = row.get("marketplace_prices")
        if not isinstance(market_rows, Mapping) or set(market_rows) != {MARKETPLACE}:
            raise ValueError(f"invalid marketplace breakdown: {name}")
        market_row = market_rows[MARKETPLACE]
        if not isinstance(market_row, Mapping) or market_row.get("marketplace") != MARKETPLACE:
            raise ValueError(f"invalid Chroma.gg marketplace identity: {name}")
        raw_sales = market_row.get("sold_7d")
        if type(raw_sales) is not int or raw_sales < 0:
            raise ValueError(f"invalid Chroma.gg 7d sales count: {name}")
        checked_value = row.get("last_checked_at_utc") or snapshot.get("fetched_at_utc")
        checked = _utc(checked_value, f"{name} verification timestamp")
        item_age = (current.astimezone(timezone.utc) - checked).total_seconds()
        if item_age < 0 or item_age > max_age_seconds:
            continue
        raw_market_price = market_row.get("price_usd")
        selected_market = row.get("selected_marketplace")
        if selected_market is None:
            selected_sales = row.get("selected_marketplace_sold_7d")
            if (
                type(selected_sales) is not int
                or selected_sales != raw_sales
                or raw_sales != 0
                or raw_market_price is not None
                or row.get("cash_price_usd") is not None
            ):
                raise ValueError(f"unselected Chroma.gg price has inconsistent sales or price: {name}")
            continue
        if selected_market != MARKETPLACE:
            raise ValueError(f"non-Chroma marketplace selected for cash pricing: {name}")
        if row.get("selected_marketplace_sold_7d") != raw_sales:
            raise ValueError(f"selected Chroma.gg sales count mismatch: {name}")
        try:
            sales = _quantity(row.get("selected_marketplace_sold_7d"))
            price = _decimal(row.get("cash_price_usd"), "cash price")
            market_price = _decimal(raw_market_price, "Chroma.gg market price")
        except ValueError:
            raise ValueError(f"invalid selected Chroma.gg price: {name}") from None
        if price != market_price:
            raise ValueError(f"selected price does not match Chroma.gg 7d breakdown: {name}")
        if price <= 0:
            raise ValueError(f"selected Chroma.gg price must be positive: {name}")
        if sales < min_sales_7d:
            continue
        index[key] = {
            "name": name,
            "cash_price_usd": price,
            "sold_7d": sales,
            "verified_at_utc": checked.isoformat().replace("+00:00", "Z"),
        }
    if len(snapshot["items"]) != expected_count:
        raise ValueError("price catalogue row count does not match the exact 222-item universe")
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
    if (
        not isinstance(give, Sequence) or isinstance(give, (str, bytes))
        or not isinstance(receive, Sequence) or isinstance(receive, (str, bytes))
        or not give or not receive
    ):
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


def value_portfolio(
    portfolio: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    *,
    now: datetime | None = None,
    max_age_seconds: int = 40 * 60,
    min_sales_7d: int = 3,
) -> dict[str, Any]:
    """Mark inventory to verified Chroma.gg 7d seller proceeds, never asking prices."""
    if (
        not isinstance(portfolio, Mapping)
        or type(portfolio.get("schema_version")) is not int
        or portfolio.get("schema_version") != 1
    ):
        raise ValueError("unsupported portfolio schema")
    if portfolio.get("currency", "USD") != "USD":
        raise ValueError("portfolio currency must be USD")
    positions = portfolio.get("positions")
    if not isinstance(positions, Mapping):
        raise ValueError("portfolio positions must be an object")
    prices = build_price_index(
        snapshot, now=now, max_age_seconds=max_age_seconds,
        min_sales_7d=min_sales_7d,
    )
    cost_basis = Decimal("0")
    market_value = Decimal("0")
    sales_total = 0
    missing: list[str] = []
    lines: list[dict[str, Any]] = []
    for key, position in positions.items():
        if not isinstance(key, str):
            raise ValueError("portfolio position key must be a string")
        if not isinstance(position, Mapping):
            raise ValueError("portfolio position must be an object")
        name = _name(position.get("name"))
        if _key(name) != key:
            raise ValueError("portfolio position identity does not match its key")
        quantity = _quantity(position.get("quantity"))
        basis = _decimal(position.get("cost_basis_usd"), "cost basis")
        if basis < 0:
            raise ValueError("cost basis must be non-negative")
        cost_basis += basis
        price = prices.get(key)
        if price is None:
            missing.append(name)
            lines.append({
                "name": name, "quantity": quantity,
                "cost_basis_usd": str(basis.quantize(Decimal("0.01"))),
                "market_value_net_7d_usd": None,
                "unrealized_profit_usd": None,
                "sold_7d": None,
            })
            continue
        item_value = price["cash_price_usd"] * quantity
        market_value += item_value
        sales_total += int(price["sold_7d"])
        lines.append({
            "name": name,
            "quantity": quantity,
            "cost_basis_usd": str(basis.quantize(Decimal("0.01"))),
            "market_value_net_7d_usd": str(item_value.quantize(Decimal("0.01"))),
            "unrealized_profit_usd": str((item_value - basis).quantize(Decimal("0.01"))),
            "sold_7d": int(price["sold_7d"]),
        })
    complete = not missing
    unrealized = market_value - cost_basis
    return {
        "status": "complete" if complete else "incomplete",
        "price_basis": PRICE_BASIS,
        "position_count": len(positions),
        "cost_basis_usd": str(cost_basis.quantize(Decimal("0.01"))),
        "market_value_net_7d_usd": (
            str(market_value.quantize(Decimal("0.01"))) if complete else None
        ),
        "unrealized_profit_usd": (
            str(unrealized.quantize(Decimal("0.01"))) if complete else None
        ),
        "sold_7d_sum": sales_total if complete else None,
        "missing_or_ineligible_items": sorted(missing, key=str.casefold),
        "positions": lines,
        "warning": (
            "Historical seller proceeds are estimates, not live bids or guaranteed liquidation values."
        ),
    }
