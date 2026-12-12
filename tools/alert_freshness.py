"""Sanitized per-offer freshness records for durable operational reporting.

Only offer identifiers and timestamps/age measurements are persisted. No prices,
item payloads, names, URLs, or Telegram content are stored here.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA_VERSION = 1
WINDOW_DAYS = 7
MAX_RECORDS = 500
MAX_IDENTIFIER_LENGTH = 256
MAX_STATE_BYTES = 512 * 1024
RECORD_FIELDS = frozenset({
    "listing_id",
    "source_ad_id",
    "feed_first_seen_at_utc",
    "scanner_first_seen_at_utc",
    "alerted_at_utc",
    "feed_age_at_alert_seconds",
    "scanner_observed_to_alert_seconds",
})


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return None
    return parsed.astimezone(UTC)


def _normalize_utc(value: object) -> str:
    parsed = _parse_utc(value)
    return parsed.isoformat() if parsed is not None else ""


def _age_seconds(start: str, end: str) -> int | None:
    start_dt = _parse_utc(start)
    end_dt = _parse_utc(end)
    if start_dt is None or end_dt is None or end_dt < start_dt:
        return None
    return int(round((end_dt - start_dt).total_seconds()))


def build_alert_freshness_record(listing: dict, *, alerted_at: str | None = None) -> dict:
    if not isinstance(listing, dict):
        raise ValueError("alert freshness listing must be an object")
    listing_id = str(listing.get("id") or "").strip()
    if not listing_id or len(listing_id) > MAX_IDENTIFIER_LENGTH:
        raise ValueError("alert freshness listing ID is invalid")
    alert_value = alerted_at or listing.get("alerted_at_utc")
    normalized_alert = _normalize_utc(alert_value)
    if not normalized_alert:
        raise ValueError("alert freshness alert timestamp is invalid")
    feed_first_seen = _normalize_utc(
        listing.get("feed_first_seen_at_utc") or listing.get("posted_at")
    )
    scanner_first_seen = _normalize_utc(
        listing.get("scanner_first_seen_at_utc") or listing.get("first_seen_at_utc")
    )
    source_ad_id = str(listing.get("source_ad_id") or "").strip()
    if len(source_ad_id) > MAX_IDENTIFIER_LENGTH:
        raise ValueError("alert freshness source ID is invalid")
    return {
        "listing_id": listing_id,
        "source_ad_id": source_ad_id,
        "feed_first_seen_at_utc": feed_first_seen,
        "scanner_first_seen_at_utc": scanner_first_seen,
        "alerted_at_utc": normalized_alert,
        "feed_age_at_alert_seconds": _age_seconds(feed_first_seen, normalized_alert),
        "scanner_observed_to_alert_seconds": _age_seconds(scanner_first_seen, normalized_alert),
    }


def validate_alert_freshness_document(document: object) -> list[str]:
    errors: list[str] = []
    if (
        not isinstance(document, dict)
        or type(document.get("schema_version")) is not int
        or document.get("schema_version") != SCHEMA_VERSION
        or type(document.get("window_days")) is not int
        or document.get("window_days") != WINDOW_DAYS
        or not isinstance(document.get("records"), list)
        or len(document.get("records", [])) > MAX_RECORDS
    ):
        return ["alert freshness state root, schema, window, or size is invalid"]
    seen: set[tuple[str, str]] = set()
    for record in document["records"]:
        if not isinstance(record, dict) or set(record) != RECORD_FIELDS:
            errors.append("alert freshness record contains missing or disallowed fields")
            break
        listing_id = record.get("listing_id")
        source_ad_id = record.get("source_ad_id")
        if (
            not isinstance(listing_id, str)
            or not listing_id.strip()
            or len(listing_id) > MAX_IDENTIFIER_LENGTH
            or not isinstance(source_ad_id, str)
            or len(source_ad_id) > MAX_IDENTIFIER_LENGTH
        ):
            errors.append("alert freshness identifiers are invalid")
            break
        alerted_value = record.get("alerted_at_utc")
        alerted_at = _parse_utc(alerted_value)
        if not isinstance(alerted_value, str) or alerted_at is None:
            errors.append("alert freshness alert timestamp is invalid")
            break
        feed_at = record.get("feed_first_seen_at_utc")
        scanner_at = record.get("scanner_first_seen_at_utc")
        if feed_at and _parse_utc(feed_at) is None:
            errors.append("alert freshness feed timestamp is invalid")
            break
        if scanner_at and _parse_utc(scanner_at) is None:
            errors.append("alert freshness scanner timestamp is invalid")
            break
        for field, timestamp in (
            ("feed_age_at_alert_seconds", feed_at),
            ("scanner_observed_to_alert_seconds", scanner_at),
        ):
            age = record.get(field)
            if age is not None and (type(age) is not int or age < 0 or age > 10 * 365 * 86400):
                errors.append("alert freshness age value is invalid")
                break
            if age is not None:
                if not isinstance(timestamp, str) or not timestamp:
                    errors.append("alert freshness age has no corresponding first-seen timestamp")
                    break
                if _age_seconds(timestamp, alerted_value) != age:
                    errors.append("alert freshness age does not match its timestamps")
                    break
        if errors:
            break
        key = (listing_id, record["alerted_at_utc"])
        if key in seen:
            errors.append("alert freshness state contains duplicate offer records")
            break
        seen.add(key)
    return errors


def append_alert_freshness(
    path: Path,
    listing: dict,
    *,
    alerted_at: str | None = None,
    now: datetime | None = None,
) -> dict:
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() != timedelta(0):
        raise ValueError("alert freshness clock must be UTC-aware")
    if path.is_symlink():
        raise ValueError("alert freshness state path is a symlink")
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.is_symlink():
        raise ValueError("alert freshness temporary path is a symlink")
    record = build_alert_freshness_record(listing, alerted_at=alerted_at)
    record_time = _parse_utc(record["alerted_at_utc"])
    if record_time is None or record_time > current + timedelta(minutes=5):
        raise ValueError("alert freshness alert timestamp is invalid or future-dated")
    if path.exists():
        try:
            if path.stat().st_size > MAX_STATE_BYTES:
                raise ValueError("alert freshness state is oversized")
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("alert freshness state is unreadable") from exc
        errors = validate_alert_freshness_document(document)
        if errors:
            raise ValueError(errors[0])
    else:
        document = {
            "schema_version": SCHEMA_VERSION,
            "window_days": WINDOW_DAYS,
            "records": [],
        }
    cutoff = current - timedelta(days=WINDOW_DAYS)
    records = []
    for old in document["records"]:
        old_time = _parse_utc(old["alerted_at_utc"])
        if old_time is None or old_time > current + timedelta(minutes=5):
            raise ValueError("alert freshness state contains a future timestamp")
        if old_time >= cutoff:
            records.append(old)
    key = (record["listing_id"], record["alerted_at_utc"])
    if (
        record_time >= cutoff
        and not any((item["listing_id"], item["alerted_at_utc"]) == key for item in records)
    ):
        records.append(record)
    records.sort(key=lambda item: item["alerted_at_utc"])
    document = {
        "schema_version": SCHEMA_VERSION,
        "window_days": WINDOW_DAYS,
        "records": records[-MAX_RECORDS:],
    }
    errors = validate_alert_freshness_document(document)
    if errors:
        raise ValueError(errors[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
    return document
