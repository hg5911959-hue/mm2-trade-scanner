"""Sanitized Chroma 7D weapon eligibility summary for read-only reporting.

The summary intentionally stores names, eligibility reasons, counts, and hashes
only. It never stores prices, sales values, or RBLXValue fields.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tools.state_store import atomic_write_text

SCHEMA_VERSION = 1
EXPECTED_CATALOGUE_COUNT = 222
EXPECTED_WEAPON_COUNT = 214
EXPECTED_NON_WEAPON_COUNT = 8
MIN_COMPLETED_SALES = 3
MAX_SUMMARY_AGE_SECONDS = 36 * 60 * 60
ALLOWED_REASONS = frozenset(
    {"no_7d_price", "under_3_sales", "price_not_verified"}
)


def _utc_now(now: datetime | None = None) -> datetime:
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() != timedelta(0):
        raise ValueError("summary timestamp must be timezone-aware UTC")
    return current.astimezone(UTC)


def _fingerprint_payload(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": summary["schema_version"],
        "source_snapshot_sha256": summary["source_snapshot_sha256"],
        "catalogue_count": summary["catalogue_count"],
        "weapon_count": summary["weapon_count"],
        "mapped_count": summary["mapped_count"],
        "non_weapon_count": summary["non_weapon_count"],
        "eligible_count": summary["eligible_count"],
        "ineligible_count": summary["ineligible_count"],
        "reason_counts": summary["reason_counts"],
        "items": summary["items"],
    }


def _sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_weapon_cash_eligibility_summary(
    cash_catalog: dict[str, Any],
    mapping_audit: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a fail-closed, price-free summary from the validated live catalogue."""
    rows = cash_catalog.get("items_by_slug")
    exact_map = mapping_audit.get("bloxswaps_exact_map")
    if (
        cash_catalog.get("catalog_complete") is not True
        or cash_catalog.get("expected_count") != EXPECTED_CATALOGUE_COUNT
        or cash_catalog.get("row_count") != EXPECTED_CATALOGUE_COUNT
        or not isinstance(rows, dict)
        or len(rows) != EXPECTED_CATALOGUE_COUNT
    ):
        raise ValueError("complete 222-row Chroma catalogue is required")
    if (
        mapping_audit.get("expected") != EXPECTED_WEAPON_COUNT
        or mapping_audit.get("exact") != EXPECTED_WEAPON_COUNT
        or not isinstance(exact_map, dict)
        or len(exact_map) != EXPECTED_WEAPON_COUNT
        or mapping_audit.get("missing") != []
        or mapping_audit.get("ambiguous") != []
        or len(mapping_audit.get("non_weapons") or []) != EXPECTED_NON_WEAPON_COUNT
    ):
        raise ValueError("exact 214-weapon identity coverage is required")

    source_hash = cash_catalog.get("snapshot_sha256")
    if not isinstance(source_hash, str) or len(source_hash) != 64:
        raise ValueError("source snapshot fingerprint is unavailable")
    try:
        int(source_hash, 16)
    except ValueError as exc:
        raise ValueError("source snapshot fingerprint is invalid") from exc

    name_counts: dict[str, int] = {}
    for mapping in exact_map.values():
        if not isinstance(mapping, dict):
            raise ValueError("weapon identity mapping is invalid")
        base_name = str(mapping.get("robase_name") or "").strip()
        if not base_name or len(base_name) > 100:
            raise ValueError("weapon identity mapping has an invalid display name")
        normalized_name = base_name.casefold()
        name_counts[normalized_name] = name_counts.get(normalized_name, 0) + 1

    seen_robase_slugs: set[str] = set()
    ineligible: list[dict[str, Any]] = []
    reason_counts = {reason: 0 for reason in sorted(ALLOWED_REASONS)}
    eligible_count = 0

    for blox_slug, mapping in sorted(exact_map.items()):
        if not isinstance(mapping, dict):
            raise ValueError("weapon identity mapping is invalid")
        robase_slug = mapping.get("robase_slug")
        name = str(mapping.get("robase_name") or "").strip()
        if (
            not isinstance(robase_slug, str)
            or not robase_slug
            or robase_slug in seen_robase_slugs
            or robase_slug not in rows
            or not name
            or len(name) > 100
            or not isinstance(blox_slug, str)
            or not blox_slug
        ):
            raise ValueError("weapon identity mapping is incomplete or duplicated")
        seen_robase_slugs.add(robase_slug)
        row = rows[robase_slug]
        if not isinstance(row, dict):
            raise ValueError("weapon price row is invalid")

        price = row.get("cash_price_usd")
        if price is not None:
            if isinstance(price, bool):
                raise ValueError("weapon price has an invalid type")
            try:
                numeric_price = float(price)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("weapon price is invalid") from exc
            if not math.isfinite(numeric_price) or numeric_price <= 0:
                raise ValueError("weapon price is invalid")

        sales = row.get("price_sample_count")
        if type(sales) is not int or sales < 0:
            raise ValueError("weapon sales sample count is invalid")

        reasons = []
        if row.get("selected_marketplace") != "chromas.gg" or price is None:
            reasons.append("no_7d_price")
        if sales < MIN_COMPLETED_SALES:
            reasons.append("under_3_sales")
        if row.get("status") != "verified":
            reasons.append("price_not_verified")

        if not reasons:
            eligible_count += 1
            continue

        for reason in reasons:
            reason_counts[reason] += 1
        display_name = (
            f"{name} [{blox_slug}]"
            if name_counts[name.casefold()] > 1
            else name
        )
        ineligible.append({"name": display_name, "reasons": reasons})

    if len(seen_robase_slugs) != EXPECTED_WEAPON_COUNT:
        raise ValueError("identity map does not resolve 214 unique weapons")

    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "available",
        "generated_at_utc": _utc_now(now).isoformat(),
        "catalogue_count": EXPECTED_CATALOGUE_COUNT,
        "weapon_count": EXPECTED_WEAPON_COUNT,
        "mapped_count": len(seen_robase_slugs),
        "non_weapon_count": EXPECTED_NON_WEAPON_COUNT,
        "eligible_count": eligible_count,
        "ineligible_count": len(ineligible),
        "reason_counts": reason_counts,
        "items": sorted(ineligible, key=lambda item: item["name"].casefold()),
        "source_snapshot_sha256": source_hash,
    }
    summary["fingerprint"] = _sha256(_fingerprint_payload(summary))
    return summary


