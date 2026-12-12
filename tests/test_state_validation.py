import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from test_support import IsolatedDataTestCase

from tools.validate_state import validate_checkpoint_state, validate_state


class StateValidationTests(IsolatedDataTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def _write_valid_state(self):
        (self.root / "supreme_values.json").write_text(json.dumps({
            "schema_version": 4,
            "fetched_at": 1_800_000_000,
            "pages": {"0": {"items": [{"id": "1"}]}},
            "values": {"item": {"name": "Item", "value": 1}},
        }), encoding="utf-8")
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "limit": 60,
            "request_timestamps_epoch": [1_800_000_000],
        }), encoding="utf-8")
        (self.root / "rblxvalue_key_health.json").write_text(json.dumps({
            "key_fingerprint": "a" * 16,
            "last_attempt_at_epoch": 1_800_000_000,
            "last_success_at_epoch": 1_800_000_000,
        }), encoding="utf-8")
        with sqlite3.connect(self.root / "market_history.sqlite3") as db:
            db.executescript("""
                CREATE TABLE market_snapshots (
                    id INTEGER PRIMARY KEY, captured_at_utc TEXT NOT NULL,
                    snapshot_hash TEXT NOT NULL, item_count INTEGER NOT NULL,
                    source TEXT NOT NULL
                );
                CREATE TABLE market_values (
                    snapshot_id INTEGER NOT NULL, item_key TEXT NOT NULL,
                    item_name TEXT NOT NULL, slug TEXT, category TEXT, item_type TEXT,
                    supreme_value REAL, secondary_value REAL, difference_percent REAL,
                    confidence TEXT NOT NULL, stability TEXT
                );
                CREATE TABLE listings (
                    listing_id TEXT PRIMARY KEY, source TEXT NOT NULL,
                    source_id TEXT NOT NULL, owner_name TEXT, owner_url TEXT,
                    listing_url TEXT, first_seen_at_utc TEXT, last_seen_at_utc TEXT NOT NULL,
                    give_items_json TEXT NOT NULL, receive_items_json TEXT NOT NULL,
                    content_hash TEXT NOT NULL
                );
                CREATE TABLE opportunities (
                    opportunity_id TEXT PRIMARY KEY, listing_id TEXT NOT NULL,
                    source TEXT NOT NULL, detected_at_utc TEXT NOT NULL,
                    give_total REAL, receive_total REAL, profit REAL, margin_percent REAL,
                    listing_url TEXT, details_json TEXT NOT NULL
                );
            """)


    def test_api_safety_ledger_rejects_symlinked_file(self):
        from tools.validate_state import validate_api_safety_state
        target = self.root / "outside.json"
        target.write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [],
        }), encoding="utf-8")
        (self.root / "rblxvalue_request_budget.json").symlink_to(target)
        errors = validate_api_safety_state(self.root)
        self.assertTrue(any("symlink paths" in error for error in errors))
        self.assertTrue(any("unsafe" in error for error in errors))

    def test_api_safety_ledger_rejects_oversized_file_before_json_parse(self):
        from tools.validate_state import (
            MAX_API_SAFETY_FILE_BYTES,
            validate_api_safety_state,
        )
        path = self.root / "rblxvalue_request_budget.json"
        with path.open("wb") as handle:
            handle.truncate(MAX_API_SAFETY_FILE_BYTES + 1)
        errors = validate_api_safety_state(self.root)
        self.assertTrue(any("oversized" in error for error in errors))


    def test_public_state_rejects_symlink_only_directory(self):
        with tempfile.TemporaryDirectory() as outside:
            (self.root / "linked-directory").symlink_to(outside, target_is_directory=True)
            errors = validate_state(self.root)
        self.assertTrue(any("symlink paths" in error for error in errors))

    def test_full_state_rejects_symlink_paths(self):
        target = self.root / "outside.json"
        target.write_text("{}", encoding="utf-8")
        (self.root / "linked.json").symlink_to(target)
        self.assertTrue(any("symlink paths" in error for error in validate_state(self.root)))

    def test_full_state_rejects_oversized_json(self):
        from tools.validate_state import MAX_STATE_JSON_BYTES
        path = self.root / "oversized.json"
        with path.open("wb") as handle:
            handle.truncate(MAX_STATE_JSON_BYTES + 1)
        self.assertTrue(any("oversized" in error for error in validate_state(self.root)))

    def test_api_safety_ledger_validates_independently_of_scan_cache(self):
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [1_800_000_000],
        }), encoding="utf-8")
        (self.root / "api_key_blocked.json").write_text(json.dumps({
            "schema_version": 2,
            "key_fingerprint": "a" * 16,
            "permanent": False,
            "consecutive_blocks": 1,
            "blocked_seconds": 21600,
            "blocked_until_epoch": 1_800_021_600,
        }), encoding="utf-8")
        from tools.validate_state import validate_api_safety_state
        self.assertEqual(validate_api_safety_state(self.root), [])

    def test_api_safety_ledger_accepts_48_hour_and_permanent_fifth_rejection_states(self):
        from tools.validate_state import validate_api_safety_state

        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [],
            "request_workflows": [],
        }), encoding="utf-8")
        for consecutive, permanent, until in (
            (4, False, 1_800_172_800),
            (5, True, 1e30),
        ):
            (self.root / "api_key_blocked.json").write_text(json.dumps({
                "schema_version": 3,
                "key_fingerprint": "b" * 16,
                "permanent": permanent,
                "consecutive_blocks": consecutive,
                "blocked_seconds": 172800,
                "blocked_until_epoch": until,
            }), encoding="utf-8")
            with self.subTest(consecutive=consecutive):
                self.assertEqual(validate_api_safety_state(self.root), [])

    def test_api_safety_ledger_accepts_legacy_permanent_schema_two_state(self):
        from tools.validate_state import validate_api_safety_state

        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [],
            "request_workflows": [],
        }), encoding="utf-8")
        (self.root / "api_key_blocked.json").write_text(json.dumps({
            "schema_version": 2,
            "key_fingerprint": "c" * 16,
            "permanent": True,
            "consecutive_blocks": 3,
            "blocked_seconds": 86400,
            "blocked_until_epoch": 1e30,
        }), encoding="utf-8")
        self.assertEqual(validate_api_safety_state(self.root), [])

    def test_api_safety_ledger_rejects_boolean_timestamp_and_bad_breaker(self):
        from tools.validate_state import validate_api_safety_state
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [True],
        }), encoding="utf-8")
        (self.root / "api_key_blocked.json").write_text(json.dumps({
            "schema_version": 2,
            "key_fingerprint": "a" * 16,
            "permanent": False,
            "consecutive_blocks": True,
            "blocked_seconds": 21600,
            "blocked_until_epoch": 1_800_021_600,
        }), encoding="utf-8")
        errors = validate_api_safety_state(self.root)
        self.assertTrue(any("budget timestamps" in error for error in errors))
        self.assertTrue(any("breaker timing" in error for error in errors))

    def test_invalid_api_key_breaker_blocks_full_state_persistence(self):
        from tools.validate_state import validate_state
        self._write_valid_state()
        (self.root / "api_key_blocked.json").write_text(json.dumps({
            "schema_version": 2,
            "key_fingerprint": "a" * 16,
            "permanent": False,
            "consecutive_blocks": True,
            "blocked_seconds": 21600,
            "blocked_until_epoch": 1_800_021_600,
        }), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("breaker timing or schema" in error for error in errors))

    def test_api_safety_ledger_rejects_unexpected_files_and_oversized_budget(self):
        from tools.validate_state import validate_api_safety_state
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 60,
            "request_timestamps_epoch": [1_800_000_000] * 61,
        }), encoding="utf-8")
        (self.root / "private.json").write_text("{}", encoding="utf-8")
        errors = validate_api_safety_state(self.root)
        self.assertTrue(any("unexpected files" in error for error in errors))
        self.assertTrue(any("budget timestamps" in error for error in errors))

    def test_telegram_uncertain_context_requires_trusted_links_and_valid_schema(self):
        self._write_valid_state()
        (self.root / "telegram_uncertain_context.json").write_text(json.dumps({
            "version": 1,
            "details": {
                "stable-id": {
                    "source_ad_id": "post-123",
                    "listing_url": "https://bloxswaps.com/trade-mm2?ad=post-123",
                    "owner_url": "https://bloxswaps.com/fr/users/12345",
                    "source": "bloxswaps",
                    "delivery_path": "digest",
                    "attempted_at_utc": "2026-11-23T15:00:00+00:00",
                }
            },
        }), encoding="utf-8")
        self.assertEqual(validate_state(self.root, require_cache=True), [])

        context = json.loads((self.root / "telegram_uncertain_context.json").read_text(encoding="utf-8"))
        context["details"]["stable-id"]["listing_url"] = "https://attacker.example/collect"
        (self.root / "telegram_uncertain_context.json").write_text(json.dumps(context), encoding="utf-8")
        self.assertTrue(any(
            "uncertain-delivery context contains an unsafe link" in error
            for error in validate_state(self.root, require_cache=True)
        ))
        context["details"]["stable-id"]["listing_url"] = (
            "https://user@bloxswaps.com:8443/trade-mm2?ad=post-123"
        )
        (self.root / "telegram_uncertain_context.json").write_text(json.dumps(context), encoding="utf-8")
        self.assertTrue(any(
            "uncertain-delivery context contains an unsafe link" in error
            for error in validate_state(self.root, require_cache=True)
        ))

    def test_telegram_uncertain_context_rejects_invalid_version_and_delivery_path(self):
        self._write_valid_state()
        (self.root / "telegram_uncertain_context.json").write_text(json.dumps({
            "version": 2, "details": {}
        }), encoding="utf-8")
        self.assertTrue(any(
            "uncertain-delivery context root" in error
            for error in validate_state(self.root, require_cache=True)
        ))

    def test_valid_state_passes_strict_success_validation(self):
        self._write_valid_state()
        self.assertEqual(validate_state(self.root, require_cache=True), [])

    def test_missing_cache_is_allowed_only_for_failed_or_cold_start_run(self):
        self.assertEqual(validate_state(self.root), [])
        self.assertIn("successful scan is missing supreme_values.json",
                      validate_state(self.root, require_cache=True))

    def test_corrupt_json_blocks_persistence(self):
        (self.root / "failure_state.json").write_text("{broken", encoding="utf-8")
        self.assertTrue(any("invalid JSON" in error for error in validate_state(self.root)))

    def test_boolean_cache_timestamp_is_rejected(self):
        self._write_valid_state()
        cache = json.loads((self.root / "supreme_values.json").read_text(encoding="utf-8"))
        cache["fetched_at"] = True
        (self.root / "supreme_values.json").write_text(json.dumps(cache), encoding="utf-8")
        self.assertTrue(any("fetched_at" in error for error in validate_state(self.root)))

    def test_optional_state_roots_must_be_objects(self):
        self._write_valid_state()
        for filename in (
            "metrics.json",
            "rblxvalue_request_budget.json",
            "rblxvalue_key_health.json",
        ):
            with self.subTest(filename=filename):
                path = self.root / filename
                original = path.read_text(encoding="utf-8") if path.exists() else None
                path.write_text("[]", encoding="utf-8")
                errors = validate_state(self.root, require_cache=True)
                self.assertTrue(errors, filename)
                if original is not None:
                    path.write_text(original, encoding="utf-8")
                else:
                    path.unlink()

    def test_boolean_metrics_counters_and_budget_limits_are_rejected(self):
        self._write_valid_state()
        (self.root / "metrics.json").write_text(json.dumps({
            "2026-11-14": {"scans": True}
        }), encoding="utf-8")
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "limit": True,
            "request_timestamps_epoch": [1_800_000_000],
        }), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("metrics contains an invalid counter" in error for error in errors))
        self.assertTrue(any("request budget limit is invalid" in error for error in errors))

    def test_boolean_pending_attempts_are_rejected(self):
        self._write_valid_state()
        (self.root / "pending_recheck_schedule.json").write_text(json.dumps({
            "version": 1,
            "schedule": {
                "ad-1": {
                    "attempts": True,
                    "next_check_at": 1_800_000_000,
                    "reason": "deferred_offer",
                }
            },
        }), encoding="utf-8")
        self.assertTrue(any(
            "pending recheck schedule counter" in error
            for error in validate_state(self.root, require_cache=True)
        ))

    def test_invalid_supreme_cache_blocks_persistence(self):
        (self.root / "supreme_values.json").write_text(json.dumps({
            "schema_version": 99, "fetched_at": "bad", "pages": {}, "values": {},
        }), encoding="utf-8")
        errors = validate_state(self.root)
        self.assertTrue(any("schema version" in error for error in errors))
        self.assertTrue(any("fetched_at" in error for error in errors))

    def test_public_dashboard_history_accepts_only_the_public_cash_schema(self):
        from tools.public_dashboard_history import PublicDashboardHistory

        database = self.root / "public_dashboard_history.sqlite3"
        history = PublicDashboardHistory(database)
        listing = {
            "id": "stable-id",
            "source": "bloxswaps",
            "source_ad_id": "post-123",
            "url": "https://bloxswaps.com/trade-mm2?ad=post-123",
            "give_items": [{"name": "Bat", "quantity": 1}],
            "receive_items": [{"name": "Candy", "quantity": 2}],
            "valuation_mode": "cash",
        }
        history.record_listings([listing])
        history.record_opportunity({
            "listing": listing,
            "cash_profit_worst": 2.5,
            "give_total": 10.0,
            "receive_total": 12.5,
            "margin": 25.0,
        })
        self.assertEqual(validate_state(self.root), [])

        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE market_values (item_name TEXT, supreme_value REAL)")
        self.assertTrue(any(
            "unexpected or missing tables" in error for error in validate_state(self.root)
        ))
        with sqlite3.connect(database) as db:
            db.execute("DROP TABLE market_values")
            db.execute("ALTER TABLE listings ADD COLUMN private_blob TEXT")
        self.assertTrue(any(
            "unexpected or incomplete schema" in error for error in validate_state(self.root)
        ))

    def test_corrupt_sqlite_database_blocks_persistence(self):
        (self.root / "market_history.sqlite3").write_text("not a database", encoding="utf-8")
        self.assertTrue(any("corrupt" in error for error in validate_state(self.root)))

    def test_incomplete_sqlite_table_schema_blocks_persistence(self):
        self._write_valid_state()
        with sqlite3.connect(self.root / "market_history.sqlite3") as db:
            db.execute("DROP TABLE market_values")
            db.execute("CREATE TABLE market_values (id INTEGER PRIMARY KEY)")
        self.assertTrue(any(
            "incomplete schema: market_values" in error
            for error in validate_state(self.root, require_cache=True)
        ))

    def test_full_state_validator_rejects_budget_above_hard_ceiling(self):
        self._write_valid_state()
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "schema_version": 1,
            "window": "rolling_24_hours",
            "limit": 61,
            "request_timestamps_epoch": [1_800_000_000],
        }), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("request budget limit is invalid" in error for error in errors))

    def test_boolean_budget_timestamp_is_rejected(self):
        self._write_valid_state()
        (self.root / "rblxvalue_request_budget.json").write_text(json.dumps({
            "limit": 60,
            "request_timestamps_epoch": [True],
        }), encoding="utf-8")
        self.assertTrue(any(
            "request budget contains an invalid timestamp" in error
            for error in validate_state(self.root, require_cache=True)
        ))

    def test_private_discord_messages_are_rejected(self):
        (self.root / "discord_messages.json").write_text('{"messages":[]}', encoding="utf-8")
        self.assertTrue(any("private Discord" in error for error in validate_state(self.root)))

    def test_pending_retry_reason_must_be_a_known_value(self):
        self._write_valid_state()
        for reason in ("invented_reason", ["not", "a", "string"]):
            with self.subTest(reason=reason):
                (self.root / "pending_recheck_schedule.json").write_text(json.dumps({
                    "version": 1,
                    "schedule": {
                        "ad-1": {
                            "attempts": 0,
                            "next_check_at": 1_800_000_000,
                            "reason": reason,
                        }
                    },
                }), encoding="utf-8")
                errors = validate_state(self.root, require_cache=True)
                self.assertTrue(any("pending recheck schedule counter" in error for error in errors))

    def test_valid_pending_retry_reason_passes_state_validation(self):
        self._write_valid_state()
        (self.root / "pending_recheck_schedule.json").write_text(json.dumps({
            "version": 1,
            "schedule": {
                "ad-1": {
                    "attempts": 0,
                    "next_check_at": 1_800_000_000,
                    "reason": "deferred_offer",
                }
            },
        }), encoding="utf-8")
        self.assertEqual(validate_state(self.root, require_cache=True), [])

    def test_metrics_cash_blocker_maps_are_validated(self):
        self._write_valid_state()
        (self.root / "metrics.json").write_text(json.dumps({
            "2026-11-14": {
                "cash_blockers": {"spirit": 2},
                "cash_blocker_groups": {"bat|spirit": 1},
                "watch_index_size": 5784,
                "oldest_watch_age_minutes": 1439,
                "feed_age_at_alert_seconds_total": 172800,
                "feed_age_at_alert_samples": 1,
                "scanner_observed_to_alert_seconds_total": 86400,
                "scanner_observed_to_alert_samples": 1,
            }
        }), encoding="utf-8")
        freshness = {
            "schema_version": 1,
            "window_days": 7,
            "records": [{
                "listing_id": "trade-1",
                "source_ad_id": "post-1",
                "feed_first_seen_at_utc": "2026-12-10T00:00:00+00:00",
                "scanner_first_seen_at_utc": "2026-12-11T00:00:00+00:00",
                "alerted_at_utc": "2026-12-12T00:00:00+00:00",
                "feed_age_at_alert_seconds": 172800,
                "scanner_observed_to_alert_seconds": 86400,
            }],
        }
        (self.root / "alert_freshness.json").write_text(json.dumps(freshness), encoding="utf-8")
        self.assertEqual(validate_state(self.root, require_cache=True), [])
        (self.root / "metrics.json").write_text(json.dumps({
            "2026-11-14": {"cash_blockers": {"Bad Name": True}}
        }), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("cash blocker counters" in error for error in errors))
        (self.root / "metrics.json").write_text(json.dumps({
            "2026-11-14": {"watch_index_size": -1}
        }), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("invalid counter" in error for error in errors))
        freshness["records"][0]["profit_cash_usd"] = 12.0
        (self.root / "alert_freshness.json").write_text(json.dumps(freshness), encoding="utf-8")
        errors = validate_state(self.root, require_cache=True)
        self.assertTrue(any("disallowed fields" in error for error in errors))

    def test_unfinished_atomic_write_blocks_persistence(self):
        (self.root / "seen_ads.json.tmp").write_text("{}", encoding="utf-8")
        self.assertTrue(any("temporary file" in error for error in validate_state(self.root)))


    def _write_valid_checkpoints(self):
        import time

        now = time.time()
        docs = {
            "alerted.json": {"version": 2, "alerted": ["trade-1"]},
            "telegram_uncertain.json": {
                "version": 2, "ids": ["trade-2"], "created_at": {"trade-2": now - 10},
            },
            "telegram_uncertain_context.json": {
                "version": 1,
                "details": {
                    "trade-2": {
                        "source_ad_id": "ad-2",
                        "listing_url": "https://bloxswaps.com/trade/ad-2",
                        "owner_url": "https://bloxswaps.com/user/trader",
                        "source": "bloxswaps",
                        "delivery_path": "individual",
                        "attempted_at_utc": "2026-12-11T18:00:00+00:00",
                    }
                },
            },
            "seen_ads.json": {"version": 1, "updated_at": "2026-12-11T18:00:00+00:00", "ad_ids": ["ad-1"]},
            "pending_recheck.json": {"version": 1, "pending": {"ad-2": now - 10}},
            "pending_recheck_schedule.json": {
                "version": 1,
                "schedule": {
                    "ad-2": {
                        "attempts": 1,
                        "next_check_at": now + 300,
                        "reason": "feed_timestamp_missing",
                    }
                },
            },
            "first_seen_ads.json": {
                "version": 1,
                "updated_at": "2026-12-11T18:00:00+00:00",
                "first_seen": {"ad-1": "2026-12-11T17:00:00+00:00"},
            },
            "watch_ads.json": {
                "version": 1,
                "ads": {"ad-1": {"created_at": now - 100, "updated_at": now - 10}},
            },
            "maintenance_alerts.json": {"telegram-preflight": now - 30},
            "alert_freshness.json": {
                "schema_version": 1,
                "window_days": 7,
                "records": [{
                    "listing_id": "trade-1",
                    "source_ad_id": "ad-1",
                    "feed_first_seen_at_utc": "2026-12-10T00:00:00+00:00",
                    "scanner_first_seen_at_utc": "2026-12-11T00:00:00+00:00",
                    "alerted_at_utc": "2026-12-12T00:00:00+00:00",
                    "feed_age_at_alert_seconds": 172800,
                    "scanner_observed_to_alert_seconds": 86400,
                }],
            },
        }
        for name, document in docs.items():
            (self.root / name).write_text(json.dumps(document), encoding="utf-8")

    def test_failed_scan_checkpoint_subset_passes_without_market_cache(self):
        self._write_valid_checkpoints()
        self.assertEqual(validate_checkpoint_state(self.root), [])

    def test_failed_scan_checkpoint_validator_rejects_market_and_unknown_files(self):
        self._write_valid_checkpoints()
        (self.root / "robase_prices.json").write_text("{}", encoding="utf-8")
        errors = validate_checkpoint_state(self.root)
        self.assertTrue(any("unexpected files" in error for error in errors))

    def test_failed_scan_checkpoint_validator_rejects_nested_directories(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "alerted.json").write_text(
            json.dumps({"version": 2, "alerted": ["trade-1"]}),
            encoding="utf-8",
        )
        self.assertTrue(any(
            "nested directories" in error for error in validate_checkpoint_state(self.root)
        ))

    def test_failed_scan_checkpoint_validator_rejects_symlinks(self):
        self._write_valid_checkpoints()
        target = self.root / "outside.json"
        target.write_text("{}", encoding="utf-8")
        (self.root / "alerted.json").unlink()
        (self.root / "alerted.json").symlink_to(target)
        errors = validate_checkpoint_state(self.root)
        self.assertTrue(any("symlink" in error for error in errors))

    def test_failed_scan_checkpoint_validator_rejects_corrupt_dedupe_and_uncertain_state(self):
        self._write_valid_checkpoints()
        (self.root / "alerted.json").write_text(
            json.dumps({"version": 2, "alerted": ["trade-1", ""]}),
            encoding="utf-8",
        )
        (self.root / "telegram_uncertain.json").write_text(
            json.dumps({"version": 2, "ids": ["trade-2"], "created_at": {"trade-2": True}}),
            encoding="utf-8",
        )
        errors = validate_checkpoint_state(self.root)
        self.assertTrue(any("alerted checkpoint" in error for error in errors))
        self.assertTrue(any("uncertain-delivery checkpoint timestamps" in error for error in errors))

    def test_failed_scan_checkpoint_validator_rejects_invalid_last_alerted_cash_profit(self):
        self._write_valid_checkpoints()
        watch_path = self.root / "watch_ads.json"
        watch = json.loads(watch_path.read_text(encoding="utf-8"))
        watch["ads"]["ad-1"]["last_alerted_cash_profit_usd"] = True
        watch["ads"]["ad-1"]["last_alerted_content_hash"] = "old-hash"
        watch_path.write_text(json.dumps(watch), encoding="utf-8")
        self.assertTrue(any(
            "watch-window checkpoint" in error
            for error in validate_checkpoint_state(self.root)
        ))

    def test_failed_scan_checkpoint_validator_rejects_future_watch_timestamps(self):
        self._write_valid_checkpoints()
        import time

        future = time.time() + 3600
        (self.root / "watch_ads.json").write_text(json.dumps({
            "version": 1,
            "ads": {"ad-1": {"created_at": future, "updated_at": future}},
        }), encoding="utf-8")
        self.assertTrue(any(
            "watch-window checkpoint" in error for error in validate_checkpoint_state(self.root)
        ))

    def test_failed_scan_checkpoint_validator_rejects_private_uncertain_context(self):
        self._write_valid_checkpoints()
        (self.root / "telegram_uncertain_context.json").write_text(json.dumps({
            "version": 1,
            "details": {
                "trade-2": {
                    "source_ad_id": "ad-2",
                    "listing_url": "",
                    "owner_url": "",
                    "source": "discord",
                    "delivery_path": "individual",
                    "attempted_at_utc": "2026-12-11T18:00:00+00:00",
                }
            },
        }), encoding="utf-8")
        self.assertTrue(any(
            "non-BloxSwaps" in error for error in validate_checkpoint_state(self.root)
        ))

    def test_failed_scan_checkpoint_validator_rejects_last_success_and_cache_files(self):
        (self.root / "last_successful_scan.json").write_text("{}", encoding="utf-8")
        (self.root / "market_history.sqlite3").write_text("not copied", encoding="utf-8")
        errors = validate_checkpoint_state(self.root)
        self.assertTrue(any("unexpected files" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
