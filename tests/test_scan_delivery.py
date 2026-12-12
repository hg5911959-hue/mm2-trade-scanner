from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from test_support import IsolatedDataTestCase
from tools.scan_delivery import DeliveryContext, deliver_opportunity


class TelegramDeliveryUncertain(Exception):
    pass


class OpportunityDeliveryTests(IsolatedDataTestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {"DRY_RUN": "false"})
        self.env_patch.start()
        self.listing = {
            "id": "trade-123",
            "source_ad_id": "post-123",
            "source": "bloxswaps",
            "first_seen_at_utc": "2026-12-11T10:00:00+00:00",
            "posted_at": "2026-12-11T10:00:00+00:00",
        }
        self.opportunity = {
            "listing": self.listing,
            "difference": 3,
            "cash_profit_worst": 3,
        }
        self.callbacks = {
            name: Mock()
            for name in (
                "listing_watch_fingerprints",
                "watch_variant_changed",
                "last_cash_profit_for_listing",
                "update_watch_entry",
                "build_telegram_message",
                "record_uncertain_context",
                "save_uncertain_ids",
                "on_send_attempt",
                "send_telegram",
                "redact",
                "mark_seen_ad",
                "mark_pending",
                "finalize_confirmed_delivery",
                "clear_uncertain_context",
                "mark_alerted",
                "append_history",
                "parse_feed_timestamp",
                "update_metrics",
            )
        }
        self.callbacks["listing_watch_fingerprints"].return_value = ("content", "values")
        self.callbacks["watch_variant_changed"].return_value = False
        self.callbacks["build_telegram_message"].return_value = "telegram message"
        self.callbacks["redact"].side_effect = str
        self.callbacks["parse_feed_timestamp"].return_value = None
        self.callbacks["finalize_confirmed_delivery"].side_effect = (
            lambda trade_id, uncertain_ids, _mark_alerted, update_watch_entry,
            _save_uncertain_ids, _clear_uncertain_context: (
                update_watch_entry(),
                uncertain_ids.discard(trade_id),
            )
        )
        self.ledger = Mock()
        self.context = DeliveryContext(
            watch_state={},
            values={},
            aliases={},
            cash_catalog={},
            alerted_set=set(),
            uncertain_ids=set(),
            testing_mode=False,
            cash_filter=False,
            telegram_market_info={},
            outcome_ledger=self.ledger,
            delivery_uncertain_error=TelegramDeliveryUncertain,
            **self.callbacks,
        )

    def tearDown(self):
        self.env_patch.stop()

    def test_success_persists_quarantine_before_send_then_finalizes(self):
        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        self.assertNotIn("trade-123", self.context.uncertain_ids)
        self.callbacks["record_uncertain_context"].assert_called_once_with(
            self.listing, "trade-123", "individual"
        )
        self.callbacks["save_uncertain_ids"].assert_called_once()
        self.callbacks["on_send_attempt"].assert_called_once_with()
        self.callbacks["send_telegram"].assert_called_once_with("telegram message")
        self.callbacks["finalize_confirmed_delivery"].assert_called_once()
        self.callbacks["mark_seen_ad"].assert_called_once_with(self.listing)
        self.ledger.record.assert_called_with("trade-123", "alert_sent")

    def test_success_records_separate_feed_age_and_scanner_observed_latency(self):
        self.listing.update({
            "scanner_first_seen_at_utc": "2026-12-11T00:00:00Z",
            "feed_first_seen_at_utc": "2026-12-10T00:00:00Z",
        })

        def parse_timestamp(value):
            if not value:
                return None
            from datetime import datetime
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()

        self.callbacks["parse_feed_timestamp"].side_effect = parse_timestamp
        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        calls = self.callbacks["update_metrics"].call_args_list
        increments = calls[-1].kwargs["increments"]
        self.assertEqual(increments["alerts_sent"], 1)
        self.assertEqual(increments["feed_age_at_alert_samples"], 1)
        self.assertEqual(increments["scanner_observed_to_alert_samples"], 1)
        self.assertGreater(increments["feed_age_at_alert_seconds_total"], 24 * 3600)
        self.assertGreater(increments["scanner_observed_to_alert_seconds_total"], 0)

    def test_future_feed_and_scanner_timestamps_are_not_counted_as_zero_age(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        self.listing.update({
            "scanner_first_seen_at_utc": future,
            "feed_first_seen_at_utc": future,
        })

        def parse_timestamp(value):
            if not value:
                return None
            from datetime import datetime
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()

        self.callbacks["parse_feed_timestamp"].side_effect = parse_timestamp
        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        increments = self.callbacks["update_metrics"].call_args.kwargs["increments"]
        self.assertEqual(increments, {"alerts_sent": 1})

    def test_uncertain_delivery_remains_quarantined(self):
        self.callbacks["send_telegram"].side_effect = TelegramDeliveryUncertain("timeout")

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.assertIn("trade-123", self.context.uncertain_ids)
        self.callbacks["mark_seen_ad"].assert_called_once_with(self.listing)
        self.callbacks["clear_uncertain_context"].assert_not_called()
        self.ledger.record.assert_called_with("trade-123", "delivery_quarantined")

    def test_definite_failure_clears_quarantine_and_queues_retry(self):
        self.callbacks["send_telegram"].side_effect = RuntimeError("rejected")

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.assertNotIn("trade-123", self.context.uncertain_ids)
        self.callbacks["clear_uncertain_context"].assert_called_once_with("trade-123")
        self.callbacks["mark_pending"].assert_called_once_with(
            self.listing, reason="telegram_failure"
        )
        self.ledger.record.assert_called_with("trade-123", "delivery_failed_queued")

    def test_confirmed_digest_item_finalizes_without_second_send(self):
        self.context.uncertain_ids.add("trade-123")

        result = deliver_opportunity(
            self.opportunity,
            self.context,
            send=False,
            delivery_confirmed=True,
        )

        self.assertTrue(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.callbacks["on_send_attempt"].assert_not_called()
        self.callbacks["finalize_confirmed_delivery"].assert_called_once()
        self.callbacks["append_history"].assert_called_once_with(
            self.listing, self.opportunity
        )

    def test_unchanged_alert_is_guarded_before_send(self):
        self.context.alerted_set.add("trade-123")

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.ledger.record.assert_called_once_with(
            "trade-123", "delivery_guard_skipped"
        )


    def _prepare_cash_realert(self, *, previous_profit, current_profit, content_changed=False):
        object.__setattr__(self.context, "cash_filter", True)
        self.context.alerted_set.add("trade-123")
        self.context.watch_state["post-123"] = {
            "content_hash": "old-content" if content_changed else "same-content",
            "values_hash": "old-values",
            "cash_source_version": 2,
            "last_alerted_content_hash": (
                "old-content" if content_changed else "same-content"
            ),
            **(
                {"last_alerted_cash_profit_usd": previous_profit}
                if previous_profit is not None else {}
            ),
        }
        self.callbacks["listing_watch_fingerprints"].return_value = (
            "new-content" if content_changed else "same-content",
            "new-values",
        )
        self.callbacks["watch_variant_changed"].return_value = True
        self.opportunity["cash_profit_worst"] = current_profit

    def test_timestamp_only_refresh_does_not_realert_an_alerted_cash_listing(self):
        object.__setattr__(self.context, "cash_filter", True)
        self.context.alerted_set.add("trade-123")
        self.context.watch_state["post-123"] = {
            "content_hash": "same-content",
            "values_hash": "same-values",
            "cash_source_version": 2,
            "last_alerted_cash_profit_usd": 3.0,
        }
        self.callbacks["listing_watch_fingerprints"].return_value = (
            "same-content",
            "same-values",
        )
        self.callbacks["watch_variant_changed"].return_value = False

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.ledger.record.assert_called_once_with(
            "trade-123", "delivery_guard_skipped"
        )

    def test_values_only_change_does_not_realert_without_cash_profit_improvement(self):
        self._prepare_cash_realert(previous_profit=3.0, current_profit=3.0)

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.callbacks["update_watch_entry"].assert_called_once_with(
            self.context.watch_state,
            self.listing,
            self.context.values,
            self.context.aliases,
            self.context.cash_catalog,
        )
        self.ledger.record.assert_called_once_with(
            "trade-123", "delivery_guard_skipped"
        )

    def test_values_only_change_realerts_when_cash_profit_improves(self):
        self._prepare_cash_realert(previous_profit=3.0, current_profit=3.02)

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        self.callbacks["send_telegram"].assert_called_once_with("telegram message")
        self.callbacks["update_watch_entry"].assert_called_once()
        self.assertEqual(
            self.callbacks["update_watch_entry"].call_args.kwargs["cash_profit_worst"],
            3.02,
        )

    def test_values_only_change_with_unknown_previous_profit_fails_closed(self):
        self._prepare_cash_realert(previous_profit=None, current_profit=5.0)
        self.callbacks["last_cash_profit_for_listing"].return_value = None

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.callbacks["update_watch_entry"].assert_called_once()

    def test_unqualified_refresh_does_not_erase_last_alerted_offer_fingerprint(self):
        self._prepare_cash_realert(previous_profit=3.0, current_profit=3.0)
        self.context.watch_state["post-123"]["content_hash"] = "new-content"
        self.callbacks["listing_watch_fingerprints"].return_value = (
            "new-content",
            "new-values",
        )
        self.callbacks["watch_variant_changed"].return_value = False

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        self.callbacks["send_telegram"].assert_called_once_with("telegram message")
        self.assertEqual(
            self.callbacks["update_watch_entry"].call_args.kwargs["cash_profit_worst"],
            3.0,
        )

    def test_material_item_change_is_a_new_offer_even_without_profit_increase(self):
        self._prepare_cash_realert(
            previous_profit=3.0,
            current_profit=3.0,
            content_changed=True,
        )

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        self.callbacks["send_telegram"].assert_called_once_with("telegram message")
        self.assertEqual(
            self.callbacks["update_watch_entry"].call_args.kwargs["cash_profit_worst"],
            3.0,
        )

    def test_uncertain_delivery_is_never_realerted_even_after_profit_improves(self):
        self._prepare_cash_realert(previous_profit=3.0, current_profit=4.0, content_changed=True)
        self.context.uncertain_ids.add("trade-123")

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertFalse(result)
        self.callbacks["send_telegram"].assert_not_called()
        self.callbacks["clear_uncertain_context"].assert_not_called()
        self.assertIn("trade-123", self.context.uncertain_ids)
        self.ledger.record.assert_called_once_with(
            "trade-123", "delivery_quarantined"
        )

    def test_legacy_history_can_prove_values_only_profit_improvement(self):
        self._prepare_cash_realert(previous_profit=None, current_profit=3.02)
        self.callbacks["last_cash_profit_for_listing"].return_value = 3.0

        result = deliver_opportunity(self.opportunity, self.context)

        self.assertTrue(result)
        self.callbacks["send_telegram"].assert_called_once_with("telegram message")



if __name__ == "__main__":
    unittest.main()