def validate_weapon_cash_eligibility_summary(
    summary: Any,
    *,
    now: datetime | None = None,
    max_age_seconds: int = MAX_SUMMARY_AGE_SECONDS,
) -> bool:
    """Validate schema, exact counts, fingerprint, and freshness before display."""
    if not isinstance(summary, dict):
        return False
    required_counts = {
        "catalogue_count": EXPECTED_CATALOGUE_COUNT,
        "weapon_count": EXPECTED_WEAPON_COUNT,
        "mapped_count": EXPECTED_WEAPON_COUNT,
        "non_weapon_count": EXPECTED_NON_WEAPON_COUNT,
    }
    if (
        summary.get("schema_version") != SCHEMA_VERSION
        or summary.get("status") != "available"
        or any(summary.get(key) != value for key, value in required_counts.items())
    ):
        return False
    eligible = summary.get("eligible_count")
    ineligible_count = summary.get("ineligible_count")
    items = summary.get("items")
    reason_counts = summary.get("reason_counts")
    if (
        type(eligible) is not int
        or type(ineligible_count) is not int
        or eligible < 0
        or ineligible_count < 0
        or eligible + ineligible_count != EXPECTED_WEAPON_COUNT
        or not isinstance(items, list)
        or len(items) != ineligible_count
        or not isinstance(reason_counts, dict)
        or set(reason_counts) != ALLOWED_REASONS
        or any(type(value) is not int or value < 0 for value in reason_counts.values())
    ):
        return False

    names: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            return False
        name, reasons = item.get("name"), item.get("reasons")
        if (
            not isinstance(name, str)
            or not name
            or len(name) > 220
            or name.casefold() in names
            or not isinstance(reasons, list)
            or not reasons
            or any(not isinstance(reason, str) for reason in reasons)
            or len(reasons) != len(set(reasons))
            or any(reason not in ALLOWED_REASONS for reason in reasons)
        ):
            return False
        names.add(name.casefold())

    actual_reason_counts = {
        reason: sum(reason in item["reasons"] for item in items)
        for reason in ALLOWED_REASONS
    }
    if actual_reason_counts != reason_counts:
        return False

    source_hash = summary.get("source_snapshot_sha256")
    fingerprint = summary.get("fingerprint")
    if (
        not isinstance(source_hash, str)
        or len(source_hash) != 64
        or not isinstance(fingerprint, str)
        or len(fingerprint) != 64
    ):
        return False
    try:
        int(source_hash, 16)
        int(fingerprint, 16)
        generated = datetime.fromisoformat(summary["generated_at_utc"])
        current = _utc_now(now)
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    if generated.tzinfo is None or generated.utcoffset() != timedelta(0):
        return False
    age = (current - generated.astimezone(UTC)).total_seconds()
    if age < -300 or age > max_age_seconds:
        return False
    try:
        return fingerprint == _sha256(_fingerprint_payload(summary))
    except (KeyError, TypeError, ValueError):
        return False


