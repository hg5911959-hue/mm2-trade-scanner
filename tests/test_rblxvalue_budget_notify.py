"""Tests for the durable, no-blind-resend RBLXValue budget warning notifier."""
import json
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

from test_support import IsolatedDataTestCase
from tools.rblxvalue_budget_notify import (
    build_warning_message,
    load_rolling_request_count,
    process_budget_warning,
    persist_git_state,
)


NOW = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)


class BudgetWarningNotifierTests(IsolatedDataTestCase):
    def setUp(self):
        super().setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.ledger = root / "rblxvalue_request_budget.json"
        self.state = root / "rblxvalue_budget_warning.json"
        self.persisted = []

    def write_ledger(self, timestamps, *, updated_at=NOW, limit=30):
        self.ledger.write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": limit,
            "request_timestamps_epoch": timestamps,
            "request_workflows": ["RBLXValue Daily Weapon History"] * len(timestamps),
            "request_counts_by_workflow": {"RBLXValue Daily Weapon History": len(timestamps)},
            "updated_at_utc": updated_at.isoformat(),
        }), encoding="utf-8")

    def process(self, send_message, *, timestamps=None):
        self.write_ledger(
            timestamps if timestamps is not None else [NOW.timestamp() - 10 * i for i in range(24)]
        )
        return process_budget_warning(
            self.ledger,
            self.state,
            now=NOW,
            token="test-token",
            chat_id="test-chat",
            send_message=send_message,
            persist_state=lambda path: self.persisted.append(json.loads(path.read_text(encoding="utf-8"))),
        )

    def test_rolling_count_uses_only_last_24_hours(self):
        stamps = [
            NOW.timestamp() - 86401,
            NOW.timestamp() - 200,
            NOW.timestamp() - 100,
        ]
        self.write_ledger(stamps)
        self.assertEqual(load_rolling_request_count(self.ledger, now=NOW), 2)

    def test_rolling_count_accepts_legacy_hard_limit_ledger(self):
        self.write_ledger([NOW.timestamp() - 5], limit=60)
        self.assertEqual(load_rolling_request_count(self.ledger, now=NOW), 1)

    def test_invalid_budget_limit_fails_closed(self):
        for invalid_limit in (29, 31, 61):
            with self.subTest(limit=invalid_limit):
                self.write_ledger([NOW.timestamp()], limit=invalid_limit)
                with self.assertRaisesRegex(ValueError, "schema"):
                    load_rolling_request_count(self.ledger, now=NOW)

    def test_100_percent_warning_persists_and_is_not_resent_after_restart(self):
        self.write_ledger([NOW.timestamp() - index for index in range(30)], limit=30)
        sent = []

        def send(_token, _chat, message):
            sent.append(message)
            self.assertIn("30/30 normal requests (100%)", message)
            self.assertIn("Emergency reserve remaining: <b>30/30</b>", message)
            return {"ok": True, "result": {"message_id": 777}}

        first = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=send,
            persist_state=lambda path: self.persisted.append(json.loads(path.read_text(encoding="utf-8"))),
        )
        self.assertEqual(first["status"], "sent")
        self.assertEqual(first["bucket"], 100)
        self.assertEqual(len(sent), 1)
        self.assertIsNone(json.loads(self.state.read_text(encoding="utf-8"))["pending"])

        second = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=send, persist_state=lambda _path: None,
        )
        self.assertEqual(second["status"], "not_needed")
        self.assertEqual(len(sent), 1)

    def test_stale_ledger_fails_closed(self):
        self.write_ledger([NOW.timestamp()] * 24, updated_at=NOW - timedelta(hours=37))
        with self.assertRaisesRegex(ValueError, "stale"):
            load_rolling_request_count(self.ledger, now=NOW)

    def test_malformed_or_future_timestamp_fails_closed(self):
        self.write_ledger([NOW.timestamp(), True])
        with self.assertRaises(ValueError):
            load_rolling_request_count(self.ledger, now=NOW)
        self.write_ledger([NOW.timestamp() + 600])
        with self.assertRaisesRegex(ValueError, "timestamp"):
            load_rolling_request_count(self.ledger, now=NOW)

    def test_warning_message_shows_usage_and_remaining_hard_cap_capacity(self):
        message = build_warning_message(39)
        self.assertIn("39/30 normal requests (100%)", message)
        self.assertIn("Emergency reserve remaining: <b>21/30</b>", message)
        self.assertIn("zero live value API requests", message)

    def test_80_percent_warning_persists_pending_before_sending_and_sent_after(self):
        events = []

        def persist(path):
            events.append(("persist", json.loads(path.read_text(encoding="utf-8"))["pending"] is not None))

        def send(_token, _chat, message):
            events.append(("send", json.loads(self.state.read_text(encoding="utf-8"))["pending"] is not None))
            self.assertIn("24/30 normal requests (80%)", message)
            return {"ok": True, "result": {"message_id": 123}}

        self.write_ledger([NOW.timestamp() - index for index in range(24)])
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=send, persist_state=persist,
        )
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["bucket"], 80)
        self.assertEqual(events, [("persist", True), ("send", True), ("persist", False)])
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertIsNone(saved["pending"])
        self.assertEqual(saved["last_warned"]["message_id"], 123)

    def test_same_bucket_is_throttled_after_restart(self):
        self.write_ledger([NOW.timestamp() - index for index in range(24)])
        self.state.write_text(json.dumps({
            "schema_version": 1,
            "last_warned": {"utc_date": NOW.date().isoformat(), "bucket": 80},
            "pending": None,
            "last_failure": None,
        }), encoding="utf-8")
        called = []
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=lambda *_args: called.append(True),
            persist_state=lambda _path: None,
        )
        self.assertEqual(result["status"], "not_needed")
        self.assertEqual(called, [])

    def test_higher_bucket_warns_again_same_day(self):
        self.write_ledger([NOW.timestamp() - index for index in range(27)])
        self.state.write_text(json.dumps({
            "schema_version": 1,
            "last_warned": {"utc_date": NOW.date().isoformat(), "bucket": 80},
            "pending": None,
            "last_failure": None,
        }), encoding="utf-8")
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=lambda *_args: {"ok": True, "result": {"message_id": 124}},
            persist_state=lambda _path: None,
        )
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["bucket"], 90)

    def test_uncertain_send_is_quarantined_and_never_resent(self):
        calls = []
        self.write_ledger([NOW.timestamp() - index for index in range(30)])
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=lambda *_args: (_ for _ in ()).throw(TimeoutError("ambiguous")),
            persist_state=lambda _path: None,
        )
        self.assertEqual(result["status"], "uncertain_quarantined")
        second = process_budget_warning(
            self.ledger, self.state, now=NOW + timedelta(minutes=5),
            token="test-token", chat_id="test-chat",
            send_message=lambda *_args: calls.append(True),
            persist_state=lambda _path: None,
        )
        self.assertEqual(second["status"], "pending_quarantined")
        self.assertEqual(calls, [])

    def test_definite_telegram_rejection_clears_pending_for_safe_retry(self):
        self.write_ledger([NOW.timestamp() - index for index in range(24)])
        first = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=lambda *_args: {"ok": False, "error_code": 400},
            persist_state=lambda _path: None,
        )
        self.assertEqual(first["status"], "definite_failure")
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertIsNone(saved["pending"])
        second = process_budget_warning(
            self.ledger, self.state, now=NOW + timedelta(minutes=5),
            token="test-token", chat_id="test-chat",
            send_message=lambda *_args: {"ok": True, "result": {"message_id": 125}},
            persist_state=lambda _path: None,
        )
        self.assertEqual(second["status"], "sent")

    def test_missing_credentials_do_not_create_pending_state(self):
        self.write_ledger([NOW.timestamp() - index for index in range(24)])
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="", chat_id="test-chat",
            send_message=lambda *_args: self.fail("must not send"),
            persist_state=lambda _path: self.fail("must not persist"),
        )
        self.assertEqual(result["status"], "missing_credentials")
        self.assertFalse(self.state.exists())

    def test_pending_warning_is_committed_before_send_and_sent_state_after(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bare = root / "archive.git"
            archive = root / "archive"
            subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
            subprocess.run(["git", "init", str(archive)], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(archive), "checkout", "-b", "robase-daily-history"],
                check=True, capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(archive), "remote", "add", "origin", str(bare)],
                check=True, capture_output=True,
            )
            state_path = archive / "data" / "rblxvalue_budget_warning.json"
            self.write_ledger([NOW.timestamp() - index for index in range(24)])

            def send(_token, _chat, _message):
                remote = subprocess.run(
                    [
                        "git", "--git-dir", str(bare), "show",
                        "refs/heads/robase-daily-history:data/rblxvalue_budget_warning.json",
                    ],
                    check=True, capture_output=True, text=True,
                )
                pending = json.loads(remote.stdout)
                self.assertIsNotNone(pending["pending"])
                self.assertEqual(pending["pending"]["bucket"], 80)
                return {"ok": True, "result": {"message_id": 126}}

            result = process_budget_warning(
                self.ledger,
                state_path,
                now=NOW,
                token="test-token",
                chat_id="test-chat",
                send_message=send,
                persist_state=lambda path: persist_git_state(path, archive),
            )
            self.assertEqual(result["status"], "sent")
            final = subprocess.run(
                [
                    "git", "--git-dir", str(bare), "show",
                    "refs/heads/robase-daily-history:data/rblxvalue_budget_warning.json",
                ],
                check=True, capture_output=True, text=True,
            )
            saved = json.loads(final.stdout)
            self.assertIsNone(saved["pending"])
            self.assertEqual(saved["last_warned"]["message_id"], 126)

    def test_existing_pending_warning_is_not_replayed(self):
        self.write_ledger([NOW.timestamp() - index for index in range(24)])
        self.state.write_text(json.dumps({
            "schema_version": 1,
            "last_warned": None,
            "pending": {
                "status": "pending",
                "utc_date": NOW.date().isoformat(),
                "bucket": 80,
                "requests_used": 24,
                "attempted_at_utc": NOW.isoformat(),
            },
            "last_failure": None,
        }), encoding="utf-8")
        calls = []
        result = process_budget_warning(
            self.ledger, self.state, now=NOW, token="test-token", chat_id="test-chat",
            send_message=lambda *_args: calls.append(True),
            persist_state=lambda _path: None,
        )
        self.assertEqual(result["status"], "pending_quarantined")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
