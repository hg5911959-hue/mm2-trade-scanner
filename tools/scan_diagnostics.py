"""Compact, privacy-safe state diagnostics for scan summaries."""
from __future__ import annotations

import math
from typing import Any, Mapping


def _age_seconds(value: Any, now_epoch: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return round(max(0.0, now_epoch - float(value)), 1)


def summarize_scan_state(
    *,
    watch_state: Mapping[str, Any],
    pending_ids: Mapping[str, Any],
    unmatched_name_count: int | None,
    mapping_audit: Mapping[str, Any] | None,
    now_epoch: float,
) -> dict[str, Any]:
    """Return counts and oldest ages without exposing listing IDs or item names."""
    if isinstance(now_epoch, bool) or not isinstance(now_epoch, (int, float)):
        raise ValueError("now_epoch must be a finite timestamp")
    if not math.isfinite(now_epoch) or now_epoch <= 0:
        raise ValueError("now_epoch must be a finite timestamp")

    watch_created = []
    for entry in watch_state.values() if isinstance(watch_state, Mapping) else ():
        if isinstance(entry, Mapping):
            age = _age_seconds(entry.get("created_at"), float(now_epoch))
            if age is not None:
                watch_created.append(age)

    pending_ages = []
    for first_seen in pending_ids.values() if isinstance(pending_ids, Mapping) else ():
        age = _age_seconds(first_seen, float(now_epoch))
        if age is not None:
            pending_ages.append(age)

    expected = None
    mapped = None
    coverage = None
    non_weapon_count = None
    if isinstance(mapping_audit, Mapping):
        raw_expected = mapping_audit.get("expected")
        missing = mapping_audit.get("missing")
        ambiguous = mapping_audit.get("ambiguous")
        non_weapons = mapping_audit.get("non_weapons")
        if isinstance(non_weapons, list):
            non_weapon_count = len(non_weapons)
        if (
            type(raw_expected) is int
            and raw_expected > 0
            and isinstance(missing, list)
            and isinstance(ambiguous, list)
        ):
            expected = raw_expected
            mapped = max(0, expected - len(missing) - len(ambiguous))
            coverage = round(mapped * 100.0 / expected, 1)

    valid_unmatched_count = (
        unmatched_name_count
        if type(unmatched_name_count) is int and unmatched_name_count >= 0
        else None
    )
    return {
        "watch_index_size": len(watch_state) if isinstance(watch_state, Mapping) else None,
        "oldest_watch_age_hours": (
            round(max(watch_created) / 3600.0, 2) if watch_created else None
        ),
        "pending_backlog_size": len(pending_ids) if isinstance(pending_ids, Mapping) else None,
        "oldest_pending_age_hours": (
            round(max(pending_ages) / 3600.0, 2) if pending_ages else None
        ),
        "unmatched_name_count": valid_unmatched_count,
        "identity_map_expected": expected,
        "identity_map_mapped": mapped,
        "identity_map_non_weapon_count": non_weapon_count,
        "identity_map_coverage_percent": coverage,
    }