def write_weapon_cash_eligibility_summary(
    path: str | Path,
    summary: dict[str, Any],
) -> bool:
    """Atomically persist only changed summaries; return whether the file changed."""
    target = Path(path)
    serialized = json.dumps(
        summary, ensure_ascii=False, sort_keys=True, indent=2
    ) + "\n"
    try:
        existing = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        existing = None
    if (
        isinstance(existing, dict)
        and existing.get("status") == "unavailable"
        and summary.get("status") == "unavailable"
        and existing.get("reason") == summary.get("reason")
    ):
        return False
    if (
        isinstance(existing, dict)
        and existing.get("fingerprint") == summary.get("fingerprint")
        and validate_weapon_cash_eligibility_summary(existing)
    ):
        return False
    atomic_write_text(target, serialized)
    return True


def write_unavailable_weapon_cash_eligibility_summary(
    path: str | Path,
    *,
    reason: str = "catalogue_or_identity_validation_failed",
    now: datetime | None = None,
) -> bool:
    """Invalidate a stale valid summary without exposing source data or exception text."""
    summary = {
        "schema_version": SCHEMA_VERSION,
        "status": "unavailable",
        "generated_at_utc": _utc_now(now).isoformat(),
        "reason": reason,
    }
    return write_weapon_cash_eligibility_summary(path, summary)


def load_weapon_cash_eligibility_summary(
    path: str | Path,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Return only a fresh, fingerprint-valid summary; otherwise return unavailable."""
    try:
        summary = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return summary if validate_weapon_cash_eligibility_summary(summary, now=now) else None


def format_weapon_cash_eligibility_summary(summary: dict[str, Any] | None) -> str:
    """Format a sanitized summary without ever consulting or reconstructing prices."""
    if summary is None:
        return "Weapon cash eligibility: unavailable (missing, stale, or invalid summary)"
    counts = summary["reason_counts"]
    lines = [
        (
            f"Weapon cash eligibility: {summary['eligible_count']}/214 eligible; "
            f"{summary['ineligible_count']} ineligible; 8 non-weapons excluded"
        )
    ]
    labels = {
        "no_7d_price": "No Chroma.gg Price (7d)",
        "under_3_sales": "Fewer than 3 completed sales",
        "price_not_verified": "Price not currently verified",
    }
    for reason in sorted(ALLOWED_REASONS):
        entries = [
            item["name"]
            for item in summary["items"]
            if reason in item["reasons"]
        ]
        if entries:
            lines.append(f"{labels[reason]} ({counts[reason]}): " + ", ".join(entries))
    return "\n".join(lines)


def refresh_weapon_cash_eligibility_summary(
    path: str | Path,
    cash_catalog: dict[str, Any] | None,
    mapping_audit: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> tuple[str, bool]:
    """Persist an available summary or fail-closed unavailable marker."""
    try:
        summary = build_weapon_cash_eligibility_summary(
            cash_catalog or {}, mapping_audit or {}, now=now
        )
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        changed = write_unavailable_weapon_cash_eligibility_summary(path, now=now)
        return "unavailable", changed
    changed = write_weapon_cash_eligibility_summary(path, summary)
    return summary["fingerprint"], changed
