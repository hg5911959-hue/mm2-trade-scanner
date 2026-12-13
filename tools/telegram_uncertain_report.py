"""Read-only, privacy-minimized report for uncertain Telegram deliveries."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _epoch_utc(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{label} is missing or invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def build_uncertain_report(
    directory: str | Path = "data",
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a sanitized report without writing or mutating any state."""
    root = Path(directory)
    uncertain = _read_json(root / "telegram_uncertain.json", "uncertain state")
    context = _read_json(root / "telegram_uncertain_context.json", "uncertain context")
    alerted = _read_json(root / "alerted.json", "alerted state")

    if uncertain.get("version") != 2:
        raise ValueError("uncertain state schema is unsupported")
    ids = uncertain.get("ids")
    if (
        not isinstance(ids, list)
        or len(ids) > 500
        or any(
            not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", value)
            for value in ids
        )
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("uncertain state IDs are invalid")

    created_at = uncertain.get("created_at") or {}
    if not isinstance(created_at, dict):
        raise ValueError("uncertain state timestamps are invalid")

    if context.get("version") != 1 or not isinstance(context.get("details"), dict):
        raise ValueError("uncertain context schema is unsupported")
    details = context["details"]

    if alerted.get("version") != 2 or not isinstance(alerted.get("alerted"), list):
        raise ValueError("alerted state schema is unsupported")
    alerted_ids = {
        value for value in alerted["alerted"]
        if isinstance(value, str) and value
    }

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("report time must be timezone-aware")
    current = current.astimezone(timezone.utc)

    entries = []
    for trade_id in ids:
        row = details.get(trade_id)
        has_context = isinstance(row, dict)
        row = row if has_context else {}
        attempted = _parse_utc(row.get("attempted_at_utc"))
        if attempted is None:
            attempted = _epoch_utc(created_at.get(trade_id))
        age_hours = None
        if attempted is not None:
            age_hours = round((current - attempted).total_seconds() / 3600, 2)
        source_value = row.get("source")
        source = "bloxswaps" if source_value == "bloxswaps" else "unknown"
        delivery_path_value = row.get("delivery_path")
        delivery_path = (
            delivery_path_value
            if isinstance(delivery_path_value, str)
            and delivery_path_value in {"individual", "digest", "recovered"}
            else "unknown"
        )

        entries.append({
            "id": trade_id,
            "attempted_at_utc": (
                attempted.isoformat().replace("+00:00", "Z")
                if attempted is not None else None
            ),
            "age_hours": age_hours,
            "source": source,
            "delivery_path": delivery_path,
            "context_present": has_context,
            "confirmed_in_alerted_history": trade_id in alerted_ids,
            "action": "manual_review_only",
        })

    confirmed_count = sum(
        entry["confirmed_in_alerted_history"] for entry in entries
    )
    context_ids = set(details)
    uncertain_ids = set(ids)
    return {
        "schema_version": 1,
        "read_only": True,
        "state_mutated": False,
        "summary": {
            "uncertain_count": len(ids),
            "confirmed_in_alerted_history": confirmed_count,
            "not_confirmed_in_alerted_history": len(ids) - confirmed_count,
            "missing_context_count": sum(not entry["context_present"] for entry in entries),
            "orphan_context_count": len(context_ids - uncertain_ids),
        },
        "entries": entries,
        "privacy": {
            "listing_urls_included": False,
            "owner_urls_included": False,
            "source_ad_ids_included": False,
            "telegram_message_content_included": False,
        },
        "instruction": (
            "This report does not clear, resend, or modify any delivery. "
            "Review each entry manually; only positive Telegram delivery evidence "
            "may resolve a quarantined ID."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default="data", help="directory containing scanner state files")
    args = parser.parse_args(argv)
    try:
        report = build_uncertain_report(args.directory)
    except (OSError, ValueError) as exc:
        print(f"uncertain delivery report refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
