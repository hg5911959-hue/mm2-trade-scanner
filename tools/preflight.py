"""Fail-safe preflight checks for the MM2 cash-first scanner."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from tools.cash_market import load_robase_price_catalog
from tools.telegram_transport import TELEGRAM_OPENER

MAINTENANCE_FILE = Path("data/maintenance_alerts.json")
BREAKER_FILE = Path("data/api_key_blocked.json")


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _state_branch_readable():
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--exit-code", "origin", "refs/heads/state"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def check_telegram_connection(*, env=None):
    """Verify bot authentication and target-chat access without sending a message."""
    environment = os.environ if env is None else env
    token = str(environment.get("TELEGRAM_BOT_TOKEN", "")).strip()
    chat = str(environment.get("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not chat:
        return ["Telegram credentials are missing"]

    chat_type = "unknown"
    for method, params, failure in (
        ("getMe", {}, "Telegram bot authentication check could not be completed"),
        ("getChat", {"chat_id": chat}, "Telegram target-chat check could not be completed"),
    ):
        url = f"https://api.telegram.org/bot{token}/{method}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"Accept": "application/json"})

        # Telegram/network edges can fail transiently. Retry one transport,
        # timeout, malformed-JSON, or 5xx failure before raising a warning.
        # Explicit auth, access-denied, and rate-limit responses are not retried.
        for attempt in range(2):
            try:
                with TELEGRAM_OPENER.open(request, timeout=10) as response:
                    status = response.status
                    raw_payload = response.read(8192)
                payload = json.loads(raw_payload.decode("utf-8"))
                if status != 200:
                    description = (
                        payload.get("description", "")
                        if isinstance(payload, dict)
                        else ""
                    )
                    if method == "getMe" and status == 401:
                        return ["Telegram bot token is invalid or revoked (HTTP 401 Unauthorized)"]
                    if method == "getChat" and status in {400, 403}:
                        return ["Telegram bot cannot access the configured target chat (HTTP " + str(status) + ")"]
                    if status == 429:
                        return ["Telegram Bot API rate limit reached during preflight (HTTP 429)"]
                    if 500 <= status < 600 and attempt == 0:
                        time.sleep(0.5)
                        continue
                    return [failure + " (HTTP " + str(status) + ")" + (
                        ": " + description[:120] if description else ""
                    )]
                if not isinstance(payload, dict) or payload.get("ok") is not True:
                    description = (
                        payload.get("description", "")
                        if isinstance(payload, dict)
                        else ""
                    )
                    if method == "getMe" and str(description).casefold() == "unauthorized":
                        return ["Telegram bot token is invalid or revoked (Unauthorized)"]
                    return [failure + (": " + str(description)[:120] if description else "")]
                if method == "getChat":
                    result = payload.get("result")
                    candidate = result.get("type") if isinstance(result, dict) else None
                    if candidate in {"private", "group", "supergroup", "channel"}:
                        chat_type = candidate
                break
            except urllib.error.HTTPError as exc:
                # HTTPError is also a URLError; classify it first without ever
                # logging its URL, which contains the bot token.
                if method == "getMe" and exc.code == 401:
                    return ["Telegram bot token is invalid or revoked (HTTP 401 Unauthorized)"]
                if method == "getChat" and exc.code in {400, 403}:
                    return ["Telegram bot cannot access the configured target chat (HTTP " + str(exc.code) + ")"]
                if exc.code == 429:
                    return ["Telegram Bot API rate limit reached during preflight (HTTP 429)"]
                if 500 <= exc.code < 600 and attempt == 0:
                    time.sleep(0.5)
                    continue
                return [failure + " (HTTP " + str(exc.code) + ")"]
            except (OSError, TimeoutError, ValueError, urllib.error.URLError):
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                return [f"{failure} (network, timeout, or invalid JSON response)"]

    # Export only a fixed, non-identifying chat type. Never write chat IDs,
    # usernames, titles, or other Telegram account metadata to workflow outputs.
    output_path = str(environment.get("GITHUB_OUTPUT", "")).strip()
    if output_path:
        try:
            with open(output_path, "a", encoding="utf-8") as output:
                output.write(f"telegram_chat_type={chat_type}\n")
        except OSError:
            print("[preflight] Safe Telegram chat-type export unavailable; conservative rate limit will be used.")
    print(f"[preflight] Telegram getMe/getChat passed; target_type={chat_type}; no message was sent.")
    return []

def collect_preflight_checks(data_dir="data", *, env=None, now=None,
                             state_checker=None, catalog_path=None):
    environment = os.environ if env is None else env
    root = Path(data_dir)
    current = now or datetime.now(UTC)
    checks = []
    try:
        minimum = int(environment.get("CASH_MIN_VERIFIED_ROWS", "8"))
        if minimum < 0:
            raise ValueError
    except (TypeError, ValueError):
        minimum = 8
        checks.append("CASH_MIN_VERIFIED_ROWS is invalid")

    cash_filter = environment.get("CASH_FILTER", "false").strip().casefold() in {"1", "true", "yes", "on"}
    fresh = None
    if cash_filter:
        try:
            snapshot_path = catalog_path or root / "robase_prices.json"
            catalog = load_robase_price_catalog(
                snapshot_path, int(environment.get("CASH_MAX_AGE_DAYS", "1")), now=current,
            )
            fresh = catalog["cash_eligible_count"]
            if fresh < minimum:
                checks.append("fresh cash-eligible ROBASE prices (at least 3 Sold (7d)): " + str(fresh) + " / " + str(minimum))
        except (OSError, ValueError, RuntimeError, TypeError):
            fresh = 0
            checks.append("ROBASE cash-price snapshot unavailable or invalid")

    breaker = _read_json(root / BREAKER_FILE.name)
    if breaker is not None:
        blocked = bool(
            isinstance(breaker, dict)
            and (breaker.get("permanent") is True
                 or (isinstance(breaker.get("blocked_until_epoch"), (int, float))
                     and not isinstance(breaker.get("blocked_until_epoch"), bool)
                     and breaker["blocked_until_epoch"] > current.timestamp()))
        )
        if blocked:
            checks.append("RBLXValue API key is blocked")
    elif (root / BREAKER_FILE.name).exists():
        checks.append("RBLXValue breaker state is unreadable")

    if not environment.get("TELEGRAM_BOT_TOKEN") or not environment.get("TELEGRAM_CHAT_ID"):
        checks.append("Telegram credentials are missing")
    elif environment.get("TELEGRAM_PREFLIGHT_CHECK", "false").strip().casefold() in {"1", "true", "yes", "on"}:
        checks.extend(check_telegram_connection(env=environment))

    checker = state_checker or _state_branch_readable
    try:
        readable = bool(checker())
    except Exception:  # noqa: BLE001 - state-check failures must fail closed
        readable = False
    if not readable:
        checks.append("state branch is unreadable")

    return {
        "checks": checks,
        "fresh_verified_rows": fresh,
        "minimum_verified_rows": minimum,
        "expiring_within_3_days": catalog.get("expiring_within_3_days", 0) if cash_filter and "catalog" in locals() else 0,
    }


def _atomic_json(path, data):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=target.name + ".", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(data, handle, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def send_daily_notice(checks, *, data_dir="data", env=None, now=None):
    if not checks:
        return False
    environment = os.environ if env is None else env
    token = environment.get("TELEGRAM_BOT_TOKEN", "")
    chat = environment.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        return False
    current = now or datetime.now(UTC)
    path = Path(data_dir) / MAINTENANCE_FILE.name
    state = _read_json(path) or {}
    if not isinstance(state, dict):
        state = {}
    last = state.get("preflight-daily")
    if (
        isinstance(last, (int, float))
        and not isinstance(last, bool)
        and datetime.fromtimestamp(last, UTC).date() == current.date()
    ):
        return False
    message = "MM2 PREFLIGHT WARNING\n" + "\n".join("- " + check for check in checks)
    body = urllib.parse.urlencode({"chat_id": chat, "text": message}).encode()
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + token + "/sendMessage", data=body
    )
    try:
        with TELEGRAM_OPENER.open(request, timeout=15) as response:
            if response.status != 200:
                return False
            result = json.loads(response.read(4096).decode("utf-8"))
            if not isinstance(result, dict) or result.get("ok") is not True:
                return False
        state["preflight-daily"] = current.timestamp()
        _atomic_json(path, state)
        return True
    except (OSError, TimeoutError, ValueError) as exc:
        print("[preflight] Telegram notice failed: " + type(exc).__name__)
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warn", action="store_true", help="report failures but keep the scan workflow running")
    args = parser.parse_args(argv)
    result = collect_preflight_checks()
    if result["checks"]:
        for check in result["checks"]:
            print("[preflight] FAIL: " + check)
        if args.warn:
            notices_enabled = os.environ.get(
                "PREFLIGHT_SEND_NOTICES", "true"
            ).strip().casefold() in {"1", "true", "yes", "on"}
            if notices_enabled:
                send_daily_notice(result["checks"])
            else:
                print("[preflight] Telegram notice suppressed for dry-run execution")
            return 0
        return 1
    print("[preflight] PASS: all configured checks are healthy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
