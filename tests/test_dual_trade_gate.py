from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from test_support import IsolatedDataTestCase

from tools.dual_trade_gate import evaluate_dual_gate


class DualTradeGateTests(IsolatedDataTestCase):
    def setUp(self):
        self.today = date.today().isoformat()
        self.give = [self.item("bat", "bat", 10, 1)]
        self.receive = [self.item("laser", "laser", 12, 1)]
        self.prices = {
            slug: {
                "tier": "robase",
                "status": "verified",
                "price_sample_count": 3,
                "price_window_days": 7,
                "selected_marketplace": "chromas.gg",
                "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            for slug in ("bat", "laser")
        }
        self.cash = {
            "cash_price_basis": "chromas.gg Price (7d)",
            "cash_estimate_only": False,
            "manual_review": False,
            "cash_profit_worst": 2.0,
        }

    @staticmethod
    def item(rblx_slug, robase_slug, value, quantity, stability="Stable"):
        return {
            "rblx_slug": rblx_slug,
            "robase_slug": robase_slug,
            "supreme_value": value,
            "rblx_value_status": "numeric",
            "quantity_min": quantity,
            "quantity_max": quantity,
            "stability": stability,
        }

    def evaluate(self, **kwargs):
        return evaluate_dual_gate(
            kwargs.pop("give_items", self.give),
            kwargs.pop("receive_items", self.receive),
            kwargs.pop("cash_result", self.cash),
            kwargs.pop("cash_items_by_slug", self.prices),
            snapshot_date=kwargs.pop("snapshot_date", self.today),
            today=kwargs.pop("today", self.today),
            **kwargs,
        )

    def test_both_gates_pass_at_exact_boundaries(self):
        result = self.evaluate(receive_items=[self.item("laser", "laser", 10, 1)])
        self.assertTrue(result["eligible"])
        self.assertEqual(result["supreme_given"], 10)
        self.assertEqual(result["supreme_received"], 10)
        self.assertEqual(result["cash_profit"], 2.0)

    def test_given_side_stability_is_ignored(self):
        result = self.evaluate(give_items=[self.item("bat", "bat", 10, 1, "Unstable")])
        self.assertTrue(result["eligible"])

    def test_received_item_must_be_stable_or_better(self):
        for stability in ("Rising", "Overpaid for", "Doing well", "Improving", "Stable"):
            with self.subTest(stability=stability):
                result = self.evaluate(receive_items=[self.item("laser", "laser", 12, 1, stability)])
                self.assertTrue(result["eligible"])

    def test_received_item_below_stable_or_unknown_is_rejected(self):
        for stability in (None, "", "Fluctuating", "Receding", "Underpaid for", "Decreasing", "Unsafe", "Untradeable", "Unstable", "Volatile", "not-a-real-status"):
            with self.subTest(stability=stability):
                result = self.evaluate(receive_items=[self.item("laser", "laser", 12, 1, stability)])
                self.assertFalse(result["eligible"])
                self.assertIn("Stability below Stable", result["reason"])

    def test_fractional_supreme_equality_uses_exact_decimal_sum(self):
        prices = {
            **self.prices,
            "bat-two": {
                "tier": "robase",
                "status": "verified",
                "price_sample_count": 3,
                "price_window_days": 7,
                "selected_marketplace": "chromas.gg",
                "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            },
        }
        result = self.evaluate(
            give_items=[
                self.item("bat", "bat", 0.1, 1),
                self.item("bat-two", "bat-two", 0.2, 1),
            ],
            receive_items=[self.item("laser", "laser", 0.3, 1)],
            cash_items_by_slug=prices,
        )
        self.assertTrue(result["eligible"])
        self.assertEqual(result["supreme_given"], 0.3)
        self.assertEqual(result["supreme_received"], 0.3)

    def test_value_loss_rejects_even_with_positive_cash_profit(self):
        result = self.evaluate(receive_items=[self.item("laser", "laser", 9, 1)])
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "Supreme value loss")

    def test_value_gain_does_not_compensate_for_insufficient_cash_profit(self):
        result = self.evaluate(cash_result={**self.cash, "cash_profit_worst": 1.99})
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "cash profit below minimum")

    def test_duplicate_quantities_are_multiplied(self):
        result = self.evaluate(
            give_items=[self.item("bat", "bat", 4, 2)],
            receive_items=[self.item("laser", "laser", 4, 3)],
        )
        self.assertTrue(result["eligible"])
        self.assertEqual(result["supreme_given"], 8)
        self.assertEqual(result["supreme_received"], 12)

    def test_repeated_stack_records_are_summed(self):
        result = self.evaluate(
            give_items=[self.item("bat", "bat", 4, 1), self.item("bat", "bat", 4, 2)],
            receive_items=[self.item("laser", "laser", 4, 3)],
        )
        self.assertTrue(result["eligible"])
        self.assertEqual(result["supreme_given"], 12)

    def test_missing_supreme_value_fails_closed_without_fallback(self):
        item = self.item("bat", "bat", 10, 1)
        item.update({"supreme_value": None, "rblx_value_status": "not_listed",
                     "value": 9999, "rblxvalue_value": 8888, "secondary_value": 7777})
        result = self.evaluate(give_items=[item])
        self.assertFalse(result["eligible"])
        self.assertIn("Supreme value", result["reason"])

    def test_stale_snapshot_fails_closed(self):
        result = self.evaluate(snapshot_date="2000-01-01")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "Supreme snapshot is stale")

    def test_recent_snapshot_two_calendar_days_old_is_accepted_by_fetch_age(self):
        two_days_ago = date.fromisoformat(self.today) - timedelta(days=2)
        fetched = datetime.now(timezone.utc).isoformat()
        result = self.evaluate(
            snapshot_date=two_days_ago.isoformat(),
            today=self.today,
            snapshot_fetched_at_utc=fetched,
        )
        self.assertTrue(result["eligible"])

    def test_snapshot_date_over_two_days_old_is_rejected_even_with_recent_fetch_time(self):
        too_old = date.fromisoformat(self.today) - timedelta(days=3)
        result = self.evaluate(
            snapshot_date=too_old.isoformat(),
            today=self.today,
            snapshot_fetched_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        self.assertFalse(result["eligible"])
        self.assertIn("stale", result["reason"])

    def test_previous_day_supreme_snapshot_with_stale_fetch_time_is_rejected(self):
        yesterday = date.fromisoformat(self.today) - timedelta(days=1)
        result = self.evaluate(
            snapshot_date=yesterday.isoformat(),
            today=self.today,
            snapshot_fetched_at_utc="2000-01-01T00:00:00+00:00",
        )
        self.assertFalse(result["eligible"])
        self.assertIn("stale", result["reason"])

    def test_invalid_snapshot_date_fails_closed(self):
        result = self.evaluate(snapshot_date="not-a-date")
        self.assertFalse(result["eligible"])

    def test_ambiguous_duplicate_identity_fails_closed(self):
        items = [
            self.item("bat", "bat", 10, 1),
            self.item("different-rblx-id", "bat", 10, 1),
        ]
        result = self.evaluate(give_items=items)
        self.assertFalse(result["eligible"])
        self.assertIn("ambiguous duplicate", result["reason"])

    def test_missing_price_row_fails_closed(self):
        result = self.evaluate(cash_items_by_slug={})
        self.assertFalse(result["eligible"])
        self.assertIn("missing Chroma", result["reason"])

    def test_unverified_price_fails_closed(self):
        prices = {**self.prices, "bat": {**self.prices["bat"], "status": "unverified"}}
        result = self.evaluate(cash_items_by_slug=prices)
        self.assertFalse(result["eligible"])

    def test_fewer_than_three_sales_fails_closed(self):
        prices = {**self.prices, "bat": {**self.prices["bat"], "price_sample_count": 2}}
        result = self.evaluate(cash_items_by_slug=prices)
        self.assertFalse(result["eligible"])
        self.assertIn("fewer than 3", result["reason"])

    def test_stale_price_fails_closed(self):
        prices = {
            **self.prices,
            "bat": {
                **self.prices["bat"],
                "verified_at_utc": "2000-01-01T00:00:00+00:00",
            },
        }
        result = self.evaluate(cash_items_by_slug=prices)
        self.assertFalse(result["eligible"])
        self.assertIn("stale", result["reason"])

    def test_chroma_page_freshness_uses_the_existing_40_minute_limit(self):
        fresh = {
            **self.prices,
            "bat": {
                **self.prices["bat"],
                "verified_at_utc": (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(),
            },
        }
        self.assertTrue(self.evaluate(cash_items_by_slug=fresh)["eligible"])
        stale = {
            **self.prices,
            "bat": {
                **self.prices["bat"],
                "verified_at_utc": (datetime.now(timezone.utc) - timedelta(minutes=41)).isoformat(),
            },
        }
        result = self.evaluate(cash_items_by_slug=stale)
        self.assertFalse(result["eligible"])
        self.assertIn("stale", result["reason"])

    def test_non_chromas_marketplace_fails_closed(self):
        prices = {
            **self.prices,
            "bat": {
                **self.prices["bat"],
                "selected_marketplace": "other-market",
            },
        }
        result = self.evaluate(cash_items_by_slug=prices)
        self.assertFalse(result["eligible"])
        self.assertIn("chromas.gg", result["reason"])

    def test_non_seven_day_sample_fails_closed(self):
        prices = {**self.prices, "bat": {**self.prices["bat"], "price_window_days": 30}}
        result = self.evaluate(cash_items_by_slug=prices)
        self.assertFalse(result["eligible"])

    def test_cash_threshold_cannot_be_lowered_below_two_dollars(self):
        result = self.evaluate(min_cash_profit=1.0)
        self.assertFalse(result["eligible"])

    def test_cash_profit_must_be_finite(self):
        for value in (float("nan"), float("inf"), float("-inf"), True, "bad"):
            with self.subTest(value=value):
                result = self.evaluate(cash_result={**self.cash, "cash_profit_worst": value})
                self.assertFalse(result["eligible"])

    def test_cash_provenance_must_match_chroma_seven_day_verified(self):
        for field, value in (
            ("cash_price_basis", "other"),
            ("cash_estimate_only", True),
            ("manual_review", True),
        ):
            with self.subTest(field=field):
                result = self.evaluate(cash_result={**self.cash, field: value})
                self.assertFalse(result["eligible"])


if __name__ == "__main__":
    unittest.main()
