"""Build the read-only Chroma.gg daily archive from ROBASE via free Jina Reader."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from tools.robase_daily_chart_prices import (
    chromas_points_or_empty,
    get_marketplace_fee,
    parse_chromas_fee_from_reader_text,
    parse_jina_reader_json,
    previous_completed_day,
)
from tools.robase_identity import build_robase_bloxswaps_map

ROOT = "https://robase.gg"
JINA_PREFIX = "https://r.jina.ai/http://"
JINA_REQUEST_INTERVAL_SECONDS = 3.2
JINA_REQUEST_TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 5_000_000
EXPECTED_WEAPON_COUNT = 214
EXPECTED_ROBASE_CATALOG_COUNT = 222
HISTORY_DAYS = 60
API_LOOKBACK_DAYS = 365
BAT_SCREENSHOT_DAY = "2026-11-24"
BAT_SCREENSHOT_SOLD = 9
BAT_SCREENSHOT_PRICE = 2.67
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch_jina_document(
    target_url: str,
    *,
    timeout: int = JINA_REQUEST_TIMEOUT_SECONDS,
    request_opener=urlopen,
    sleeper=time.sleep,
    interval_seconds: float = JINA_REQUEST_INTERVAL_SECONDS,
) -> str:
    """Fetch one public ROBASE URL through the unauthenticated Jina Reader proxy."""
    if not isinstance(target_url, str) or not target_url.startswith(("https://", "http://")):
        raise ValueError("Jina target URL must be an absolute HTTP(S) URL")
    target = target_url.removeprefix("https://").removeprefix("http://")
    reader_url = JINA_PREFIX + target
    last_error: Exception | None = None

    for use_direct_engine in (True, False):
        for attempt in range(3):
            headers = {
                "Accept": "text/plain",
                "X-No-Cache": "true",
                "User-Agent": USER_AGENT,
            }
            if use_direct_engine:
                headers["X-Engine"] = "direct"
            request = Request(reader_url, headers=headers)
            sleeper(interval_seconds)
            try:
                with request_opener(request, timeout=timeout) as response:
                    if response.status != 200:
                        raise RuntimeError(f"Jina Reader returned HTTP {response.status}")
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("Jina Reader response exceeded the 5 MB safety limit")
                return raw.decode("utf-8", errors="strict")
            except HTTPError as exc:
                last_error = exc
                if exc.code in (401, 403, 429) and use_direct_engine:
                    break
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = min(60.0, max(3.2, float(retry_after))) if retry_after else 5.0 * (attempt + 1)
                    except (TypeError, ValueError):
                        delay = 5.0 * (attempt + 1)
                    sleeper(delay)
                    continue
                raise
            except (URLError, TimeoutError, UnicodeDecodeError, RuntimeError) as exc:
                last_error = exc
                if attempt < 2:
                    sleeper(5.0 * (attempt + 1))
                    continue
                if use_direct_engine:
                    break
                raise
    if last_error is not None:
        raise RuntimeError(f"Jina Reader could not fetch {target_url}: {last_error}") from last_error
    raise RuntimeError(f"Jina Reader could not fetch {target_url}")


def trim_chart_to_completed_day(item_data: dict, completed_day: str) -> dict:
    """Select the 60-day Chroma window ending on the previous completed day."""
    if not isinstance(item_data, dict):
        raise ValueError("ROBASE daily chart must be an object")
    try:
        completed = date.fromisoformat(completed_day)
        chart_start = date.fromisoformat(item_data["from"])
        chart_end = date.fromisoformat(item_data["to"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("ROBASE daily chart has an invalid date range") from exc
    history_start = completed - timedelta(days=HISTORY_DAYS - 1)
    if chart_start > history_start:
        raise ValueError(
            f"ROBASE daily chart begins on {chart_start.isoformat()}; cannot cover "
            f"the {HISTORY_DAYS}-day Chroma window beginning {history_start.isoformat()}"
        )
    if chart_end not in (completed, completed + timedelta(days=1)):
        raise ValueError(
            f"ROBASE daily chart ends on {chart_end.isoformat()}; expected "
            f"{completed_day} or the current partial day {completed + timedelta(days=1)}"
        )
    markets = item_data.get("markets")
    if not isinstance(markets, dict):
        raise ValueError("ROBASE markets payload must be an object")
    points = markets.get("chromas")
    if points is not None:
        if not isinstance(points, list):
            raise ValueError("ROBASE Chroma.gg series must be a list or null")
        completed_points = []
        for point in points:
            if not isinstance(point, dict) or not isinstance(point.get("day"), str):
                completed_points.append(point)
                continue
            point_day = date.fromisoformat(point["day"])
            if history_start <= point_day <= completed:
                completed_points.append(point)
        markets["chromas"] = completed_points
    item_data["from"] = history_start.isoformat()
    item_data["to"] = completed_day
    return item_data


def build_chromas_daily_rows(
    robase_slug: str,
    item_data: dict,
    chromas_fee: float,
    *,
    expected_days: int = HISTORY_DAYS,
) -> list[dict]:
    """Convert one ROBASE item API response into a complete Chroma-only daily row set."""
    if not re.fullmatch(r"[a-z0-9-]{1,100}", robase_slug):
        raise ValueError("Invalid ROBASE item slug")
    if not isinstance(item_data, dict):
        raise ValueError("ROBASE item API response must be an object")
    item = item_data.get("item")
    markets = item_data.get("markets")
    if not isinstance(item, dict) or not isinstance(markets, dict):
        raise ValueError("ROBASE item API response is missing item/markets objects")
    item_id = item.get("id")
    item_name = item.get("name")
    if item_id is None or not isinstance(item_name, str) or not item_name.strip():
        raise ValueError("ROBASE item API response is missing item identity")
    fee = get_marketplace_fee({"chromas": chromas_fee}, "chromas")

    try:
        archive_start = date.fromisoformat(item_data["from"])
        archive_end = date.fromisoformat(item_data["to"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("ROBASE item API response has an invalid daily date range") from exc
    archive_days = (archive_end - archive_start).days + 1
    if archive_days != expected_days:
        raise ValueError(
            f"ROBASE daily chart spans {archive_start.isoformat()}..{archive_end.isoformat()} "
            f"({archive_days} days); expected {expected_days}"
        )

    points = chromas_points_or_empty(markets)
    by_day: dict[str, dict] = {}
    for point in points:
        if not isinstance(point, dict) or not isinstance(point.get("day"), str):
            raise ValueError("Invalid Chroma.gg daily point")
        point_day = point["day"]
        try:
            parsed_day = date.fromisoformat(point_day)
        except ValueError as exc:
            raise ValueError(f"Invalid Chroma.gg point date: {point_day}") from exc
        if not archive_start <= parsed_day <= archive_end:
            raise ValueError(f"Chroma.gg point is outside the archive window: {point_day}")
        if point_day in by_day:
            raise ValueError(f"Duplicate Chroma.gg market/day point: {point_day}")
        if "sold" not in point:
            raise ValueError(f"Chroma.gg daily point is missing its sales count for {robase_slug}/{point_day}")
        sold_value = point.get("sold") or 0
        if isinstance(sold_value, bool):
            raise ValueError(f"Invalid Chroma.gg sold count for {robase_slug}/{point_day}")
        try:
            sold = int(sold_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid Chroma.gg sold count for {robase_slug}/{point_day}") from exc
        if sold < 0 or (isinstance(sold_value, float) and not sold_value.is_integer()):
            raise ValueError(f"Invalid Chroma.gg sold count for {robase_slug}/{point_day}")
        raw_price = point.get("price")
        if sold and raw_price is not None:
            if isinstance(raw_price, bool):
                raise ValueError(f"Invalid Chroma.gg price for {robase_slug}/{point_day}")
            try:
                numeric_price = float(raw_price)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid Chroma.gg price for {robase_slug}/{point_day}") from exc
            if not math.isfinite(numeric_price) or numeric_price <= 0:
                raise ValueError(f"Invalid Chroma.gg price for {robase_slug}/{point_day}")
            after_fee_price: float | str = round(numeric_price * (1 - fee), 8)
        else:
            after_fee_price = ""
        by_day[point_day] = {"sold": sold, "price": after_fee_price}

    rows = []
    current_day = archive_start
    while current_day <= archive_end:
        day_key = current_day.isoformat()
        point = by_day.get(day_key, {})
        rows.append(
            {
                "robase_slug": robase_slug,
                "item_id": item_id,
                "item_name": item_name,
                "date": day_key,
                "chromas_sold": point.get("sold", 0),
                "chromas_price_after_fee": point.get("price", ""),
            }
        )
        current_day += timedelta(days=1)
    return rows


def validate_chromas_series_against_snapshot(
    markets: object,
    snapshot_row: dict,
    robase_slug: str,
) -> dict:
    """Allow no-series rows only when the verified 7D snapshot also has no Chroma sales."""
    if not isinstance(snapshot_row, dict):
        raise ValueError(f"Missing verified 7D catalogue row for {robase_slug}")
    if "selected_marketplace_sold_7d" not in snapshot_row or "cash_price_usd" not in snapshot_row:
        raise ValueError(f"Verified 7D catalogue row is missing Chroma price fields for {robase_slug}")
    sold_value = snapshot_row["selected_marketplace_sold_7d"]
    if sold_value is None or sold_value == "":
        raise ValueError(f"Verified 7D sales count is missing for {robase_slug}")
    if isinstance(sold_value, bool):
        raise ValueError(f"Invalid verified 7D sales count for {robase_slug}")
    try:
        sold_7d = int(sold_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid verified 7D sales count for {robase_slug}") from exc
    if sold_7d < 0:
        raise ValueError(f"Invalid verified 7D sales count for {robase_slug}")
    has_7d_price = snapshot_row.get("cash_price_usd") not in (None, "")
    if markets is None:
        markets = {}
    if not isinstance(markets, dict):
        raise ValueError(f"Malformed ROBASE markets object for {robase_slug}")
    chromas_points = chromas_points_or_empty(markets)
    if not chromas_points and (sold_7d > 0 or has_7d_price):
        raise ValueError(
            f"ROBASE omitted Chroma.gg daily series despite verified 7D Chroma sales for {robase_slug}"
        )
    return markets


def verify_bat_screenshot(bat_api: dict, chromas_fee: float) -> dict:
    """Verify the fixed 2026-11-24 BaT screenshot reference against Chroma.gg daily data."""
    item = bat_api.get("item", {}) if isinstance(bat_api, dict) else {}
    markets = bat_api.get("markets", {}) if isinstance(bat_api, dict) else {}
    points = chromas_points_or_empty(markets)
    point = next(
        (entry for entry in points if entry.get("day") == BAT_SCREENSHOT_DAY),
        None,
    )
    sold_value = (point or {}).get("sold", 0) or 0
    try:
        sold = int(sold_value) if not isinstance(sold_value, bool) else -1
    except (TypeError, ValueError):
        sold = -1
    if isinstance(sold_value, float) and not sold_value.is_integer():
        sold = -1
    raw_price = (point or {}).get("price")
    try:
        numeric_price = (
            float(raw_price)
            if raw_price is not None and not isinstance(raw_price, bool)
            else None
        )
    except (TypeError, ValueError):
        numeric_price = None
    after_fee = (
        round(numeric_price * (1 - chromas_fee), 8)
        if numeric_price is not None and math.isfinite(numeric_price) and numeric_price > 0
        else None
    )
    display_price = round(after_fee + 1e-12, 2) if after_fee is not None else None
    return {
        "slug": "bat",
        "item_id": item.get("id"),
        "item_name": item.get("name"),
        "date": BAT_SCREENSHOT_DAY,
        "marketplace": "chromas",
        "sold": sold,
        "raw_api_price": raw_price,
        "fee_percent": round(chromas_fee * 100, 4),
        "after_fee_price": after_fee,
        "price_display_2dp": display_price,
        "matches_screenshot": bool(
            sold == BAT_SCREENSHOT_SOLD and display_price == BAT_SCREENSHOT_PRICE
        ),
        "expected_screenshot": {
            "after_fee_price": BAT_SCREENSHOT_PRICE,
            "sold": BAT_SCREENSHOT_SOLD,
        },
    }


def _load_weapon_identity(
    robase_catalog_path: Path,
    bloxswaps_catalog_path: Path,
) -> tuple[dict, dict, list[str]]:
    robase_catalog = json.loads(robase_catalog_path.read_text(encoding="utf-8"))
    bloxswaps_catalog = json.loads(bloxswaps_catalog_path.read_text(encoding="utf-8"))
    robase_items = robase_catalog.get("items")
    if (
        robase_catalog.get("catalog_complete") is not True
        or robase_catalog.get("price_basis") != "chromas_gg_7d_price"
        or robase_catalog.get("catalog_expected_count") != EXPECTED_ROBASE_CATALOG_COUNT
        or not isinstance(robase_items, list)
        or len(robase_items) != EXPECTED_ROBASE_CATALOG_COUNT
        or robase_catalog.get("last_refresh_status") != "success"
        or robase_catalog.get("item_page_failures")
    ):
        raise ValueError("ROBASE snapshot must be a complete, successful Chroma.gg 7D 222-item catalogue")
    try:
        fetched_at = datetime.fromisoformat(
            str(robase_catalog["fetched_at_utc"]).replace("Z", "+00:00")
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("ROBASE catalogue snapshot timestamp is invalid") from exc
    if fetched_at.tzinfo is None:
        raise ValueError("ROBASE catalogue snapshot timestamp must be timezone-aware")
    snapshot_age = (datetime.now(timezone.utc) - fetched_at.astimezone(timezone.utc)).total_seconds()
    if snapshot_age < -300 or snapshot_age > 36 * 60 * 60:
        raise ValueError("ROBASE catalogue snapshot is outside the 36-hour freshness window")
    item_map = bloxswaps_catalog.get("items")
    if not isinstance(item_map, dict):
        raise ValueError("State-branch BloxSwaps item map is missing")
    try:
        bloxswaps_fetched_at = float(bloxswaps_catalog["fetched_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("BloxSwaps catalogue timestamp is invalid") from exc
    if not math.isfinite(bloxswaps_fetched_at):
        raise ValueError("BloxSwaps catalogue timestamp is invalid")
    bloxswaps_age = datetime.now(timezone.utc).timestamp() - bloxswaps_fetched_at
    if bloxswaps_age < -300 or bloxswaps_age > 36 * 60 * 60:
        raise ValueError("BloxSwaps catalogue is outside the 36-hour freshness window")
    cash_catalog = {
        "items_by_slug": {
            row["robase_slug"]: row
            for row in robase_items
            if isinstance(row, dict) and row.get("robase_slug")
        }
    }
    if len(cash_catalog["items_by_slug"]) != EXPECTED_ROBASE_CATALOG_COUNT:
        raise ValueError("ROBASE catalogue contains duplicate or missing item slugs")
    identity = build_robase_bloxswaps_map(cash_catalog, item_map)
    weapon_mapping = identity["bloxswaps_exact_map"]
    weapon_slugs = sorted(
        {entry["robase_slug"] for entry in weapon_mapping.values() if entry.get("robase_slug")}
    )
    if (
        identity.get("exact") != EXPECTED_WEAPON_COUNT
        or len(weapon_mapping) != EXPECTED_WEAPON_COUNT
        or len(weapon_slugs) != EXPECTED_WEAPON_COUNT
        or identity.get("missing")
        or identity.get("ambiguous")
    ):
        raise ValueError("Exact 214-weapon ROBASE/BloxSwaps identity map is incomplete")
    return robase_catalog, identity, weapon_slugs


def _write_outputs(
    output_dir: Path,
    report: dict,
    archive_items: list[dict],
    archive_rows: list[dict],
    weapon_mapping: dict,
    heat_api: dict,
    heat_rows: list[dict],
    bat_api: dict,
    bat_verification: dict,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "bat_nov24_verification.json").write_text(
        json.dumps(bat_verification, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    bat_chromas_api = {
        **bat_api,
        "markets": {"chromas": bat_api.get("markets", {}).get("chromas", [])},
    }
    heat_chromas_api = {
        **heat_api,
        "markets": {"chromas": heat_api.get("markets", {}).get("chromas", [])},
    }
    (output_dir / "bat_item_api.json").write_text(
        json.dumps(bat_chromas_api, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "item_api.json").write_text(
        json.dumps(heat_chromas_api, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    daily_fields = ["date", "chromas_sold", "chromas_price_after_fee"]
    with (output_dir / "daily_series.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=daily_fields)
        writer.writeheader()
        writer.writerows(
            {
                "date": row["date"],
                "chromas_sold": row["chromas_sold"],
                "chromas_price_after_fee": row["chromas_price_after_fee"],
            }
            for row in heat_rows
        )

    sample_fields = ["slug", "name", "id", "market_codes", "daily_points", "date_from", "date_to", "sales_points"]
    with (output_dir / "sample_10.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sample_fields)
        writer.writeheader()
        writer.writerows(report["sample_10_items"])

    manifest = {
        "items": archive_items,
        "summary": report["daily_archive"],
        "weapon_mapping": report["weapon_mapping"],
        "weapon_archive": report["weapon_daily_archive"],
        "weapon_chromas_archive": report["weapon_daily_chromas_archive"],
        "exact_weapon_map": weapon_mapping,
    }
    (output_dir / "archive_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    archive_fields = [
        "robase_slug",
        "item_id",
        "item_name",
        "date",
        "chromas_sold",
        "chromas_price_after_fee",
    ]
    with (output_dir / "weapons_daily_chromas_archive.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=archive_fields)
        writer.writeheader()
        writer.writerows(archive_rows)


def build_daily_archive(
    robase_catalog_path: Path,
    bloxswaps_catalog_path: Path,
    output_dir: Path,
    *,
    fetcher=fetch_jina_document,
    now: datetime | None = None,
) -> dict:
    robase_catalog, identity, weapon_slugs = _load_weapon_identity(
        robase_catalog_path, bloxswaps_catalog_path
    )
    homepage_document = fetcher(ROOT + "/")
    chromas_fee = parse_chromas_fee_from_reader_text(homepage_document)
    previous_day = previous_completed_day(now)
    archive_rows: list[dict] = []
    archive_items: list[dict] = []
    scan_errors: list[dict] = []
    sample_results: list[dict] = []
    catalog_by_slug = {
        row["robase_slug"]: row
        for row in robase_catalog["items"]
        if isinstance(row, dict) and row.get("robase_slug")
    }
    if any(slug not in catalog_by_slug for slug in weapon_slugs):
        raise ValueError("Exact weapon identity map references a slug missing from the verified ROBASE catalogue")
    archive_start: str | None = None
    archive_end: str | None = None
    bat_api: dict | None = None
    heat_api: dict | None = None
    heat_rows: list[dict] = []

    for item_slug in weapon_slugs:
        item_url = f"{ROOT}/api.php?item={quote(item_slug, safe='')}&days={API_LOOKBACK_DAYS}"
        try:
            item_data = parse_jina_reader_json(fetcher(item_url))
            item_data["markets"] = validate_chromas_series_against_snapshot(
                item_data.get("markets"),
                catalog_by_slug[item_slug],
                item_slug,
            )
            item_data = trim_chart_to_completed_day(item_data, previous_day)
            rows = build_chromas_daily_rows(item_slug, item_data, chromas_fee)
            item_start = item_data["from"]
            item_end = item_data["to"]
            if item_end != previous_day:
                raise ValueError(
                    f"ROBASE daily chart ends on {item_end}; expected completed day {previous_day}"
                )
            if archive_start is None:
                archive_start, archive_end = item_start, item_end
            elif item_start != archive_start or item_end != archive_end:
                raise ValueError("ROBASE item daily charts do not share one common date window")
            archive_rows.extend(rows)
            archive_items.append(
                {
                    "robase_slug": item_slug,
                    "item_id": item_data["item"].get("id"),
                    "item_name": item_data["item"].get("name"),
                    "days": len(rows),
                    "days_with_sales": sum(1 for row in rows if row["chromas_sold"] > 0),
                    "days_with_price": sum(
                        1 for row in rows if row["chromas_price_after_fee"] != ""
                    ),
                }
            )
            if item_slug == "bat":
                bat_api = item_data
            if item_slug == "heat":
                heat_api = item_data
                heat_rows = rows
            if len(sample_results) < 10:
                points = chromas_points_or_empty(item_data["markets"])
                sample_results.append(
                    {
                        "slug": item_slug,
                        "name": item_data["item"].get("name"),
                        "id": item_data["item"].get("id"),
                        "market_codes": ["chromas"] if points else [],
                        "daily_points": len(points),
                        "date_from": item_start,
                        "date_to": item_end,
                        "sales_points": sum(
                            (point.get("sold", 0) or 0)
                            for point in points
                            if isinstance(point, dict)
                        ),
                    }
                )
        except Exception as exc:
            scan_errors.append(
                {
                    "slug": item_slug,
                    "error": type(exc).__name__ + ": " + str(exc)[:180],
                }
            )
            if isinstance(exc, HTTPError):
                break
            if isinstance(exc, RuntimeError) and str(exc).startswith("Jina Reader "):
                break
            if isinstance(exc, ValueError) and str(exc).startswith("Jina Reader"):
                break
            if isinstance(exc, (URLError, TimeoutError)):
                break

    expected_rows = EXPECTED_WEAPON_COUNT * HISTORY_DAYS
    archive_complete = (
        len(archive_items) == EXPECTED_WEAPON_COUNT
        and len(archive_rows) == expected_rows
        and not scan_errors
        and all(item["days"] == HISTORY_DAYS for item in archive_items)
    )
    if bat_api is None:
        scan_errors.append({"slug": "bat", "error": "BaT item was not fetched"})
    if heat_api is None:
        scan_errors.append({"slug": "heat", "error": "Heat item was not fetched"})
    if not archive_start or not archive_end:
        scan_errors.append({"slug": "archive", "error": "No complete daily date window was fetched"})

    bat_verification: dict = {}
    if bat_api is not None:
        bat_verification = verify_bat_screenshot(bat_api, chromas_fee)
        if not bat_verification["matches_screenshot"]:
            scan_errors.append(
                {"slug": "bat", "error": "2026-11-24 Chroma.gg point does not match screenshot"}
            )

    mapping_report = {
        "robase_total": identity["robase_total"],
        "exact_weapon_matches": identity["exact"],
        "non_weapons_excluded": len(identity["non_weapons"]),
        "missing": identity["missing"],
        "ambiguous": identity["ambiguous"],
        "mapping_complete": not identity["missing"] and not identity["ambiguous"],
        "missing_weapon_archive_slugs": sorted(
            set(weapon_slugs) - {item["robase_slug"] for item in archive_items}
        ),
        "mapping_source": "tools/robase_identity.py with state-branch ROBASE and BloxSwaps catalogs",
    }
    archive_complete = (
        archive_complete
        and not scan_errors
        and len(archive_items) == EXPECTED_WEAPON_COUNT
        and len(archive_rows) == expected_rows
    )
    days_with_sales = sum(item["days_with_sales"] for item in archive_items)
    days_with_price = sum(item["days_with_price"] for item in archive_items)
    archive_summary = {
        "items_archived": len(archive_items),
        "rows": len(archive_rows),
        "expected_rows": expected_rows,
        "complete": archive_complete,
        "missing_archive_slugs": mapping_report["missing_weapon_archive_slugs"],
        "scan_error_count": len(scan_errors),
        "scan_errors": scan_errors[:50],
        "days_with_sales": days_with_sales,
        "days_with_price": days_with_price,
        "schema": [
            "robase_slug",
            "item_id",
            "item_name",
            "date",
            "chromas_sold",
            "chromas_price_after_fee",
        ],
        "price_definition": (
            "ROBASE Chroma.gg daily average after the Chroma.gg fee; blank when no priced "
            "sales; missing dates represented by sold=0 and blank price."
        ),
        "marketplace": "chromas",
        "used_for_active_cash_pricing": False,
    }
    report = {
        "source": "ROBASE",
        "page": "https://r.jina.ai/http://robase.gg/",
        "fetch_transport": "Jina Reader, unauthenticated, 20 requests/minute",
        "chromas_history_window_days": HISTORY_DAYS,
        "source_api_lookback_days": API_LOOKBACK_DAYS,
        "item_api_url": f"{ROOT}/api.php?item={{slug}}&days={API_LOOKBACK_DAYS}",
        "active_price_marketplace": "chromas",
        "fee_percent": round(chromas_fee * 100, 4),
        "archive_start": archive_start,
        "archive_end": archive_end,
        "robase_catalog_items": len(robase_catalog["items"]),
        "weapon_mapping": mapping_report,
        "weapon_daily_archive": {
            "items_archived": len(archive_items),
            "rows": len(archive_rows),
            "expected_rows": expected_rows,
            "complete": archive_complete,
            "price_definition": "ROBASE Chroma.gg daily average after the Chroma.gg fee.",
        },
        "weapon_daily_chromas_archive": {
            "items_archived": len(archive_items),
            "rows": len(archive_rows),
            "expected_rows": expected_rows,
            "complete": archive_complete,
            "marketplace": "chromas",
            "price_definition": (
                "ROBASE Chroma.gg daily average after the Chroma.gg fee; blank when no priced sales."
            ),
        },
        "daily_archive": archive_summary,
        "bat_nov24_screenshot_verification": bat_verification,
        "sample_10_items": sample_results,
        "daily_series": {
            "days": len(heat_rows),
            "days_with_sales": sum(1 for row in heat_rows if row["chromas_sold"]),
            "days_with_price": sum(
                1 for row in heat_rows if row["chromas_price_after_fee"] != ""
            ),
            "marketplace": "chromas",
            "definition": "ROBASE Chroma.gg daily average after the Chroma.gg fee.",
        },
        "item_api_summary": (
            {
                "root_type": type(heat_api).__name__,
                "root_keys": sorted(heat_api.keys()),
                "from": heat_api.get("from"),
                "to": heat_api.get("to"),
                "market_codes": (
                    ["chromas"] if chromas_points_or_empty(heat_api["markets"]) else []
                ),
                "market_point_counts": {
                    "chromas": len(chromas_points_or_empty(heat_api["markets"]))
                },
                "item": heat_api.get("item"),
            }
            if heat_api is not None
            else {}
        ),
        "scan_errors": scan_errors[:50],
    }
    weapon_mapping = identity["bloxswaps_exact_map"]
    _write_outputs(
        output_dir,
        report,
        archive_items,
        archive_rows,
        weapon_mapping,
        heat_api or {"item": {}, "markets": {}},
        heat_rows,
        bat_api or {"item": {}, "markets": {}},
        bat_verification,
    )
    if not archive_complete:
        missing = mapping_report["missing_weapon_archive_slugs"]
        error_summary = "; ".join(
            f"{entry.get('slug', 'unknown')}: {entry.get('error', 'unknown error')}"
            for entry in scan_errors[:8]
            if isinstance(entry, dict)
        )
        raise RuntimeError(
            "Daily weapon archive failed its exact 214-weapon completeness gate: "
            f"items={len(archive_items)}/{EXPECTED_WEAPON_COUNT}, "
            f"rows={len(archive_rows)}/{expected_rows}, "
            f"missing_slugs={len(missing)}, scan_errors={len(scan_errors)}"
            + (f"; samples={error_summary}" if error_summary else "")
        )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--robase-catalog", type=Path, required=True)
    parser.add_argument("--bloxswaps-catalog", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("robase-chart-diagnostics"))
    args = parser.parse_args()
    report = build_daily_archive(
        args.robase_catalog,
        args.bloxswaps_catalog,
        args.output_dir,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
