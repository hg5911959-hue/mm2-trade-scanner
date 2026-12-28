"""Regression coverage for the default-off cash filter."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import scanner
from tools import weekly_report
from test_support import IsolatedDataTestCase



class CashListingFreshnessTests(IsolatedDataTestCase):
    def test_cash_listing_requires_a_recent_valid_feed_refresh(self):
        now = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc).timestamp()
        fresh = {"posted_at": "2026-11-25T09:30:00Z"}
        stale = {"posted_at": "2026-11-25T08:59:59Z"}
        future = {"posted_at": "2026-11-25T10:02:00Z"}
        self.assertTrue(scanner.cash_listing_is_fresh(fresh, now=now, max_age_seconds=3600))
        self.assertFalse(scanner.cash_listing_is_fresh(stale, now=now, max_age_seconds=3600))
        self.assertFalse(scanner.cash_listing_is_fresh(future, now=now, max_age_seconds=3600))
        self.assertFalse(scanner.cash_listing_is_fresh({}, now=now, max_age_seconds=3600))
        self.assertFalse(scanner.cash_listing_is_fresh(None, now=now, max_age_seconds=3600))

    def test_cash_qualification_rejects_stale_offers(self):
        now = datetime.now(timezone.utc)
        base = {
            "manual_review": False,
            "cash_estimate_only": False,
            "cash_price_basis": "chromas.gg Price (7d)",
            "cash_profit_worst": 5.0,
            "margin": 10.0,
            "give_total_max": 50.0,
            "listing": {"posted_at": now.isoformat()},
        }
        self.assertTrue(scanner.qualifies_cash(base))
        stale = dict(base, listing={"posted_at": "2026-11-20T00:00:00Z"})
        self.assertFalse(scanner.qualifies_cash(stale))
        missing = dict(base, listing={})
        self.assertFalse(scanner.qualifies_cash(missing))

    def test_two_dollar_profit_qualifies_without_an_unapproved_five_percent_margin_floor(self):
        now = datetime.now(timezone.utc)
        result = {
            "manual_review": False,
            "cash_estimate_only": False,
            "cash_price_basis": "chromas.gg Price (7d)",
            "cash_profit_worst": 2.0,
            "margin": 2.0,
            "give_total_max": 100.0,
            "listing": {"posted_at": now.isoformat()},
        }
        with patch.object(scanner, "CASH_MIN_MARGIN_PERCENT", 0.0):
            self.assertTrue(scanner.qualifies_cash(result))
            below_threshold = dict(result, cash_profit_worst=1.99, margin=1.99)
            self.assertFalse(scanner.qualifies_cash(below_threshold))

    def test_watch_fingerprint_ignores_timestamp_only_refresh(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
            "posted_at": "2026-11-25T09:00:00Z",
        }
        cash_catalog = {"items_by_slug": {}}
        before = scanner.listing_watch_fingerprints(listing, {}, cash_catalog=cash_catalog)[0]
        refreshed = dict(listing, posted_at="2026-11-25T09:30:00Z")
        after = scanner.listing_watch_fingerprints(refreshed, {}, cash_catalog=cash_catalog)[0]
        self.assertEqual(before, after)

    def test_watch_fingerprint_still_changes_when_offer_quantity_changes(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
            "posted_at": "2026-11-25T09:00:00Z",
        }
        cash_catalog = {"items_by_slug": {}}
        before = scanner.listing_watch_fingerprints(listing, {}, cash_catalog=cash_catalog)[0]
        materially_changed = {
            **listing,
            "give_items": [{"name": "Knife A", "quantity": 2}],
        }
        after = scanner.listing_watch_fingerprints(
            materially_changed, {}, cash_catalog=cash_catalog
        )[0]
        self.assertNotEqual(before, after)


    def test_watch_entry_persists_confirmed_cash_profit_and_preserves_it_on_refresh(self):
        listing = {
            "source_ad_id": "post-123",
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        state = {}
        with patch.object(scanner, "save_watch_state"):
            scanner.update_watch_entry(
                state,
                listing,
                {},
                cash_catalog={"items_by_slug": {}},
                cash_profit_worst=3.25,
                alerted=True,
            )
            self.assertEqual(
                state["post-123"]["last_alerted_cash_profit_usd"],
                3.25,
            )
            self.assertTrue(state["post-123"]["last_alerted_content_hash"])
            scanner.update_watch_entry(
                state,
                {
                    **listing,
                    "give_items": [{"name": "Knife A", "quantity": 2}],
                },
                {},
                cash_catalog={"items_by_slug": {}},
            )
        self.assertEqual(
            state["post-123"]["last_alerted_cash_profit_usd"],
            3.25,
        )
        self.assertTrue(state["post-123"]["last_alerted_content_hash"])

    def test_legacy_watch_refresh_seeds_last_observed_content_as_alert_baseline(self):
        listing = {
            "source_ad_id": "post-legacy",
            "give_items": [{"name": "Knife A", "quantity": 2}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        state = {
            "post-legacy": {
                "content_hash": "legacy-last-observed-content",
                "values_hash": "legacy-values",
                "cash_source_version": 2,
            }
        }
        with patch.object(scanner, "save_watch_state"):
            scanner.update_watch_entry(
                state,
                listing,
                {},
                cash_catalog={"items_by_slug": {}},
            )
        self.assertEqual(
            state["post-legacy"]["last_alerted_content_hash"],
            "legacy-last-observed-content",
        )

    def test_watch_entry_rejects_invalid_confirmed_cash_profit(self):
        listing = {
            "source_ad_id": "post-123",
            "give_items": [],
            "receive_items": [],
        }
        with patch.object(scanner, "save_watch_state"):
            with self.assertRaisesRegex(RuntimeError, "invalid profit checkpoint"):
                scanner.update_watch_entry(
                    {},
                    listing,
                    {},
                    cash_catalog={"items_by_slug": {}},
                    cash_profit_worst=float("nan"),
                )


class CashConfigurationValidationTests(IsolatedDataTestCase):
    def test_negative_and_non_finite_margin_thresholds_fail_at_startup(self):
        for value in ("-0.01", "nan", "inf", "-inf"):
            with self.subTest(value=value):
                environment = os.environ.copy()
                environment["CASH_MIN_MARGIN_PERCENT"] = value
                result = subprocess.run(
                    [sys.executable, "-c", "import scanner"],
                    env=environment, cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("CASH_MIN_MARGIN_PERCENT must be finite and non-negative", result.stderr)

    def test_zero_margin_threshold_remains_valid(self):
        environment = os.environ.copy()
        environment["CASH_MIN_MARGIN_PERCENT"] = "0"
        result = subprocess.run(
            [sys.executable, "-c", "import scanner"],
            env=environment, cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class CashFilterFlagTests(IsolatedDataTestCase):
    def test_flag_parser_true_values(self):
        for value in ("1", "true", "TRUE", "yes", "On"):
            with self.subTest(value=value):
                self.assertTrue(scanner.cash_filter_enabled(value))

    def test_flag_parser_false_and_garbage_values(self):
        for value in ("", "0", "false", "no", "off", "garbage", None):
            with self.subTest(value=value):
                self.assertFalse(scanner.cash_filter_enabled(value))


class CashModeOutOfCatalogFilteringTests(IsolatedDataTestCase):
    def test_items_without_a_robase_weapon_mapping_are_ignored(self):
        missing = [
            "Pumpkin (no exact ROBASE/BloxSwaps identity mapping)",
            "Embergun (no exact ROBASE/BloxSwaps identity mapping)",
        ]
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=True),
            [],
        )

    def test_true_cash_price_gaps_remain_visible_in_cash_mode(self):
        missing = ["Harvester (cash price missing or unverified)"]
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=True),
            ["Harvester"],
        )


class ValueModeEvaluationTests(IsolatedDataTestCase):
    def test_value_profit_qualifies_and_message_has_no_cash_wording(self):
        listing = {
            "id": "value-test", "valuation_mode": "value",
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        result = {
            "listing": listing, "give_total": 10, "give_lines": ["Knife A: 10"],
            "receive_total": 20, "receive_lines": ["Knife B: 20"],
            "difference": 10, "profit_worst": 10, "profit_best": 10,
            "margin": 100, "manual_review": False,
        }
        self.assertTrue(scanner.qualifies(result))
        message = scanner.format_trade_message(
            listing, result["give_total"], result["give_lines"],
            result["receive_total"], result["receive_lines"], result["difference"],
        ) + "\nPROFIT (game value): +10"
        self.assertIn("PROFIT (game value)", message)
        self.assertNotRegex(message.casefold(), r"cash|usd|\$")

    def test_fair_trade_never_qualifies(self):
        result = {"difference": 0, "profit_worst": 0, "margin": 0, "manual_review": False}
        self.assertFalse(scanner.qualifies(result))


class WeeklyReportValueModeTests(IsolatedDataTestCase):
    def test_weekly_report_does_not_load_cash_catalogue_when_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            response = type("Response", (), {
                "status": 200,
                "read": lambda self, limit: b'{"ok":true}',
                "__enter__": lambda self: self,
                "__exit__": lambda self, *args: None,
            })()
            output = io.StringIO()
            with (
                patch.object(weekly_report, "DATA_DIR", Path(directory)),
                patch.dict(os.environ, {
                    "CASH_FILTER": "false", "CASH_PRICES_CSV": "must-not-be-read",
                    "TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "123",
                }),
                patch.object(weekly_report, "load_robase_price_catalog",
                             side_effect=AssertionError("cash catalogue must not load")) as load,
                patch.object(weekly_report, "format_blockers",
                             side_effect=AssertionError("cash blockers must not load")),
                patch.object(weekly_report, "collect_preflight_checks",
                             return_value={"checks": []}),
                patch.object(weekly_report.TELEGRAM_OPENER, "open", return_value=response),
                contextlib.redirect_stdout(output),
            ):
                weekly_report.main()
                load.assert_not_called()
            self.assertIn("Cash prices: not included in this weekly report (production scanner remains cash-first)", output.getvalue())





class CashTelegramAttributionTests(IsolatedDataTestCase):
    def _deliver_and_read_payload(self, message):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return None
            def read(self):
                return b'{"ok": true, "result": {"message_id": 123}}'

        with (
            patch.object(scanner, "BOT_TOKEN", "test-token"),
            patch.object(scanner, "CHAT_ID", "123"),
            patch.object(scanner, "_wait_for_telegram_rate_limit"),
            patch.object(scanner.TELEGRAM_OPENER, "open", return_value=Response()) as send,
        ):
            scanner.send_telegram(message)
        request = send.call_args.args[0]
        return json.loads(request.data.decode("utf-8"))

    def test_dual_cash_trade_alert_credits_robase_and_rblxvalue(self):
        listing = {
            "id": "cash-alert", "source": "bloxswaps",
            "valuation_mode": "cash",
            "owner_url": "https://bloxswaps.com/users/1",
            "url": "https://bloxswaps.com/trade/1",
        }
        message = scanner.format_trade_message(
            listing, 5.02,
            ["Harvester x1 — $5.02 each = $5.02"],
            221.22,
            ["Gingerscope x1 — $260.26 each = $260.26"],
            216.20,
            dual_gate={"dual_gate_eligible": True, "supreme_given": 10, "supreme_received": 12},
        )
        payload = self._deliver_and_read_payload(message)
        self.assertEqual(payload["parse_mode"], "HTML")
        self.assertIn("CASH PROFIT", payload["text"])
        self.assertIn("Prices: chromas.gg Price (7d) via ROBASE", payload["text"])
        self.assertIn("Data from rblxvalue.com", payload["text"])

    def test_dual_cash_digest_credits_robase_and_rblxvalue(self):
        listing = {
            "id": "cash-digest", "source": "bloxswaps",
            "valuation_mode": "cash", "url": "https://bloxswaps.com/trade/2",
        }
        message = scanner.format_opportunity_digest([{
            "listing": listing, "give_total": 5.02, "receive_total": 221.22,
            "give_lines": ["Harvester x1 — $5.02 each = $5.02"],
            "receive_lines": ["Gingerscope x1 — $260.26 each = $260.26"],
            "difference": 216.20, "cash_profit_worst": 216.20,
            "cash_profit_best": 216.20, "margin": 4302.79,
        }])
        payload = self._deliver_and_read_payload(message)
        self.assertIn("<b>OPPORTUNITIES</b>", payload["text"])
        self.assertIn("Prices: chromas.gg Price (7d) via ROBASE", payload["text"])
        self.assertIn("Data from rblxvalue.com", payload["text"])


class DisabledScanIntegrationTests(IsolatedDataTestCase):
    def test_qualifying_value_listing_sends_exactly_one_non_cash_alert(self):
        listing = {
            "id": "value-mode-alert", "source_ad_id": "value-mode-source",
            "source": "bloxswaps", "owner_url": "https://bloxswaps.com/users/1",
            "url": "https://bloxswaps.com/trade/1",
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        now = datetime.now(timezone.utc).isoformat()
        stats = {
            "cold_start": False, "pending_remaining_ids": [], "unparsed_ad_ids": [],
            "addition_ids": [], "watch_remaining_ids": [], "watch_search_complete": True,
            "pagination_complete": True, "pagination_pages": 1, "pagination_api_posts": 0,
            "seen_boundary_reached": False, "candidate_count": 1, "malformed_count": 0,
            "html_malformed_count": 0, "html_parse_warning_count": 0,
            "html_parse_warning_ids": [], "malformed_samples": [], "owner_link_count": 1,
        }
        result = {
            "listing": listing, "give_total": 10, "give_lines": ["Knife A: 10"],
            "receive_total": 20, "receive_lines": ["Knife B: 20"],
            "difference": 10, "profit_worst": 10, "profit_best": 10,
            "margin": 100, "manual_review": False,
        }
        sent = []
        fake_history = type("FakeHistory", (), {
            "record_values_snapshot": lambda self, values: False,
            "record_listings": lambda self, rows: 0,
            "record_opportunity": lambda self, row: None,
        })()
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(scanner, "CASH_FILTER", False))
            stack.enter_context(patch.object(scanner, "BOT_TOKEN", "test-token"))
            stack.enter_context(patch.object(scanner, "CHAT_ID", "123"))
            stack.enter_context(patch.dict(os.environ, {"DRY_RUN": "false"}))
            stack.enter_context(patch.object(scanner, "update_metrics"))
            stack.enter_context(patch.object(scanner, "load_supreme_values", return_value={}))
            load_catalog = stack.enter_context(patch.object(
                scanner, "load_cash_price_catalog",
                side_effect=AssertionError("cash catalogue must not load")))
            stack.enter_context(patch.object(scanner, "cash_catalog_snapshot_hash",
                side_effect=AssertionError("cash snapshot must not be read")))
            stack.enter_context(patch.object(scanner, "save_cash_catalog_snapshot",
                side_effect=AssertionError("cash snapshot must not be written")))
            stack.enter_context(patch.object(scanner, "alert_cash_price_runway",
                side_effect=AssertionError("cash runway alert must not run")))
            stack.enter_context(patch.object(scanner, "load_aliases", return_value={}))
            stack.enter_context(patch.object(scanner, "load_seen_ads", return_value={"value-mode-source"}))
            stack.enter_context(patch.object(scanner, "load_pending_ids", return_value={}))
            stack.enter_context(patch.object(scanner, "load_pending_recheck_schedule", return_value={}))
            stack.enter_context(patch.object(scanner, "load_watch_state", return_value={}))
            stack.enter_context(patch.object(scanner, "load_first_seen_ads", return_value={"value-mode-source": now}))
            stack.enter_context(patch.object(scanner, "fetch_bloxswaps_all",
                return_value=([listing], stats, ["value-mode-source"])))
            stack.enter_context(patch.object(scanner, "record_pending_recheck_attempts", return_value={}))
            stack.enter_context(patch("discord_parser.load_discord_listings", return_value=([], 0)))
            stack.enter_context(patch.object(scanner, "load_alerted", return_value=[]))
            stack.enter_context(patch.object(scanner, "load_uncertain_state", return_value=({}, [])))
            stack.enter_context(patch.object(scanner, "evaluate_listing", return_value=(result, [])))
            stack.enter_context(patch.object(scanner, "send_telegram", side_effect=lambda message: sent.append(message)))
            maintenance_alert = stack.enter_context(patch.object(scanner, "send_maintenance_alert"))
            stack.enter_context(patch.object(scanner, "compare_secondary_values", return_value=""))
            stack.enter_context(patch.object(scanner, "record_success_if_complete"))
            stack.enter_context(patch.object(scanner, "append_history"))
            stack.enter_context(patch.object(scanner, "update_watch_entry"))
            stack.enter_context(patch.object(scanner, "save_alerted"))
            stack.enter_context(patch.object(scanner, "save_uncertain_ids"))
            stack.enter_context(patch.object(scanner, "save_seen_ads"))
            stack.enter_context(patch.object(scanner, "write_step_summary"))
            stack.enter_context(patch.object(scanner, "ALERT_DELAY_SECONDS", 0))
            stack.enter_context(patch("market_history.MarketHistory", return_value=fake_history))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                scanner.scan_once(include_backlog_rechecks=False)
            load_catalog.assert_not_called()
            maintenance_alert.assert_not_called()
        self.assertIn("[mode] mode=value", output.getvalue())
        self.assertIn("[summary] mode=value", output.getvalue())
        self.assertEqual(len(sent), 1)
        self.assertIn("PROFIT (game value)", sent[0])
        self.assertNotRegex(sent[0].casefold(), r"cash|usd|\\$")


class OfflineCashValuationSourceTests(IsolatedDataTestCase):
    def test_live_cash_mode_loads_offline_supreme_snapshot_without_rblxvalue_requests(self):
        from tools.scan_modes import ScanModes

        modes = ScanModes(
            daily_shadow_mode=False,
            value_profit_shadow_mode=False,
            dry_run=False,
            testing_mode=False,
            force_dry_run=False,
        )
        offline_values = {"Laser": {"variants": [{"value": 12, "stability": "Stable"}]}}
        cash_catalog = {"items_by_slug": {}, "bloxswaps_exact_map": {}}
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(scanner, "CASH_FILTER", True))
            snapshot_loader = stack.enter_context(patch.object(
                scanner, "load_values_from_snapshot",
                return_value=(offline_values, {
                    "snapshot_date": "2026-12-27",
                    "fetched_at_utc": "2026-12-27T12:00:00Z",
                }),
            ))
            stack.enter_context(patch.object(
                scanner, "api_get_json",
                side_effect=AssertionError("cash mode must never make live RBLXValue requests"),
            ))
            stack.enter_context(patch.object(
                scanner, "_load_cash_market_catalog", return_value=(cash_catalog, False)
            ))
            stack.enter_context(patch.object(
                scanner, "load_telegram_market_info", return_value=({}, {"items": 1})
            ))
            result = scanner._load_scan_market_data(modes)

        snapshot_loader.assert_called_once()
        self.assertIs(result.values, offline_values)
        self.assertIs(result.cash_catalog, cash_catalog)
        self.assertEqual(result.supreme_snapshot_date, "2026-12-27")

    def test_missing_informational_telegram_sidecar_does_not_block_live_cash_scan(self):
        from tools.scan_modes import ScanModes

        modes = ScanModes(
            daily_shadow_mode=False,
            value_profit_shadow_mode=False,
            dry_run=False,
            testing_mode=False,
            force_dry_run=False,
        )
        offline_values = {"Laser": {"variants": [{"value": 12, "stability": "Stable"}]}}
        cash_catalog = {"items_by_slug": {}, "bloxswaps_exact_map": {}}
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(scanner, "CASH_FILTER", True))
            stack.enter_context(patch.object(
                scanner, "load_values_from_snapshot",
                return_value=(offline_values, {
                    "snapshot_date": "2026-12-27",
                    "fetched_at_utc": "2026-12-27T12:00:00Z",
                }),
            ))
            stack.enter_context(patch.object(
                scanner, "api_get_json",
                side_effect=AssertionError("cash mode must never make live RBLXValue requests"),
            ))
            stack.enter_context(patch.object(
                scanner, "_load_cash_market_catalog", return_value=(cash_catalog, False)
            ))
            stack.enter_context(patch.object(
                scanner, "load_telegram_market_info",
                side_effect=RuntimeError("optional informational archive unavailable"),
            ))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = scanner._load_scan_market_data(modes)

        self.assertIs(result.values, offline_values)
        self.assertIs(result.cash_catalog, cash_catalog)
        self.assertEqual(result.telegram_market_info, {})
        self.assertIn(
            "[telegram-market-info] unavailable; alerts continue unchanged; reason=RuntimeError",
            output.getvalue(),
        )


if __name__ == "__main__":
    unittest.main()
