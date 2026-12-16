"""Send a throttled RBLXValue budget warning from the secret-isolated workflow.

A pending warning is durably committed before Telegram is called. Ambiguous
Telegram outcomes remain quarantined and are never blindly resent.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tools.budget_warning import budget_state, warn_decision

STATE_SCHEMA_VERSION = 1
MAX_LEDGER_AGE_SECONDS = 36 * 60 * 60
FUTURE_CLOCK_TOLERANCE_SECONDS = 300


def _parse_utc(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"invalid {field}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid {field}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{field} must be UTC-aware")
    return parsed.astimezone(timezone.utc)


def load_rolling_request_count(ledger_path: Path, *, now: datetime) -> int:
    """Validate the persisted ledger and count only timestamps in the last 24h."""
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("RBLXValue request ledger is unavailable or invalid") from exc
    if (
        not isinstance(ledger, dict)
        or isinstance(ledger.get("schema_version"), bool)
        or not isinstance(ledger.get("schema_version"), int)
        or ledger.get("schema_version") != 1
        or ledger.get("window") != "rolling_24_hours"
        or isinstance(ledger.get("limit"), bool)
        or not isinstance(ledger.get("limit"), int)
        or ledger.get("limit") not in (30, 60)
    ):
        raise ValueError("RBLXValue request ledger schema is invalid")
    updated = _parse_utc(ledger.get("updated_at_utc"), "ledger updated_at_utc")
    now_epoch = now.timestamp()
    age = now_epoch - updated.timestamp()
    if age < -FUTURE_CLOCK_TOLERANCE_SECONDS or age > MAX_LEDGER_AGE_SECONDS:
        raise ValueError("RBLXValue request ledger is stale or future-dated")
    timestamps = ledger.get("request_timestamps_epoch")
    if not isinstance(timestamps, list) or len(timestamps) > 60:
        raise ValueError("RBLXValue request timestamp list is invalid")
    rolling_count = 0
    for stamp in timestamps:
        if (
            isinstance(stamp, bool)
            or not isinstance(stamp, (int, float))
            or not math.isfinite(stamp)
            or stamp < 0
            or stamp > now_epoch + FUTURE_CLOCK_TOLERANCE_SECONDS
        ):
            raise ValueError("RBLXValue request timestamp is invalid")
        if stamp >= now_epoch - 86400:
            rolling_count += 1
    return rolling_count


def load_warning_state(state_path: Path) -> dict:
    if not state_path.exists():
        return {
            "schema_version": STATE_SCHEMA_VERSION,
            "last_warned": None,
            "pending": None,
            "last_failure": None,
        }
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("RBLXValue warning state is invalid") from exc
    if (
        not isinstance(state, dict)
        or isinstance(state.get("schema_version"), bool)
        or not isinstance(state.get("schema_version"), int)
        or state.get("schema_version") != STATE_SCHEMA_VERSION
    ):
        raise ValueError("RBLXValue warning state schema is invalid")
    last_warned = state.get("last_warned")
    if last_warned is not None:
        if (
            not isinstance(last_warned, dict)
            or not isinstance(last_warned.get("utc_date"), str)
            or isinstance(last_warned.get("bucket"), bool)
            or not isinstance(last_warned.get("bucket"), int)
            or last_warned.get("bucket") not in (80, 90, 100)
            or (
                "limit" in last_warned
                and (
                    isinstance(last_warned.get("limit"), bool)
                    or not isinstance(last_warned.get("limit"), int)
                    or not 1 <= last_warned.get("limit") <= 60
                )
            )
        ):
            raise ValueError("RBLXValue last-warning record is invalid")
    pending = state.get("pending")
    if pending is not None:
        if (
            not isinstance(pending, dict)
            or pending.get("status") != "pending"
            or not isinstance(pending.get("utc_date"), str)
            or isinstance(pending.get("bucket"), bool)
            or not isinstance(pending.get("bucket"), int)
            or pending.get("bucket") not in (80, 90, 100)
            or isinstance(pending.get("requests_used"), bool)
            or not isinstance(pending.get("requests_used"), int)
            or not 0 <= pending.get("requests_used") <= 60
        ):
            raise ValueError("RBLXValue pending-warning record is invalid")
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "last_warned": last_warned,
        "pending": pending,
        "last_failure": state.get("last_failure"),
    }


def _write_state(state_path: Path, state: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = state_path.with_suffix(state_path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(state_path)


def build_warning_message(requests_used: int) -> str:
    info = budget_state(requests_used)
    if info["state"] == "invalid":
        raise ValueError("cannot compose a warning from an invalid request count")
    return (
        "⚠️ <b>RBLXValue request budget warning</b>\n\n"
        f"Rolling 24-hour usage: <b>{requests_used}/60 ({info['percent_used']}%)</b>\n"
        f"Requests remaining: <b>{info['remaining']}</b>\n\n"
        "Collection stops at 60 requests in any rolling 24-hour window. Older "
        "timestamps age out naturally. The Cash scanner continues using the offline "
        "RBLXValue snapshot and makes zero live value API requests."
    )


def send_telegram_message(token: str, chat_id: str, message: str) -> dict:
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read(65536).decode("utf-8"))
    except HTTPError as exc:
        try:
            result = json.loads(exc.read(65536).decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError("Telegram returned an ambiguous HTTP error") from exc
        if result.get("ok") is not False:
            raise RuntimeError("Telegram HTTP error outcome is ambiguous") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Telegram returned an invalid response")
    return result


def process_budget_warning(
    ledger_path: Path,
    state_path: Path,
    *,
    now: datetime,
    token: str,
    chat_id: str,
    send_message,
    persist_state,
) -> dict:
    """Evaluate, persist a pending send, notify Telegram, and persist the outcome."""
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("now must be UTC-aware")
    requests_used = load_rolling_request_count(ledger_path, now=now)
    state = load_warning_state(state_path)
    if state["pending"] is not None:
        return {
            "status": "pending_quarantined",
            "requests_used": requests_used,
            "reason": "previous Telegram delivery is uncertain; refusing blind resend",
        }
    if not token or not chat_id:
        return {
            "status": "missing_credentials",
            "requests_used": requests_used,
            "reason": "Telegram notification credentials are unavailable",
        }
    utc_date = now.date().isoformat()
    decision = warn_decision(
        requests_used,
        last_warned=state["last_warned"],
        utc_date=utc_date,
    )
    if not decision["send"]:
        return {
            "status": "not_needed",
            "requests_used": requests_used,
            "reason": decision["reason"],
        }

    state["pending"] = {
        "status": "pending",
        "utc_date": utc_date,
        "bucket": decision["bucket"],
        "requests_used": requests_used,
        "attempted_at_utc": now.isoformat(),
    }
    _write_state(state_path, state)
    # The pending record must be durable before the external Telegram call.
    persist_state(state_path)

    try:
        result = send_message(token, chat_id, build_warning_message(requests_used))
    except Exception as exc:
        return {
            "status": "uncertain_quarantined",
            "requests_used": requests_used,
            "reason": type(exc).__name__,
        }

    if isinstance(result, dict) and result.get("ok") is True:
        message = result.get("result")
        message_id = message.get("message_id") if isinstance(message, dict) else None
        if isinstance(message_id, bool) or not isinstance(message_id, int):
            return {
                "status": "uncertain_quarantined",
                "requests_used": requests_used,
                "reason": "accepted response omitted a valid message id",
            }
        state["last_warned"] = {
            "utc_date": utc_date,
            "bucket": decision["bucket"],
            "limit": 60,
            "sent_at_utc": now.isoformat(),
            "message_id": message_id,
            "requests_used": requests_used,
        }
        state["pending"] = None
        _write_state(state_path, state)
        try:
            persist_state(state_path)
        except Exception:
            # The remote pending record remains, preventing a duplicate send.
            return {
                "status": "accepted_state_pending",
                "requests_used": requests_used,
                "message_id": message_id,
                "reason": "Telegram accepted; final sent-state commit failed",
            }
        return {
            "status": "sent",
            "requests_used": requests_used,
            "message_id": message_id,
            "bucket": decision["bucket"],
        }

    if isinstance(result, dict) and result.get("ok") is False:
        state["pending"] = None
        state["last_failure"] = {
            "utc_date": utc_date,
            "bucket": decision["bucket"],
            "failed_at_utc": now.isoformat(),
            "error_code": result.get("error_code"),
        }
        _write_state(state_path, state)
        persist_state(state_path)
        return {
            "status": "definite_failure",
            "requests_used": requests_used,
            "reason": "Telegram explicitly rejected the message",
        }

    return {
        "status": "uncertain_quarantined",
        "requests_used": requests_used,
        "reason": "Telegram response did not confirm acceptance or rejection",
    }


def persist_git_state(state_path: Path, repo_dir: Path) -> None:
    relative = state_path.resolve().relative_to(repo_dir.resolve())
    git = ["git", "-C", str(repo_dir)]
    subprocess.run(git + ["add", "-f", str(relative)], check=True)
    diff = subprocess.run(git + ["diff", "--cached", "--quiet"], check=False)
    if diff.returncode == 0:
        return
    if diff.returncode != 1:
        raise RuntimeError("could not inspect the warning-state Git diff")
    subprocess.run(git + ["config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(
        git + ["config", "user.email", "41898282+users.noreply.github.com"],
        check=True,
    )
    subprocess.run(
        git + ["commit", "-m", "chore: persist RBLXValue budget warning state"],
        check=True,
        capture_output=True,
        text=True,
    )
    for attempt in range(3):
        try:
            subprocess.run(
                git + ["push", "origin", "HEAD:robase-daily-history"],
                check=True,
                capture_output=True,
                text=True,
            )
            return
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            subprocess.run(
                git + [
                    "fetch",
                    "origin",
                    "refs/heads/robase-daily-history:refs/remotes/origin/robase-daily-history",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                git + ["rebase", "refs/remotes/origin/robase-daily-history"],
                check=True,
                capture_output=True,
                text=True,
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--repo-dir", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    try:
        result = process_budget_warning(
            args.ledger,
            args.state,
            now=datetime.now(timezone.utc),
            token=token,
            chat_id=chat_id,
            send_message=send_telegram_message,
            persist_state=lambda path: persist_git_state(path, args.repo_dir),
        )
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"::warning::RBLXValue budget warning was not sent ({type(exc).__name__}).")
        return 0
    print(f"[rblxvalue-budget-warning] status={result['status']}")
    if result["status"] in {"pending_quarantined", "uncertain_quarantined", "accepted_state_pending"}:
        print("::warning::Budget warning delivery is quarantined; no automatic resend will occur.")
    elif result["status"] == "definite_failure":
        print("::warning::Telegram definitely rejected the budget warning; a later run may retry.")
    elif result["status"] == "missing_credentials":
        print("::warning::Telegram credentials are unavailable; no warning was attempted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
