"""Bounded greedy multi-stage downgrade planner using Chroma.gg 7-day proceeds.

This is a read-only planning utility. It simulates cost-basis transfers in memory
and never submits trades or changes the production scanner's alert policy.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from market_intelligence.portfolio import record_trade, summarize_portfolio
from market_intelligence.trading import (
    PRICE_BASIS,
    build_price_index,
    evaluate_trade,
    value_portfolio,
)

MAX_PLANNER_OFFERS = 2_000
# Every stage consumes a distinct offer; the offer cap is the natural stage bound.
MAX_PLANNER_STAGES = MAX_PLANNER_OFFERS


def _decimal(value: Any, label: str, *, allow_zero: bool = True) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite decimal") from None
    if not result.is_finite() or (result < 0 if allow_zero else result <= 0):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{label} must be finite and {qualifier}")
    return result


def _signed_decimal(value: Any, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a finite decimal") from None
    if not result.is_finite():
        raise ValueError(f"{label} must be a finite decimal")
    return result


def _name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("offer item name is required")
    return " ".join(value.split())


def _quantity(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("offer quantity must be a positive integer")
    try:
        quantity = int(value)
    except (TypeError, ValueError):
        raise ValueError("offer quantity must be a positive integer") from None
    if quantity <= 0 or str(quantity) != str(value).strip():
        raise ValueError("offer quantity must be a positive integer")
    return quantity


def _utc_now(value: datetime | None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if not isinstance(current, datetime) or current.tzinfo is None:
        raise ValueError("now must be a timezone-aware datetime")
    return current.astimezone(timezone.utc)


def _offer_sides(offer: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    give = offer.get("give")
    receive = offer.get("receive")
    if (
        not isinstance(give, Sequence) or isinstance(give, (str, bytes))
        or not isinstance(receive, Sequence) or isinstance(receive, (str, bytes))
        or not give or not receive
    ):
        raise ValueError("offer must contain non-empty give and receive sides")
    normalized = []
    for side in (give, receive):
        rows = []
        for entry in side:
            if not isinstance(entry, Mapping):
                raise ValueError("offer side entries must be objects")
            rows.append({
                "name": _name(entry.get("name")),
                "quantity": _quantity(entry.get("quantity", 1)),
            })
        normalized.append(rows)
    return normalized[0], normalized[1]


def _offer_id(offer: Mapping[str, Any], give: Sequence[Mapping[str, Any]], receive: Sequence[Mapping[str, Any]]) -> str:
    supplied = offer.get("id") or offer.get("ad_id") or offer.get("listing_id")
    if supplied is not None and str(supplied).strip():
        return str(supplied).strip()
    payload = json.dumps(
        {
            "give": sorted((row["name"].casefold(), row["quantity"]) for row in give),
            "receive": sorted((row["name"].casefold(), row["quantity"]) for row in receive),
            "owner": str(offer.get("owner") or ""),
            "url": str(offer.get("url") or offer.get("discussion_url") or ""),
            "created_at_utc": str(offer.get("created_at_utc") or ""),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return "fingerprint:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _age_seconds(offer: Mapping[str, Any], now: datetime) -> int:
    age = offer.get("age_seconds")
    if type(age) is int and age >= 0:
        return age
    created = offer.get("created_at_utc")
    if isinstance(created, str) and created.strip():
        try:
            parsed = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return max(0, int((now - parsed.astimezone(timezone.utc)).total_seconds()))
        except ValueError:
            pass
    return 2**31 - 1


def _inventory_signature(portfolio: Mapping[str, Any]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(
        (key, int(position["quantity"]))
        for key, position in portfolio["positions"].items()
    ))


def _has_inventory(
    portfolio: Mapping[str, Any],
    give: Sequence[Mapping[str, Any]],
) -> bool:
    positions = portfolio["positions"]
    for entry in give:
        key = entry["name"].casefold()
        position = positions.get(key)
        if position is None or int(position["quantity"]) < entry["quantity"]:
            return False
    return True


def _allocation_weights(evaluation: Mapping[str, Any]) -> dict[str, str]:
    weights = {
        row["name"]: row["total_net_7d_usd"]
        for row in evaluation["receive"]
    }
    if not weights or any(_decimal(value, "incoming allocation weight", allow_zero=False) <= 0
                          for value in weights.values()):
        raise ValueError("incoming Chroma.gg allocation weights are unavailable")
    return weights


def plan_downgrade_chain(
    portfolio: Mapping[str, Any],
    offers: Sequence[Mapping[str, Any]],
    snapshot: Mapping[str, Any],
    *,
    now: datetime | None = None,
    min_cash_delta_usd: Any = "2.00",
    min_liquidity_ratio: Any = "0.50",
    max_stages: int = MAX_PLANNER_STAGES,
    max_age_seconds: int = 40 * 60,
    min_sales_7d: int = 3,
) -> dict[str, Any]:
    """Greedily chain profitable, liquid offers until no improvement remains.

    Ranking favours cash spread first, then Chroma.gg 7-day sales liquidity,
    then newer listings. Every accepted stage transfers the existing portfolio
    cost basis to the received items. The planner can use every supplied offer, up to the 2,000-offer safety bound.
    """
    current_time = _utc_now(now)
    minimum_delta = _decimal(min_cash_delta_usd, "minimum cash delta", allow_zero=False)
    liquidity_floor = _decimal(min_liquidity_ratio, "minimum liquidity ratio")
    if liquidity_floor > 1:
        raise ValueError("minimum liquidity ratio must be between zero and one")
    if type(max_stages) is not int or not 1 <= max_stages <= MAX_PLANNER_STAGES:
        raise ValueError(f"max_stages must be between 1 and {MAX_PLANNER_STAGES}")
    if not isinstance(offers, Sequence) or isinstance(offers, (str, bytes)):
        raise ValueError("offers must be a sequence")
    if len(offers) > MAX_PLANNER_OFFERS:
        raise ValueError(f"offers exceed the safe planner limit of {MAX_PLANNER_OFFERS}")

    summarize_portfolio(portfolio)  # Full ledger and cost-basis validation.
    build_price_index(
        snapshot,
        now=current_time,
        max_age_seconds=max_age_seconds,
        min_sales_7d=min_sales_7d,
    )
    starting_value = value_portfolio(
        portfolio, snapshot, now=current_time,
        max_age_seconds=max_age_seconds, min_sales_7d=min_sales_7d,
    )
    if starting_value["status"] != "complete":
        raise ValueError(
            "starting portfolio contains items without fresh, eligible Chroma.gg 7-day prices"
        )

    current = json.loads(json.dumps(portfolio))
    current_value = _decimal(starting_value["market_value_net_7d_usd"], "starting market value")
    starting_cost_basis = _decimal(starting_value["cost_basis_usd"], "starting cost basis")
    seen_states = {_inventory_signature(current)}
    used_offer_ids: set[str] = set()
    stages: list[dict[str, Any]] = []
    skipped = {
        "invalid_offer": 0,
        "cash_add": 0,
        "additions_or_offers": 0,
        "duplicate_offer": 0,
        "not_owned": 0,
        "incomplete_prices": 0,
        "below_minimum_profit": 0,
        "low_liquidity": 0,
        "cycle": 0,
    }
    considered = 0
    stop_reason = "no_improving_offer"

    for stage_number in range(1, max_stages + 1):
        candidates: list[dict[str, Any]] = []
        stage_ids: set[str] = set()
        for raw_offer in offers:
            considered += 1
            if not isinstance(raw_offer, Mapping):
                skipped["invalid_offer"] += 1
                continue
            if (
                raw_offer.get("contains_additions")
                or raw_offer.get("has_additions")
                or raw_offer.get("contains_offers")
                or raw_offer.get("has_offers")
            ):
                skipped["additions_or_offers"] += 1
                continue
            try:
                cash_add = _decimal(
                    raw_offer.get("cash_add_usd", raw_offer.get("cash_add", "0")),
                    "cash add",
                )
                if cash_add != 0:
                    skipped["cash_add"] += 1
                    continue
                give, receive = _offer_sides(raw_offer)
                identifier = _offer_id(raw_offer, give, receive)
            except ValueError:
                skipped["invalid_offer"] += 1
                continue
            if identifier in used_offer_ids or identifier in stage_ids:
                skipped["duplicate_offer"] += 1
                continue
            stage_ids.add(identifier)
            if not _has_inventory(current, give):
                skipped["not_owned"] += 1
                continue
            try:
                evaluation = evaluate_trade(
                    give, receive, snapshot, now=current_time,
                    max_age_seconds=max_age_seconds, min_sales_7d=min_sales_7d,
                )
            except ValueError:
                skipped["invalid_offer"] += 1
                continue
            if evaluation["status"] != "complete":
                skipped["incomplete_prices"] += 1
                continue
            delta = _signed_decimal(evaluation["cash_delta_usd"], "cash delta")
            if delta < minimum_delta:
                skipped["below_minimum_profit"] += 1
                continue
            give_sales = int(evaluation["give_sales_7d_sum"])
            receive_sales = int(evaluation["receive_sales_7d_sum"])
            liquidity_ratio = Decimal(receive_sales) / Decimal(max(give_sales, 1))
            if liquidity_ratio < liquidity_floor:
                skipped["low_liquidity"] += 1
                continue
            score = delta * (
                Decimal("0.85") + Decimal("0.15") * min(liquidity_ratio, Decimal("1"))
            )
            candidates.append({
                "offer_id": identifier,
                "offer": raw_offer,
                "give": give,
                "receive": receive,
                "evaluation": evaluation,
                "cash_delta": delta,
                "liquidity_ratio": liquidity_ratio,
                "score": score,
                "age_seconds": _age_seconds(raw_offer, current_time),
            })

        candidates.sort(key=lambda row: (
            -row["score"], -row["cash_delta"], -row["liquidity_ratio"],
            row["age_seconds"], row["offer_id"],
        ))
        accepted = None
        for candidate in candidates:
            try:
                next_portfolio = record_trade(
                    current,
                    candidate["give"],
                    candidate["receive"],
                    _allocation_weights(candidate["evaluation"]),
                    occurred_at_utc=current_time.isoformat().replace("+00:00", "Z"),
                )
            except ValueError:
                skipped["invalid_offer"] += 1
                continue
            signature = _inventory_signature(next_portfolio)
            if signature in seen_states:
                skipped["cycle"] += 1
                continue
            next_value = value_portfolio(
                next_portfolio, snapshot, now=current_time,
                max_age_seconds=max_age_seconds, min_sales_7d=min_sales_7d,
            )
            if next_value["status"] != "complete":
                skipped["incomplete_prices"] += 1
                continue
            next_market_value = _decimal(
                next_value["market_value_net_7d_usd"], "next market value"
            )
            observed_delta = next_market_value - current_value
            if observed_delta != candidate["cash_delta"]:
                raise RuntimeError(
                    "trade valuation and simulated portfolio value do not reconcile"
                )
            accepted = (candidate, next_portfolio, next_value, signature)
            break

        if accepted is None:
            stop_reason = "no_improving_offer"
            break

        candidate, current, after_value, signature = accepted
        used_offer_ids.add(candidate["offer_id"])
        seen_states.add(signature)
        stages.append({
            "stage": stage_number,
            "offer_id": candidate["offer_id"],
            "owner": candidate["offer"].get("owner"),
            "offer_url": (
                candidate["offer"].get("url")
                or candidate["offer"].get("discussion_url")
                or candidate["offer"].get("listing_url")
            ),
            "offer_age_seconds": (
                candidate["age_seconds"] if candidate["age_seconds"] < 2**31 - 1 else None
            ),
            "give": candidate["evaluation"]["give"],
            "receive": candidate["evaluation"]["receive"],
            "give_net_7d_usd": candidate["evaluation"]["give_net_7d_usd"],
            "receive_net_7d_usd": candidate["evaluation"]["receive_net_7d_usd"],
            "cash_delta_usd": str(candidate["cash_delta"].quantize(Decimal("0.01"))),
            "liquidity_ratio": str(candidate["liquidity_ratio"].quantize(Decimal("0.01"))),
            "ranking_score": str(candidate["score"].quantize(Decimal("0.01"))),
            "market_value_after_usd": after_value["market_value_net_7d_usd"],
            "unrealized_profit_after_usd": after_value["unrealized_profit_usd"],
        })
        current_value = _decimal(after_value["market_value_net_7d_usd"], "market value")

    else:
        stop_reason = "max_stages_reached"

    final_value = value_portfolio(
        current, snapshot, now=current_time,
        max_age_seconds=max_age_seconds, min_sales_7d=min_sales_7d,
    )
    total_spread = current_value - _decimal(
        starting_value["market_value_net_7d_usd"], "starting market value"
    )
    return {
        "status": "complete",
        "strategy": "greedy_multi_stage_downgrade",
        "price_basis": PRICE_BASIS,
        "currency": "USD",
        "starting_market_value_net_7d_usd": starting_value["market_value_net_7d_usd"],
        "ending_market_value_net_7d_usd": final_value["market_value_net_7d_usd"],
        "starting_cost_basis_usd": str(starting_cost_basis.quantize(Decimal("0.01"))),
        "ending_unrealized_profit_usd": final_value["unrealized_profit_usd"],
        "total_cash_spread_usd": str(total_spread.quantize(Decimal("0.01"))),
        "stage_count": len(stages),
        "max_stages": max_stages,
        "stop_reason": stop_reason,
        "considered_offer_evaluations": considered,
        "used_offer_ids": sorted(used_offer_ids),
        "skipped_offer_counts": skipped,
        "stages": stages,
        "final_positions": final_value["positions"],
        "simulated_portfolio": current,
        "warning": (
            "Chroma.gg 7-day seller proceeds are historical estimates, not live bids "
            "or guaranteed liquidation values. The plan is a simulation; verify each "
            "offer is still active before trading."
        ),
    }
