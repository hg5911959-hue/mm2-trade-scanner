"""Small, auditable inventory ledger for MM2 trading."""
from __future__ import annotations

import copy
import json
import os
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = 1


def _name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("item name must be a string")
    result = " ".join(value.split())
    if not result:
        raise ValueError("item name is required")
    return result


def _key(value: Any) -> str:
    return _name(value).casefold()


def _money(value: Any, label: str, *, allow_negative: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite amount") from None
    if not result.is_finite() or (result < 0 and not allow_negative):
        raise ValueError(f"{label} must be a finite non-negative amount")
    try:
        return result.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"{label} is outside the supported monetary precision") from None


def _weight(value: Any, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite positive weight") from None
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{label} must be a finite positive weight")
    return result


def _quantity(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("quantity must be a positive integer")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError("quantity must be a positive integer") from None
    if result <= 0 or str(result) != str(value).strip():
        raise ValueError("quantity must be a positive integer")
    return result


def _timestamp(value: str | None = None) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise ValueError("timestamp must be ISO-8601") from None
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_portfolio(*, created_at_utc: str | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "currency": "USD",
        "created_at_utc": _timestamp(created_at_utc),
        "updated_at_utc": _timestamp(created_at_utc),
        "positions": {},
        "ledger": [],
        "realized_profit_usd": "0.00",
    }


def _validated(portfolio: Mapping[str, Any]) -> dict[str, Any]:
    if (
        not isinstance(portfolio, Mapping)
        or type(portfolio.get("schema_version")) is not int
        or portfolio.get("schema_version") != SCHEMA_VERSION
    ):
        raise ValueError("unsupported portfolio schema")
    if portfolio.get("currency") != "USD":
        raise ValueError("portfolio currency must be USD")
    positions = portfolio.get("positions")
    ledger = portfolio.get("ledger")
    if not isinstance(positions, Mapping) or not isinstance(ledger, list):
        raise ValueError("invalid portfolio structure")
    result = copy.deepcopy(dict(portfolio))
    for timestamp_field in ("created_at_utc", "updated_at_utc"):
        timestamp = result.get(timestamp_field)
        if not isinstance(timestamp, str) or not timestamp.strip():
            raise ValueError(f"portfolio {timestamp_field} is missing")
        result[timestamp_field] = _timestamp(timestamp)
    for key, position in result["positions"].items():
        if (
            not isinstance(key, str)
            or not isinstance(position, dict)
            or _key(position.get("name")) != key
        ):
            raise ValueError("invalid portfolio position identity")
        position["name"] = _name(position["name"])
        position["quantity"] = _quantity(position.get("quantity"))
        position["cost_basis_usd"] = str(_money(position.get("cost_basis_usd"), "cost basis"))

    realized_from_sales = Decimal("0")
    for index, raw_entry in enumerate(result["ledger"]):
        if not isinstance(raw_entry, Mapping):
            raise ValueError("invalid portfolio ledger entry")
        entry = dict(raw_entry)
        kind = entry.get("type")
        if not isinstance(kind, str) or kind not in {"purchase", "trade", "sale"}:
            raise ValueError("invalid portfolio ledger entry")
        occurred_at = entry.get("occurred_at_utc")
        if not isinstance(occurred_at, str) or not occurred_at.strip():
            raise ValueError("portfolio ledger timestamp is missing")
        entry["occurred_at_utc"] = _timestamp(occurred_at)

        if kind == "purchase":
            entry["item"] = _name(entry.get("item"))
            entry["quantity"] = _quantity(entry.get("quantity"))
            cash = _money(entry.get("cash_usd"), "purchase cost")
            if cash <= 0:
                raise ValueError("ledger purchase cost must be greater than zero")
            entry["cash_usd"] = str(cash)
        elif kind == "sale":
            entry["item"] = _name(entry.get("item"))
            entry["quantity"] = _quantity(entry.get("quantity"))
            proceeds = _money(entry.get("net_proceeds_usd"), "net proceeds")
            released = _money(entry.get("cost_basis_released_usd"), "released cost basis")
            profit = _money(
                entry.get("realized_profit_usd"), "realized profit", allow_negative=True
            )
            if profit != proceeds - released:
                raise ValueError("ledger sale profit does not reconcile with proceeds and cost basis")
            entry["net_proceeds_usd"] = str(proceeds)
            entry["cost_basis_released_usd"] = str(released)
            entry["realized_profit_usd"] = str(profit)
            realized_from_sales += profit
        else:
            give = entry.get("give")
            receive = entry.get("receive")
            if not isinstance(give, list) or not give or not isinstance(receive, list) or not receive:
                raise ValueError("ledger trade must contain give and receive entries")
            normalized_give = []
            normalized_receive = []
            released_total = Decimal("0")
            allocated_total = Decimal("0")
            for row in give:
                if not isinstance(row, Mapping):
                    raise ValueError("invalid ledger trade give entry")
                basis = _money(row.get("cost_basis_released_usd"), "released cost basis")
                released_total += basis
                normalized_give.append({
                    "name": _name(row.get("name")),
                    "quantity": _quantity(row.get("quantity")),
                    "cost_basis_released_usd": str(basis),
                })
            for row in receive:
                if not isinstance(row, Mapping):
                    raise ValueError("invalid ledger trade receive entry")
                basis = _money(row.get("cost_basis_allocated_usd"), "allocated cost basis")
                allocated_total += basis
                normalized_receive.append({
                    "name": _name(row.get("name")),
                    "quantity": _quantity(row.get("quantity")),
                    "cost_basis_allocated_usd": str(basis),
                })
            transferred = _money(
                entry.get("cost_basis_transferred_usd"), "transferred cost basis"
            )
            if released_total != transferred or allocated_total != transferred:
                raise ValueError("ledger trade cost-basis allocations do not reconcile")
            entry["give"] = normalized_give
            entry["receive"] = normalized_receive
            entry["cost_basis_transferred_usd"] = str(transferred)
        result["ledger"][index] = entry

    result["realized_profit_usd"] = str(
        _money(result.get("realized_profit_usd", "0"), "realized profit", allow_negative=True)
    )
    if _money(result["realized_profit_usd"], "realized profit", allow_negative=True) != realized_from_sales:
        raise ValueError("portfolio realized profit does not reconcile with sale ledger")
    return result


def _position(portfolio: dict[str, Any], name: str) -> dict[str, Any]:
    key = _key(name)
    return portfolio["positions"].setdefault(
        key, {"name": _name(name), "quantity": 0, "cost_basis_usd": "0.00"}
    )


def record_purchase(
    portfolio: Mapping[str, Any],
    item_name: str,
    quantity: int,
    total_cost_usd: Any,
    *,
    occurred_at_utc: str | None = None,
) -> dict[str, Any]:
    result = _validated(portfolio)
    name = _name(item_name)
    qty = _quantity(quantity)
    cost = _money(total_cost_usd, "purchase cost")
    if cost <= 0:
        raise ValueError("purchase cost must be greater than zero")
    position = _position(result, name)
    position["quantity"] += qty
    position["cost_basis_usd"] = str(
        (_money(position["cost_basis_usd"], "existing cost basis") + cost).quantize(Decimal("0.01"))
    )
    stamp = _timestamp(occurred_at_utc)
    result["ledger"].append({
        "type": "purchase", "item": name, "quantity": qty,
        "cash_usd": str(cost), "occurred_at_utc": stamp,
    })
    result["updated_at_utc"] = stamp
    return result


def record_trade(
    portfolio: Mapping[str, Any],
    give: Sequence[Mapping[str, Any]],
    receive: Sequence[Mapping[str, Any]],
    allocation_weights: Mapping[str, Any],
    *,
    occurred_at_utc: str | None = None,
) -> dict[str, Any]:
    """Transfer cost basis to received items using explicit positive value weights."""
    result = _validated(portfolio)
    if (
        not isinstance(give, Sequence) or isinstance(give, (str, bytes))
        or not isinstance(receive, Sequence) or isinstance(receive, (str, bytes))
        or not give or not receive
    ):
        raise ValueError("trade must contain give and receive items")
    if not isinstance(allocation_weights, Mapping):
        raise ValueError("allocation weights must be a mapping")
    outgoing: list[tuple[str, str, int, Decimal]] = []
    total_basis = Decimal("0")
    seen_give: set[str] = set()
    for entry in give:
        if not isinstance(entry, Mapping):
            raise ValueError("trade give entries must be objects")
        name = _name(entry.get("name"))
        key = _key(name)
        qty = _quantity(entry.get("quantity", 1))
        if key in seen_give:
            raise ValueError("duplicate outgoing item; combine quantities")
        seen_give.add(key)
        position = result["positions"].get(key)
        if position is None or position["quantity"] < qty:
            raise ValueError(f"insufficient inventory: {name}")
        basis = _money(position["cost_basis_usd"], "cost basis")
        removed_basis = (basis * Decimal(qty) / Decimal(position["quantity"])).quantize(Decimal("0.01"))
        outgoing.append((key, name, qty, removed_basis))
        total_basis += removed_basis

    incoming: list[tuple[str, str, int, Decimal]] = []
    seen_receive: set[str] = set()
    total_weight = Decimal("0")
    for entry in receive:
        if not isinstance(entry, Mapping):
            raise ValueError("trade receive entries must be objects")
        name = _name(entry.get("name"))
        key = _key(name)
        qty = _quantity(entry.get("quantity", 1))
        if key in seen_receive:
            raise ValueError("duplicate incoming item; combine quantities")
        seen_receive.add(key)
        weight = _weight(allocation_weights.get(name), f"allocation weight for {name}")
        incoming.append((name, key, qty, weight))
        total_weight += weight
    if set(allocation_weights) != {entry[0] for entry in incoming}:
        raise ValueError("allocation weights must match incoming item names exactly")

    stamp = _timestamp(occurred_at_utc)
    for key, _given_name, qty, removed_basis in outgoing:
        position = result["positions"][key]
        remaining_qty = position["quantity"] - qty
        remaining_basis = _money(position["cost_basis_usd"], "cost basis") - removed_basis
        if remaining_qty:
            position["quantity"] = remaining_qty
            position["cost_basis_usd"] = str(remaining_basis.quantize(Decimal("0.01")))
        else:
            del result["positions"][key]

    allocated = Decimal("0")
    cumulative_weight = Decimal("0")
    incoming_allocations: list[dict[str, Any]] = []
    for index, (name, key, qty, weight) in enumerate(incoming):
        if index == len(incoming) - 1:
            basis = total_basis - allocated
        else:
            cumulative_weight += weight
            target_allocated = (
                total_basis * cumulative_weight / total_weight
            ).quantize(Decimal("0.01"))
            basis = target_allocated - allocated
            allocated = target_allocated
        incoming_allocations.append({
            "name": name,
            "quantity": qty,
            "cost_basis_allocated_usd": str(basis.quantize(Decimal("0.01"))),
        })
        position = _position(result, name)
        position["quantity"] += qty
        position["cost_basis_usd"] = str(
            (_money(position["cost_basis_usd"], "existing cost basis") + basis).quantize(Decimal("0.01"))
        )
    result["ledger"].append({
        "type": "trade",
        "give": [
            {
                "name": name,
                "quantity": qty,
                "cost_basis_released_usd": str(basis.quantize(Decimal("0.01"))),
            }
            for _, name, qty, basis in outgoing
        ],
        "receive": incoming_allocations,
        "cost_basis_transferred_usd": str(total_basis.quantize(Decimal("0.01"))),
        "occurred_at_utc": stamp,
    })
    result["updated_at_utc"] = stamp
    return result


def record_sale(
    portfolio: Mapping[str, Any],
    item_name: str,
    quantity: int,
    net_proceeds_usd: Any,
    *,
    occurred_at_utc: str | None = None,
) -> dict[str, Any]:
    result = _validated(portfolio)
    name = _name(item_name)
    key = _key(name)
    qty = _quantity(quantity)
    proceeds = _money(net_proceeds_usd, "net proceeds")
    position = result["positions"].get(key)
    if position is None or position["quantity"] < qty:
        raise ValueError(f"insufficient inventory: {name}")
    current_qty = position["quantity"]
    basis = _money(position["cost_basis_usd"], "cost basis")
    sold_basis = (basis * Decimal(qty) / Decimal(current_qty)).quantize(Decimal("0.01"))
    profit = proceeds - sold_basis
    remaining_qty = current_qty - qty
    if remaining_qty:
        position["quantity"] = remaining_qty
        position["cost_basis_usd"] = str((basis - sold_basis).quantize(Decimal("0.01")))
    else:
        del result["positions"][key]
    realized = _money(result.get("realized_profit_usd", "0"), "realized profit", allow_negative=True) + profit
    result["realized_profit_usd"] = str(realized.quantize(Decimal("0.01")))
    stamp = _timestamp(occurred_at_utc)
    result["ledger"].append({
        "type": "sale", "item": name, "quantity": qty,
        "net_proceeds_usd": str(proceeds),
        "cost_basis_released_usd": str(sold_basis),
        "realized_profit_usd": str(profit.quantize(Decimal("0.01"))),
        "occurred_at_utc": stamp,
    })
    result["updated_at_utc"] = stamp
    return result


def summarize_portfolio(portfolio: Mapping[str, Any]) -> dict[str, Any]:
    result = _validated(portfolio)
    cost_basis = sum(
        (_money(row["cost_basis_usd"], "cost basis") for row in result["positions"].values()),
        Decimal("0"),
    )
    return {
        "position_count": len(result["positions"]),
        "total_quantity": sum(row["quantity"] for row in result["positions"].values()),
        "open_cost_basis_usd": str(cost_basis.quantize(Decimal("0.01"))),
        "realized_profit_usd": result["realized_profit_usd"],
        "ledger_entries": len(result["ledger"]),
    }


def save_portfolio(portfolio: Mapping[str, Any], path: str | Path) -> None:
    result = _validated(portfolio)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load_portfolio(path: str | Path) -> dict[str, Any]:
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("portfolio file is missing or invalid") from exc
    return _validated(data)
