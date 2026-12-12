"""Build a compact weekly Telegram health report using standard library only."""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tools.cash_market import load_robase_price_catalog
from tools.next_to_verify import format_blockers
from tools.preflight import collect_preflight_checks
from tools.scanner_config import CONFIG
from tools.telegram_transport import TELEGRAM_OPENER

DATA_DIR = Path("data")

def build_report(metrics, discord_status=None, key_state=None, daily_limit=60, now=None, cash_summary=None, blocker_summary=None, preflight_checks=None, ineligible_summary=None):
    current = now or datetime.now(UTC)
    days = [(current.date() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    rows = [metrics.get(day, {}) for day in days]
    scans = sum(int(row.get("scans", 0)) for row in rows)
    failures = sum(int(row.get("scan_failures", 0)) for row in rows)
    sent = sum(int(row.get("alerts_sent", 0)) for row in rows)
    deferred = sum(int(row.get("alerts_deferred", 0)) for row in rows)
    requests = sum(int(row.get("rblxvalue_requests", 0)) for row in rows)
    success = 100.0 * max(0, scans - failures) / scans if scans else 0.0
    today = metrics.get(current.date().isoformat(), {})
    blocked = bool(key_state and (key_state.get("permanent") or float(key_state.get("blocked_until_epoch", 0) or 0) > current.timestamp()))
    key_label = "permanently blocked" if key_state and key_state.get("permanent") else ("blocked" if blocked else "not blocked")
    stale = bool(discord_status is None or discord_status.get("stale", True))
    trend = " | ".join(f"{day[5:]}:{int(metrics.get(day, {}).get('alerts_sent', 0))}" for day in days)
    feed_age_total = sum(int(row.get("feed_age_at_alert_seconds_total", 0)) for row in rows)
    feed_age_samples = sum(int(row.get("feed_age_at_alert_samples", 0)) for row in rows)
    scanner_age_total = sum(int(row.get("scanner_observed_to_alert_seconds_total", 0)) for row in rows)
    scanner_age_samples = sum(int(row.get("scanner_observed_to_alert_samples", 0)) for row in rows)

    def format_age(seconds):
        value = max(0, int(round(seconds)))
        days, remainder = divmod(value, 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes, secs = divmod(remainder, 60)
        if days:
            return f"{days}d {hours}h"
        if hours:
            return f"{hours}h {minutes}m"
        if minutes:
            return f"{minutes}m {secs}s"
        return f"{secs}s"

    if feed_age_samples or scanner_age_samples:
        offer_age_summary = (
            f"Alert age (7d): avg feed age "
            f"{format_age(feed_age_total / feed_age_samples) if feed_age_samples else 'unknown'} "
            f"(n={feed_age_samples}); avg scanner-observed delay "
            f"{format_age(scanner_age_total / scanner_age_samples) if scanner_age_samples else 'unknown'} "
            f"(n={scanner_age_samples}); per-alert seconds in history.csv"
        )
    else:
        offer_age_summary = "Alert age (7d): unavailable (no verified samples)"
    watch_samples = [
        (day, int(metrics[day]["watch_index_size"]))
        for day in days
        if isinstance(metrics.get(day), dict)
        and type(metrics[day].get("watch_index_size")) is int
        and metrics[day]["watch_index_size"] >= 0
    ]
    if watch_samples:
        first_watch, last_watch = watch_samples[0][1], watch_samples[-1][1]
        growth = last_watch - first_watch
        growth_label = f"+{growth}" if growth >= 0 else str(growth)
        watch_summary = (
            f"Watch index: {first_watch:,} -> {last_watch:,} ({growth_label} over sampled days); "
            f"daily peak: {max(value for _day, value in watch_samples):,}"
        )
        oldest_minutes = metrics[watch_samples[-1][0]].get("oldest_watch_age_minutes")
        if type(oldest_minutes) is int and oldest_minutes > 0:
            watch_summary += f"; oldest watched offer: {oldest_minutes / 60:.1f}h"
    else:
        watch_summary = "Watch index growth: unavailable (no daily samples)"
    return ("MM2 Market Intelligence — weekly report\n"
            f"Scan success: {success:.1f}% ({max(0, scans-failures)}/{scans})\n"
            f"Alerts sent: {sent} | deferred: {deferred}\n"
            f"RBLXValue requests today: {int(today.get('rblxvalue_requests', 0))}/{daily_limit}; "
            f"7-day total: {requests}\n"
            f"Key state: {key_label}\n"
            f"Discord manual import: {'STALE / missing' if stale else 'fresh'}\n"
            f"Cash prices: {cash_summary or 'catalogue unavailable'}\n"
            f"Last 7 days alerts: {trend}\n"
            f"{watch_summary}"
            f"\n{offer_age_summary}"
            + (f"\n\n{blocker_summary}" if blocker_summary else "")
            + (f"\n\n{ineligible_summary}" if ineligible_summary else "")
            + ("\n\nPreflight checks: " + "; ".join(preflight_checks) if preflight_checks else "\n\nPreflight checks: PASS"))



def build_ineligible_weapon_summary(cash_catalog, weapon_identity_map, min_sales=3):
    """List exact mapped weapons blocked by the live Chroma 7D price/sample gates."""
    if type(min_sales) is not int or min_sales < 1:
        raise ValueError("min_sales must be a positive integer")
    items = (cash_catalog or {}).get("items_by_slug")
    if (
        (cash_catalog or {}).get("expected_count") != 222
        or not isinstance(items, dict)
        or len(items) != 222
        or not isinstance(weapon_identity_map, dict)
        or len(weapon_identity_map) != 214
    ):
        raise RuntimeError("weapon eligibility requires the complete 222-item catalogue and 214-item identity map")

    no_price = []
    low_sales = []
    not_verified = []
    seen_slugs = set()
    for identity in weapon_identity_map.values():
        if not isinstance(identity, dict) or identity.get("bloxswaps_type") not in {"knife", "gun"}:
            raise RuntimeError("weapon identity map contains an invalid weapon entry")
        slug = str(identity.get("robase_slug") or "").strip().casefold()
        if not slug or slug in seen_slugs or slug not in items:
            raise RuntimeError("weapon identity map contains a missing or duplicate ROBASE slug")
        seen_slugs.add(slug)
        row = items[slug]
        name = str(identity.get("robase_name") or row.get("name") or slug).strip()
        price = row.get("cash_price_usd")
        selected = row.get("selected_marketplace")
        sales = row.get("price_sample_count")
        if selected is None or price is None:
            no_price.append(name)
        elif type(sales) is not int or sales < 0:
            raise RuntimeError("weapon price sample count is invalid")
        elif sales < min_sales:
            low_sales.append(f"{name} ({sales}/{min_sales} sales)")
        elif row.get("status") != "verified":
            not_verified.append(name)

    if len(seen_slugs) != 214:
        raise RuntimeError("weapon identity map did not resolve exactly 214 unique catalogue rows")
    groups = []
    if no_price:
        groups.append(f"No Chroma.gg Price (7d) ({len(no_price)}): " + ", ".join(sorted(no_price)))
    if low_sales:
        groups.append(f"Fewer than {min_sales} completed sales ({len(low_sales)}): " + ", ".join(sorted(low_sales)))
    if not_verified:
        groups.append(f"Price not currently verified ({len(not_verified)}): " + ", ".join(sorted(not_verified)))
    eligible = 214 - len(no_price) - len(low_sales) - len(not_verified)
    return (
        f"Weapon cash eligibility: {eligible}/214 eligible; "
        f"{len(no_price) + len(low_sales) + len(not_verified)} ineligible.\n"
        + ("\n".join(groups) if groups else "No ineligible mapped weapons.")
    )


def send_report(report, *, token, chat):
    """Send a weekly report and require Telegram's explicit API success."""
    if not token or not chat:
        raise RuntimeError("Telegram credentials are not configured")
    body = urllib.parse.urlencode({"chat_id": chat, "text": report}).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=body
    )
    with TELEGRAM_OPENER.open(request, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError("Telegram report delivery failed")
        try:
            result = json.loads(response.read(65536).decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError("Telegram report returned an invalid response") from None
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise RuntimeError("Telegram API rejected weekly report delivery")
    return True


def main():
    data = DATA_DIR
    try: metrics = json.loads((data / "metrics.json").read_text(encoding="utf-8"))
    except FileNotFoundError: metrics = {}
    except (OSError, ValueError): metrics = {}
    try: discord = json.loads((data / "discord_manual_status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): discord = None
    try: key = json.loads((data / "api_key_blocked.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): key = None
    cash_filter = os.environ.get("CASH_FILTER", "false").strip().casefold() in {"1", "true", "yes", "on"}
    cash_summary = "catalogue unavailable"
    blocker_summary = None
    ineligible_summary = None
    if not cash_filter:
        cash_summary = "not included in this weekly report (production scanner remains cash-first)"
    else:
        try:
            cash = load_robase_price_catalog(
                data / "robase_prices.json"
            )
            cash_summary = (
                f"verified={cash['verified_count']}/{cash['expected_count']}, "
                f"oldest_verified_at={cash['oldest_verified_at'] or 'none'}"
            )
            blocker_summary = format_blockers(metrics, cash, limit=10)
            try:
                identity_map = json.loads((data / "weapon_identity_map.json").read_text(encoding="utf-8"))
                ineligible_summary = build_ineligible_weapon_summary(cash, identity_map)
            except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
                ineligible_summary = f"Weapon cash eligibility breakdown unavailable ({type(exc).__name__})."
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError) as exc:
            cash_summary = f"unavailable ({type(exc).__name__})"
            blocker_summary = "Cash-price blocker ranking unavailable."
    try:
        preflight_checks = collect_preflight_checks(data_dir=data, env=os.environ)["checks"]
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError) as exc:
        preflight_checks = ["preflight unavailable (" + type(exc).__name__ + ")"]
    report = build_report(
        metrics, discord, key, CONFIG.rblxvalue_daily_request_limit,
        cash_summary=cash_summary, blocker_summary=blocker_summary,
        preflight_checks=preflight_checks, ineligible_summary=ineligible_summary,
    )
    print("[weekly-report] " + report.replace("\n", " | "))
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    send_report(report, token=token, chat=chat)

if __name__ == "__main__":
    main()
