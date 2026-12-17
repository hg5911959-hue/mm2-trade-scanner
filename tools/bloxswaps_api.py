"""Structured BloxSwaps trade-post adapter and side classification."""
from __future__ import annotations

import json
from urllib.parse import urlencode


def api_post_is_single_sided(post):
    """True only when all rows are valid and the post has one side only."""
    rows = post.get("tradePostItems") if isinstance(post, dict) else None
    if not isinstance(rows, list) or not rows:
        return False
    roles = set()
    for row in rows:
        if not isinstance(row, dict):
            # Malformed rows must reach the adapter so the post is recorded for retry.
            return False
        role = str(row.get("tradeRole") or "").strip().upper()
        if role not in {"OFFERED", "REQUESTED"}:
            return False
        roles.add(role)
    return roles != {"OFFERED", "REQUESTED"}


def api_trade_post_to_listing(
    post, item_map, *, strict_quantity,
    stable_listing_id, legacy_stable_listing_id, require_item_ids=False,
):
    if not isinstance(post, dict):
        return None
    post_id = str(post.get("id") or "").strip()
    rows = post.get("tradePostItems")
    # A partially understood post must never be valued from only the rows we
    # happened to recognize. Reject malformed rows and unknown roles wholesale.
    if not post_id or not isinstance(rows, list) or not rows:
        return None
    raw_wildcards = post.get("requestedWildcards")
    if raw_wildcards is None:
        requested_wildcards = []
    elif isinstance(raw_wildcards, str):
        requested_wildcards = [raw_wildcards]
    elif isinstance(raw_wildcards, dict):
        requested_wildcards = [raw_wildcards]
    elif isinstance(raw_wildcards, (list, tuple)):
        requested_wildcards = list(raw_wildcards)
    else:
        return None
    for wildcard in requested_wildcards:
        if isinstance(wildcard, str) and wildcard.strip():
            continue
        if isinstance(wildcard, dict) and any(
            isinstance(wildcard.get(field), str) and wildcard[field].strip()
            for field in ("name", "label", "value", "type", "slug")
        ):
            continue
        return None
    user = post.get("user") if isinstance(post.get("user"), dict) else {}
    roblox_id = str(user.get("robloxUserId") or "")
    username = str(user.get("robloxUsername") or roblox_id or "unknown")
    display_name = str(user.get("robloxDisplayName") or username)
    owner_url = f"https://bloxswaps.com/fr/users/{roblox_id}" if roblox_id else ""
    query = urlencode({
        "trade-type": "P2P", "view": "messages", "with": username,
        "id": roblox_id, "name": display_name, "ad": post_id,
    })
    listing_url = f"https://bloxswaps.com/trade-mm2?{query}"
    receive, give = [], []
    for row in rows:
        if not isinstance(row, dict):
            return None
        role = str(row.get("tradeRole") or "").strip().upper()
        if role not in {"OFFERED", "REQUESTED"}:
            return None
        item_id = str(row.get("itemDetailsId") or "").strip()
        if not item_id and require_item_ids:
            return None
        details = item_map.get(item_id)
        name = str(details.get("displayName")) if details else str(
            row.get("displayName") or row.get("name") or f"Unknown item ID {item_id or 'missing'}"
        )
        try:
            # Do not coerce booleans or truncate fractional quantities (e.g. 1.7 -> 1).
            # A malformed stack must stay uncertain and cannot qualify for cash alerts.
            quantity = strict_quantity(row.get("quantity"))
        except (TypeError, ValueError):
            quantity = None
        item = {
            "name": name,
            "quantity": quantity,
            "quantity_source": "structured" if quantity is not None else "uncertain",
            "quantity_min": quantity if quantity is not None else 1,
            "quantity_max": quantity,
            "quantity_reason": "" if quantity is not None else "invalid structured quantity",
            "listed_price": None,
            "raw_excerpt": f"API itemDetailsId={item_id}; role={role}; quantity={row.get('quantity')}",
            "structured_item_id": item_id,
            "catalog_slug": str(details.get("slug") or "") if details else "",
            "catalog_rarity": str(details.get("rarity") or "") if details else "",
            "catalog_type": str(details.get("type") or "") if details else "",
            "catalog_chroma": bool(details.get("chroma")) if details else False,
            "catalog_year": details.get("year") if details else None,
        }
        if not details:
            item["unmatched_item_id"] = item_id
        (receive if role == "OFFERED" else give).append(item)
    if not receive or not give:
        return None
    listing = {
        "id": "",
        "source_ad_id": post_id,
        "structured_trade_post_id": post_id,
        "receive_items": receive,
        "give_items": give,
        "url": listing_url,
        "owner_url": owner_url,
        "source_text": json.dumps({
            "id": post_id, "tradePostItems": post.get("tradePostItems"),
            "requestedWildcards": post.get("requestedWildcards"),
        }, ensure_ascii=False)[:700],
        "requested_wildcards": requested_wildcards,
        "posted_at": post.get("lastRefreshedAt"),
    }
    listing["id"] = stable_listing_id(owner_url, receive, give, listing_url, "")
    listing["legacy_id"] = legacy_stable_listing_id(owner_url, receive, give, listing_url, "")
    return listing
