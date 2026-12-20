"""Read-only MM2 cross-market candidate scanner."""
from __future__ import annotations
import argparse, json, math, os, re, sys, tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

BLOXVIEW_URL = "https://bloxview.net/api/v1/items.json"
BLOXVIEW_LICENSE = "https://bloxview.net/api-terms"
BLOXVIEW_ATTRIBUTION = "Prices by BloxView (https://bloxview.net)"
PRICE_BASIS = "chromas_gg_7d_price"
MIN_COMPLETED_SALES = 3
MIN_GROSS_SPREAD_USD = 2.00
MAX_SNAPSHOT_AGE = timedelta(minutes=40)
MAX_ITEM_AGE = timedelta(minutes=40)
MAX_BLOXVIEW_AGE = timedelta(hours=2)
MAX_FUTURE_SKEW = timedelta(minutes=5)
MIN_FETCH_INTERVAL_SECONDS = 300
DEFAULT_SNAPSHOT = Path("data/robase_prices.json")
DEFAULT_CACHE = Path("data/bloxview_items_cache.json")
DEFAULT_OUTPUT = Path("market_sniper_report.json")

def _parse_utc(value):
    if not isinstance(value, str) or not value:
        raise ValueError("timestamp must be a non-empty ISO-8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(UTC)

def _finite_positive(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value > 0

def _normalized_name(value):
    text = re.sub(r"\bchroma\b", " ", str(value or "").casefold())
    return re.sub(r"[^a-z0-9]+", "", text)

def _weapon_kind(row):
    slug = str(row.get("og_image_slug") or row.get("bloxswaps_slug") or "").casefold()
    if "knife" in slug or slug.endswith(("-k", "_k")) or re.search(r"[-_]k(?:[-_]|$)", slug):
        return "knife"
    if "gun" in slug or slug.endswith(("-g", "_g")) or re.search(r"[-_]g(?:[-_]|$)", slug):
        return "gun"
    return None

def _atomic_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise

def load_bloxview(cache_path, *, fetch, now):
    cached = None
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    if isinstance(cached, dict) and isinstance(cached.get("payload"), dict):
        try:
            cached_at = _parse_utc(cached.get("cached_at_utc"))
            if 0 <= (now - cached_at).total_seconds() < MIN_FETCH_INTERVAL_SECONDS:
                return cached["payload"]
        except (TypeError, ValueError):
            pass
    if not fetch:
        if isinstance(cached, dict) and isinstance(cached.get("payload"), dict):
            return cached["payload"]
        raise ValueError("BloxView cache is missing; run with --fetch")
    request = Request(BLOXVIEW_URL, headers={"User-Agent": "MM2-Market-Sniper/1.0", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=25) as response:
            if response.status != 200:
                raise ValueError(f"BloxView returned HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"BloxView fetch failed: {type(exc).__name__}") from exc
    if not isinstance(payload, dict):
        raise ValueError("BloxView response root must be an object")
    _atomic_json(cache_path, {"cached_at_utc": now.isoformat().replace("+00:00", "Z"), "payload": payload})
    return payload

def validate_sources(snapshot, market, now):
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 6:
        raise ValueError("unsupported ROBASE snapshot schema")
    if (snapshot.get("catalog_complete") is not True or snapshot.get("catalog_expected_count") != 222
        or not isinstance(snapshot.get("items"), list) or len(snapshot["items"]) != 222
        or snapshot.get("price_basis") != PRICE_BASIS):
        raise ValueError("ROBASE snapshot is incomplete or not chromas.gg Price (7d)")
    fetched = _parse_utc(snapshot.get("fetched_at_utc"))
    if now - fetched > MAX_SNAPSHOT_AGE or fetched - now > MAX_FUTURE_SKEW:
        raise ValueError("ROBASE snapshot is stale or future-dated")
    if not isinstance(market, dict) or market.get("game") != "mm2" or market.get("license") != BLOXVIEW_LICENSE or not isinstance(market.get("items"), list):
        raise ValueError("BloxView response identity/license is invalid")
    updated = _parse_utc(market.get("updatedAt"))
    if now - updated > MAX_BLOXVIEW_AGE or updated - now > MAX_FUTURE_SKEW:
        raise ValueError("BloxView data is stale or future-dated")
    return snapshot["items"], market["items"]

def scan_market(snapshot, market, *, now=None):
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() != timedelta(0):
        raise ValueError("now must be UTC")
    robase_rows, market_rows = validate_sources(snapshot, market, current)
    candidates = []
    diagnostics = {"robase_rows": len(robase_rows), "bloxview_rows": len(market_rows),
        "eligible_robase_rows": 0, "low_sample_or_missing_price": 0, "stale_item_rows": 0,
        "identity_unmatched_or_ambiguous": 0, "matched_rows": 0, "positive_spreads": 0,
        "qualified_spreads": 0}
    for row in robase_rows:
        if not isinstance(row, dict) or row.get("status") != "verified":
            diagnostics["low_sample_or_missing_price"] += 1
            continue
        sales, price = row.get("selected_marketplace_sold_7d"), row.get("cash_price_usd")
        if (row.get("selected_marketplace") != "chromas.gg" or row.get("price_window_days") != 7
            or type(sales) is not int or sales < MIN_COMPLETED_SALES or not _finite_positive(price)
            or row.get("price_basis") != PRICE_BASIS):
            diagnostics["low_sample_or_missing_price"] += 1
            continue
        try:
            checked = _parse_utc(row.get("last_checked_at_utc"))
        except (TypeError, ValueError):
            diagnostics["stale_item_rows"] += 1
            continue
        if current - checked > MAX_ITEM_AGE or checked - current > MAX_FUTURE_SKEW:
            diagnostics["stale_item_rows"] += 1
            continue
        kind = _weapon_kind(row)
        if not kind:
            diagnostics["identity_unmatched_or_ambiguous"] += 1
            continue
        diagnostics["eligible_robase_rows"] += 1
        is_chroma = str(row.get("robase_category") or "").casefold() == "chroma"
        matches = [item for item in market_rows if isinstance(item, dict)
            and _normalized_name(item.get("name")) == _normalized_name(row.get("name"))
            and item.get("kind") == kind and item.get("chroma") is is_chroma]
        if len(matches) != 1:
            diagnostics["identity_unmatched_or_ambiguous"] += 1
            continue
        item = matches[0]
        diagnostics["matched_rows"] += 1
        lowest = (item.get("lowest") or {}).get("usd")
        if not isinstance(lowest, dict) or not _finite_positive(lowest.get("price")):
            continue
        site = str(lowest.get("site") or "").strip().casefold()
        site_row = (item.get("sites") or {}).get(site)
        url = site_row.get("url") if isinstance(site_row, dict) else None
        parsed_url = urlsplit(str(url or ""))
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            continue
        buy_price, seller_proceeds = float(lowest["price"]), float(price)
        spread = round(seller_proceeds - buy_price, 2)
        if spread <= 0:
            continue
        diagnostics["positive_spreads"] += 1
        qualifies = spread >= MIN_GROSS_SPREAD_USD
        if qualifies:
            diagnostics["qualified_spreads"] += 1
        candidates.append({"item": str(row.get("name")), "buy_price_usd": round(buy_price, 2),
            "buy_site": site, "buy_url": url, "chroma_7d_seller_proceeds_usd": round(seller_proceeds, 2),
            "chroma_7d_completed_sales": sales, "gross_spread_before_external_costs_usd": spread,
            "gross_spread_percent": round(spread / buy_price * 100, 2),
            "signal": "REVIEW" if qualifies else "WATCH", "status": "manual_verification_required",
            "same_marketplace_reference": site == "chromas", "bloxview_item_url": item.get("url")})
    candidates.sort(key=lambda entry: (entry["signal"] == "REVIEW", entry["gross_spread_before_external_costs_usd"]), reverse=True)
    return {"generated_at_utc": current.isoformat().replace("+00:00", "Z"),
        "sources": {"buy_listing_data": "BloxView public API", "sell_reference": "ROBASE chromas.gg Price (7d) only",
            "bloxview_attribution": BLOXVIEW_ATTRIBUTION, "bloxview_updated_at": market.get("updatedAt"),
            "robase_fetched_at": snapshot.get("fetched_at_utc")},
        "rules": {"minimum_completed_sales": MIN_COMPLETED_SALES, "minimum_gross_spread_usd": MIN_GROSS_SPREAD_USD,
            "cash_exit_basis": PRICE_BASIS, "external_fees_and_withdrawal_costs_included": False,
            "guaranteed_or_executable_profit": False, "zero_capital_execution_possible": False},
        "diagnostics": diagnostics, "candidates": candidates,
        "notice": "Research leads only. BloxView prices are asking prices; ROBASE is a 7-day seller-proceeds reference. Confirm exact item, live checkout cost, delivery, fees, withdrawal, and current Chroma availability before any transaction. This report does not establish executable profit and does not create capital."}

def render_markdown(report):
    dollar = chr(36)
    lines = ["# MM2 Market Sniper", "", f"Generated: {report['generated_at_utc']}", "",
        "Sources: BloxView public listings; ROBASE chromas.gg Price (7d) seller proceeds.",
        report["sources"]["bloxview_attribution"], "", "## Candidates", "",
        "| Signal | Item | Buy | Site | Chroma 7d proceeds | Gross spread | Sales |",
        "|---|---|---:|---|---:|---:|---:|"]
    for item in report["candidates"]:
        lines.append(f"| {item['signal']} | {item['item']} | {dollar}{item['buy_price_usd']:.2f} | {item['buy_site']} | {dollar}{item['chroma_7d_seller_proceeds_usd']:.2f} | {dollar}{item['gross_spread_before_external_costs_usd']:.2f} | {item['chroma_7d_completed_sales']} |")
    if not report["candidates"]:
        lines.append("| — | No verified positive spreads | — | — | — | — | — |")
    lines.extend(["", "## Diagnostics", "", json.dumps(report["diagnostics"], indent=2), "", report["notice"], ""])
    return "\n".join(lines)

def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only MM2 cross-market candidate scanner")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fetch", action="store_true", help="fetch BloxView API (max once per 5 minutes)")
    args = parser.parse_args(argv)
    try:
        now = datetime.now(UTC)
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        market = load_bloxview(args.cache, fetch=args.fetch, now=now)
        report = scan_market(snapshot, market, now=now)
        _atomic_json(args.output, report)
        args.output.with_suffix(".md").write_text(render_markdown(report), encoding="utf-8")
        print(json.dumps({"output": str(args.output), **report["diagnostics"]}, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"[market-sniper] withheld: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
