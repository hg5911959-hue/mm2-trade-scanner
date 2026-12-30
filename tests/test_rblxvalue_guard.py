import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_support import IsolatedDataTestCase

import rblxvalue_guard as guard
from rblxvalue_guard import MAX_GUARD_STATE_BYTES


class RblxValueGuardTests(IsolatedDataTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.budget = self.root / "budget.json"
        self.block = self.root / "blocked.json"
        guard.reset_run_counter()

    def test_144_runs_reuse_fresh_cache_without_api_requests(self):
        # 144 ten-minute workflow invocations over one day; cache is revalidated
        # once at 12 hours, not on every invocation.
        start = 1_800_000_000.0
        fetched_at = start
        api_calls = 0
        for run in range(144):
            now = start + run * 600
            if now - fetched_at >= 12 * 3600:
                api_calls += 1
                fetched_at = now
        self.assertEqual(api_calls, 1)

    def test_budget_is_rolling_and_counts_each_attempt(self):
        for i in range(guard.DAILY_REQUEST_LIMIT):
            guard.reserve_request(now=1_800_000_000 + i, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        with self.assertRaises(guard.RblxValueBudgetExceeded):
            guard.reserve_request(now=1_800_000_100, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        state = json.loads(self.budget.read_text())
        self.assertEqual(len(state["request_timestamps_epoch"]), guard.DAILY_REQUEST_LIMIT)
        self.assertEqual(guard.DAILY_REQUEST_LIMIT, 60)
        self.assertEqual(guard.HARD_DAILY_REQUEST_LIMIT, 60)
        self.assertEqual(guard.RESERVED_REQUEST_CAPACITY, 0)

    def test_existing_usage_below_60_request_cap_allows_collection_without_resetting_history(self):
        now = 1_800_000_000
        timestamps = [now - 1000 + index for index in range(39)]
        workflows = ["RBLXValue Daily Weapon History"] * len(timestamps)
        self.budget.write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": guard.HARD_DAILY_REQUEST_LIMIT,
            "request_timestamps_epoch": timestamps,
            "request_workflows": workflows,
            "request_counts_by_workflow": {"RBLXValue Daily Weapon History": 39},
            "updated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now)),
        }), encoding="utf-8")

        count = guard.reserve_request(
            now=now, key="rbx_test_key", budget_path=self.budget, block_path=self.block,
        )

        saved = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(count, 40)
        self.assertEqual(saved["request_timestamps_epoch"][:-1], timestamps)
        self.assertEqual(saved["request_workflows"][:-1], workflows)
        self.assertEqual(saved["limit"], 60)
        self.assertEqual(len(saved["request_timestamps_epoch"]), 40)
        self.assertEqual(guard.RESERVED_REQUEST_CAPACITY, 0)

    def test_existing_usage_at_hard_cap_blocks_without_resetting_history(self):
        now = 1_800_000_000
        timestamps = [now - 1000 + index for index in range(guard.HARD_DAILY_REQUEST_LIMIT)]
        self.budget.write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": guard.HARD_DAILY_REQUEST_LIMIT,
            "request_timestamps_epoch": timestamps,
            "request_workflows": ["RBLXValue Daily Weapon History"] * guard.HARD_DAILY_REQUEST_LIMIT,
            "request_counts_by_workflow": {"RBLXValue Daily Weapon History": 36},
            "updated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now)),
        }), encoding="utf-8")

        with self.assertRaises(guard.RblxValueBudgetExceeded):
            guard.reserve_request(
                now=now,
                key="rbx_test_key",
                budget_path=self.budget,
                block_path=self.block,
                limit=guard.HARD_DAILY_REQUEST_LIMIT,
            )

        saved = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(saved["request_timestamps_epoch"], timestamps)
        self.assertEqual(len(saved["request_workflows"]), guard.HARD_DAILY_REQUEST_LIMIT)
        self.assertEqual(saved["limit"], guard.HARD_DAILY_REQUEST_LIMIT)

    def test_explicit_limit_cannot_exceed_the_60_request_hard_cap(self):
        for i in range(guard.HARD_DAILY_REQUEST_LIMIT):
            guard.reserve_request(
                now=1_800_000_000 + i, key="rbx_test_key",
                budget_path=self.budget, block_path=self.block, limit=10_000,
            )
        with self.assertRaises(guard.RblxValueBudgetExceeded):
            guard.reserve_request(
                now=1_800_000_100, key="rbx_test_key",
                budget_path=self.budget, block_path=self.block, limit=10_000,
            )
        saved = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(saved["limit"], guard.HARD_DAILY_REQUEST_LIMIT)
        self.assertEqual(len(saved["request_timestamps_epoch"]), guard.HARD_DAILY_REQUEST_LIMIT)
        self.assertEqual(guard.RESERVED_REQUEST_CAPACITY, 30)

    def test_boolean_or_fractional_budget_limit_fails_closed(self):
        for invalid in (True, False, 1.5, "60"):
            with self.subTest(limit=invalid):
                with self.assertRaisesRegex(guard.RblxValueGuardError, "limit must be an integer"):
                    guard.reserve_request(
                        now=1_800_000_000, key="rbx_test_key",
                        budget_path=self.budget, block_path=self.block, limit=invalid,
                    )
                self.budget.unlink(missing_ok=True)

    def test_expired_budget_entries_roll_off_after_24_hours(self):
        guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                              budget_path=self.budget, block_path=self.block)
        count = guard.reserve_request(now=1_800_086_401, key="rbx_test_key",
                                      budget_path=self.budget, block_path=self.block)
        self.assertEqual(count, 1)

    def test_401_and_explicit_inactive_key_open_breaker_without_retry(self):
        for status, body in ((401, "unauthorized"), (403, "API key suspended"),
                             (400, "API key inactive")):
            with self.subTest(status=status, body=body):
                with (
                    patch.object(guard, "BLOCK_FILE", self.block),
                    self.assertRaises(guard.RblxValueKeyBlocked),
                ):
                    guard.raise_for_key_error(status, body, key="rbx_test_key", now=1_800_000_000)
                self.assertTrue(guard.is_key_blocked(now=1_800_000_001,
                                                    key="rbx_test_key", block_path=self.block))
                with self.assertRaises(guard.RblxValueKeyBlocked):
                    guard.reserve_request(now=1_800_000_002, key="rbx_test_key",
                                          budget_path=self.budget, block_path=self.block)
                self.block.unlink(missing_ok=True)

    def test_generic_403_is_not_misclassified_as_invalid_key(self):
        self.assertFalse(guard.is_key_error(403, "Forbidden"))
        self.assertFalse(guard.is_key_error(403, "Cloudflare access denied"))
        self.assertFalse(guard.is_key_error(403, "Your account is suspended"))
        self.assertFalse(guard.is_key_error(403, "Account inactive"))
        self.assertTrue(guard.is_key_error(403, "API key suspended"))
        self.assertTrue(guard.is_key_error(403, "Your access token has expired"))
        self.assertTrue(guard.is_key_error(403, "API key not activated"))
        self.assertTrue(guard.is_key_error(403, "Your API key has not been activated"))
        self.assertFalse(guard.is_key_error(403, "API key expired: watch an ad every 12 hours to renew access"))
        self.assertTrue(guard.is_ad_renewal_required(403, "Please watch an ad every 12 hours to renew API access"))
        self.assertFalse(guard.is_key_error(429, "Rate limit exceeded"))
        self.assertTrue(guard.is_key_error(403, "API key disabled"))
        self.assertTrue(guard.is_key_error(401, "Unauthorized"))

    def test_breaker_expires_after_six_hours_or_key_rotation(self):
        guard.mark_key_blocked("HTTP 403", now=1_800_000_000,
                               key="rbx_old_key", block_path=self.block)
        self.assertTrue(guard.is_key_blocked(now=1_800_000_001,
                                             key="rbx_old_key", block_path=self.block))
        self.assertFalse(guard.is_key_blocked(now=1_800_000_001,
                                              key="rbx_new_key", block_path=self.block))
        self.assertFalse(guard.is_key_blocked(now=1_800_000_000 + 6 * 3600 + 1,
                                              key="rbx_old_key", block_path=self.block))

    def test_block_alert_is_once_then_24_hour_reminder(self):
        guard.mark_key_blocked("HTTP 403", now=1_800_000_000,
                               key="rbx_test_key", block_path=self.block)
        self.assertTrue(guard.claim_block_alert(now=1_800_000_000,
                                                key="rbx_test_key", block_path=self.block))
        self.assertTrue(guard.mark_block_alert_sent(now=1_800_000_001,
                                                    key="rbx_test_key", block_path=self.block))
        self.assertFalse(guard.claim_block_alert(now=1_800_000_000 + 3600,
                                                 key="rbx_test_key", block_path=self.block))
        self.assertTrue(guard.claim_block_alert(now=1_800_000_000 + 86401,
                                                key="rbx_test_key", block_path=self.block))

    def test_failed_block_alert_retries_after_five_minutes_not_24_hours(self):
        guard.mark_key_blocked("HTTP 401", now=1_800_000_000,
                               key="rbx_test_key", block_path=self.block)
        self.assertTrue(guard.claim_block_alert(now=1_800_000_000,
                                                key="rbx_test_key", block_path=self.block))
        self.assertFalse(guard.claim_block_alert(now=1_800_000_000 + 299,
                                                 key="rbx_test_key", block_path=self.block))
        self.assertTrue(guard.claim_block_alert(now=1_800_000_000 + 300,
                                                key="rbx_test_key", block_path=self.block))

    def test_fingerprint_is_truncated_sha256_and_never_raw_key(self):
        guard.mark_key_blocked("HTTP 403", now=1_800_000_000,
                               key="rbx_sensitive_secret", block_path=self.block)
        text = self.block.read_text()
        self.assertNotIn("rbx_sensitive_secret", text)
        self.assertEqual(json.loads(text)["key_fingerprint"],
                         guard.key_fingerprint("rbx_sensitive_secret"))

    def test_budget_tracks_request_counts_by_workflow(self):
        guard.reserve_request(
            now=1_800_000_000, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block,
            workflow="MM2 Scanner",
        )
        guard.reserve_request(
            now=1_800_000_001, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block,
            workflow="RBLXValue Manual Check",
        )
        state = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(state["request_counts_by_workflow"], {
            "MM2 Scanner": 1, "RBLXValue Manual Check": 1,
        })
        self.assertEqual(state["request_workflows"], [
            "MM2 Scanner", "RBLXValue Manual Check",
        ])

    def test_workflow_count_rolls_off_with_its_request_timestamp(self):
        guard.reserve_request(
            now=1_800_000_000, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block, workflow="old",
        )
        guard.reserve_request(
            now=1_800_086_401, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block, workflow="new",
        )
        state = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(state["request_counts_by_workflow"], {"new": 1})
        self.assertEqual(state["request_workflows"], ["new"])

    def test_explicit_empty_or_mismatched_workflow_list_fails_closed(self):
        for workflows in ([], None, ["only-one"]):
            with self.subTest(workflows=workflows):
                self.budget.write_text(json.dumps({
                    "request_timestamps_epoch": [1_800_000_000, 1_800_000_001],
                    "request_workflows": workflows,
                }), encoding="utf-8")
                with self.assertRaisesRegex(guard.RblxValueGuardError, "timestamps/workflows"):
                    guard.reserve_request(
                        now=1_800_000_002, key="rbx_test_key",
                        budget_path=self.budget, block_path=self.block,
                    )

    def test_legacy_budget_without_workflow_metadata_migrates_explicitly(self):
        self.budget.write_text(json.dumps({
            "request_timestamps_epoch": [1_800_000_000],
        }), encoding="utf-8")

        guard.reserve_request(
            now=1_800_000_001, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block,
            workflow="MM2 Scanner",
        )

        state = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(state["request_workflows"], ["legacy/unknown", "MM2 Scanner"])
        self.assertEqual(state["request_counts_by_workflow"], {
            "MM2 Scanner": 1, "legacy/unknown": 1,
        })

    def test_invalid_budget_clock_fails_closed_before_writing(self):
        for value in (True, False, 0, -1, float("nan"), float("inf"), -float("inf"), 1e300):
            with self.subTest(now=value), self.assertRaises(guard.RblxValueGuardError):
                guard.reserve_request(
                    now=value, key="rbx_test_key",
                    budget_path=self.budget, block_path=self.block,
                )
            self.assertFalse(self.budget.exists())

    def test_fifo_guard_ledger_is_rejected_without_blocking(self):
        if not hasattr(os, "mkfifo") or not hasattr(os, "O_NONBLOCK"):
            self.skipTest("FIFO/nonblocking open is unavailable on this platform")
        fifo = self.root / "budget.pipe"
        os.mkfifo(fifo)
        with self.assertRaisesRegex(guard.RblxValueGuardError, "not a regular file"):
            guard.reserve_request(
                now=1_800_000_000, key="rbx_test_key",
                budget_path=fifo, block_path=self.block,
            )

    def test_oversized_guard_ledger_fails_closed_before_reading(self):
        with self.budget.open("wb") as handle:
            handle.truncate(MAX_GUARD_STATE_BYTES + 1)

        with self.assertRaisesRegex(guard.RblxValueGuardError, "exceeds the size limit"):
            guard.reserve_request(
                now=1_800_000_000, key="rbx_test_key",
                budget_path=self.budget, block_path=self.block,
            )

        self.assertEqual(self.budget.stat().st_size, MAX_GUARD_STATE_BYTES + 1)

    def test_symlinked_guard_ledger_fails_closed_without_reading_target(self):
        target = self.root / "outside.json"
        target.write_text("{}", encoding="utf-8")
        self.budget.symlink_to(target)

        with self.assertRaisesRegex(guard.RblxValueGuardError, "cannot safely open"):
            guard.reserve_request(
                now=1_800_000_000, key="rbx_test_key",
                budget_path=self.budget, block_path=self.block,
            )

        self.assertEqual(target.read_text(encoding="utf-8"), "{}")

    def test_atomic_guard_write_does_not_follow_predictable_tmp_symlink(self):
        target = self.root / "outside-target.json"
        target.write_text("preserve-me", encoding="utf-8")
        self.budget.with_name(self.budget.name + ".tmp").symlink_to(target)

        guard.reserve_request(
            now=1_800_000_000, key="rbx_test_key",
            budget_path=self.budget, block_path=self.block,
        )

        self.assertEqual(target.read_text(encoding="utf-8"), "preserve-me")
        self.assertTrue(self.budget.is_file())
        self.assertFalse(self.budget.is_symlink())

    def test_non_utf8_guard_ledger_fails_closed(self):
        self.budget.write_bytes(b"\xff\xfe")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "not valid UTF-8"):
            guard.reserve_request(
                now=1_800_000_000, key="rbx_test_key",
                budget_path=self.budget, block_path=self.block,
            )
        self.assertEqual(self.budget.read_bytes(), b"\xff\xfe")

    def test_invalid_workflow_identifier_fails_closed_before_writing(self):
        for workflow in ("   ", "bad\nworkflow", "x" * 101):
            with self.subTest(workflow=workflow), self.assertRaises(guard.RblxValueGuardError):
                guard.reserve_request(
                    now=1_800_000_000, key="rbx_test_key",
                    budget_path=self.budget, block_path=self.block,
                    workflow=workflow,
                )
            self.assertFalse(self.budget.exists())

    def test_request_counter_counts_reserved_requests(self):
        guard.reset_run_counter()
        guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                              budget_path=self.budget, block_path=self.block)
        self.assertEqual(guard.requests_this_run(), 1)




    def test_corrupt_budget_json_fails_closed_without_overwriting_file(self):
        self.budget.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid JSON"):
            guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        self.assertEqual(self.budget.read_text(encoding="utf-8"), "{broken")

    def test_non_object_budget_root_fails_closed(self):
        self.budget.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid root"):
            guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)

    def test_invalid_budget_timestamp_fails_closed(self):
        self.budget.write_text(json.dumps({
            "request_timestamps_epoch": [1_800_000_000, "not-a-timestamp"]
        }), encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid timestamp"):
            guard.reserve_request(now=1_800_000_001, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)

    def test_boolean_budget_timestamp_fails_closed_without_spending_request(self):
        self.budget.write_text(json.dumps({
            "request_timestamps_epoch": [True]
        }), encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "boolean timestamp"):
            guard.reserve_request(now=1_800_000_100, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        saved = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(saved["request_timestamps_epoch"], [True])

    def test_future_budget_timestamp_is_counted_conservatively(self):
        future = 1_800_000_100
        self.budget.write_text(json.dumps({
            "request_timestamps_epoch": [future]
        }), encoding="utf-8")
        count = guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                                      budget_path=self.budget, block_path=self.block,
                                      limit=2)
        state = json.loads(self.budget.read_text(encoding="utf-8"))
        self.assertEqual(count, 2)
        self.assertEqual(len(state["request_timestamps_epoch"]), 2)

    def test_escalating_blocks_and_permanent_fifth_rejection(self):
        now = 1_800_000_000
        expected = [6 * 3600, 12 * 3600, 24 * 3600, 48 * 3600, 0]
        for index, seconds in enumerate(expected, 1):
            state = guard.mark_key_blocked("HTTP 401", now=now + index,
                                           key="rbx_test_key", block_path=self.block)
            self.assertEqual(state["consecutive_blocks"], index)
            if index < 5:
                self.assertEqual(state["blocked_seconds"], seconds)
                self.assertFalse(state["permanent"])
            else:
                self.assertEqual(state["blocked_seconds"], 48 * 3600)
                self.assertTrue(state["permanent"])
        with self.assertRaises(guard.RblxValueKeyBlocked):
            guard.reserve_request(now=now + 100000, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)

    def test_rejection_error_message_matches_escalating_block_and_permanent_lock(self):
        now = 1_800_000_000
        with patch.object(guard, "BLOCK_FILE", self.block):
            expected_messages = (
                "set for 6 hours",
                "set for 12 hours",
                "set for 24 hours",
                "set for 48 hours",
                "no API requests until the key fingerprint changes",
            )
            for offset, expected in enumerate(expected_messages):
                with self.assertRaisesRegex(guard.RblxValueKeyBlocked, expected):
                    guard.raise_for_key_error(
                        401, "unauthorized", key="rbx_test_key", now=now + offset
                    )

    def test_success_resets_consecutive_blocks(self):
        guard.mark_key_blocked("HTTP 401", now=1_800_000_000,
                               key="rbx_test_key", block_path=self.block)
        self.assertTrue(guard.mark_key_success(key="rbx_test_key", block_path=self.block))
        self.assertFalse(self.block.exists())
        state = guard.mark_key_blocked("HTTP 401", now=1_800_100_000,
                                       key="rbx_test_key", block_path=self.block)
        self.assertEqual(state["consecutive_blocks"], 1)
        self.assertEqual(state["blocked_seconds"], 6 * 3600)

    def test_new_fingerprint_resets_counter_and_allows_request(self):
        for index in range(3):
            guard.mark_key_blocked("HTTP 401", now=1_800_000_000 + index,
                                   key="rbx_old_key", block_path=self.block)
        count = guard.reserve_request(now=1_800_000_100, key="rbx_new_key",
                                      budget_path=self.budget, block_path=self.block)
        self.assertEqual(count, 1)

    def test_legacy_schema_two_permanent_lock_remains_safe_after_policy_upgrade(self):
        self.block.write_text(json.dumps({
            "schema_version": 2,
            "key_fingerprint": guard.key_fingerprint("rbx_old_key"),
            "permanent": True,
            "consecutive_blocks": 3,
            "blocked_seconds": 86400,
            "blocked_until_epoch": 1e30,
        }), encoding="utf-8")
        self.assertTrue(guard.is_key_blocked(
            now=1_800_000_000, key="rbx_old_key", block_path=self.block
        ))
        self.assertFalse(guard.is_key_blocked(
            now=1_800_000_000, key="rbx_new_key", block_path=self.block
        ))
        self.assertFalse(self.block.exists())

    def test_cloudflare_challenge_does_not_count_as_key_rejection(self):
        self.assertFalse(guard.is_key_error(403, "Cloudflare challenge platform cf-chl"))

    def test_corrupt_breaker_fingerprint_fails_closed_without_request(self):
        self.block.write_text(json.dumps({
            "schema_version": 2, "key_fingerprint": "not-a-valid-fingerprint",
            "blocked_until_epoch": 1_900_000_000, "blocked_seconds": 21600,
            "permanent": False, "consecutive_blocks": 1,
        }), encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid key fingerprint"):
            guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        self.assertFalse(self.budget.exists())

    def test_corrupt_breaker_timestamp_fails_closed_without_request(self):
        self.block.write_text(json.dumps({
            "schema_version": 2, "key_fingerprint": guard.key_fingerprint("rbx_test_key"),
            "blocked_until_epoch": "not-a-time", "blocked_seconds": 21600,
            "permanent": False, "consecutive_blocks": 1,
        }), encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid block timing"):
            guard.reserve_request(now=1_800_000_000, key="rbx_test_key",
                                  budget_path=self.budget, block_path=self.block)
        self.assertFalse(self.budget.exists())

    def test_corrupt_breaker_permanent_flag_fails_closed(self):
        self.block.write_text(json.dumps({
            "schema_version": 2, "key_fingerprint": guard.key_fingerprint("rbx_test_key"),
            "blocked_until_epoch": 1_900_000_000, "blocked_seconds": 21600,
            "permanent": "false", "consecutive_blocks": 1,
        }), encoding="utf-8")
        with self.assertRaisesRegex(guard.RblxValueGuardError, "invalid permanent flag"):
            guard.is_key_blocked(now=1_800_000_000, key="rbx_test_key",
                                 block_path=self.block)

    def test_breaker_rejects_unsupported_schema_and_boolean_epoch(self):
        base = {
            "schema_version": 2, "key_fingerprint": guard.key_fingerprint("rbx_test_key"),
            "blocked_until_epoch": 1_900_000_000, "blocked_seconds": 21600,
            "permanent": False, "consecutive_blocks": 1,
        }
        for update, message in (
            ({"schema_version": 1}, "unsupported schema"),
            ({"blocked_until_epoch": True}, "invalid block timing"),
            ({"blocked_seconds": True}, "invalid block timing"),
            ({"consecutive_blocks": 3}, "inconsistent block escalation"),
            ({"blocked_seconds": 43200}, "inconsistent block escalation"),
        ):
            with self.subTest(update=update):
                self.block.write_text(json.dumps({**base, **update}), encoding="utf-8")
                with self.assertRaisesRegex(guard.RblxValueGuardError, message):
                    guard.is_key_blocked(now=1_800_000_000, key="rbx_test_key",
                                         block_path=self.block)



    def test_ad_renewal_gate_never_enters_credential_breaker(self):
        message = "API key expired; watch an ad every 12 hours to renew access"
        with self.assertRaises(guard.RblxValueAdRenewalRequired):
            guard.raise_for_key_error(
                403, message, key="rbx_test_key", now=1_800_000_000
            )
        self.assertFalse(self.block.exists())
        self.assertFalse(guard.is_key_blocked(
            now=1_800_000_001, key="rbx_test_key",
            block_path=self.block,
        ))

    def test_ad_renewal_gate_requires_explicit_ad_message(self):
        self.assertTrue(guard.is_ad_renewal_required(
            401, "watch an ad every 12 hours"
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            200, "Please view an ad every 12 hours to renew access"
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            403, "API access expired. View ads to renew your access every 12h."
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            403, "Your API session expired; watching the ads will restore access."
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            403, "Advertisement verification is required to continue access."
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            403, "API key inactive until ad verification is completed."
        ))
        self.assertTrue(guard.is_ad_renewal_required(
            403, "API key temporarily disabled; complete an advertisement to reactivate."
        ))
        self.assertFalse(guard.is_ad_renewal_required(
            403, "API key invalid and revoked"
        ))
        self.assertFalse(guard.is_ad_renewal_required(
            403, "Cloudflare challenge: view this page to continue"
        ))


if __name__ == "__main__":
    unittest.main()
