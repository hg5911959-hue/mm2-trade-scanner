"""Regression tests for the 30-request routine RBLXValue budget and 60-request hard ceiling."""
import unittest

from test_support import IsolatedDataTestCase
from tools.budget_warning import (
    DEFAULT_HARD_LIMIT,
    DEFAULT_LIMIT,
    budget_state,
    warn_decision,
)


class BudgetStateTests(IsolatedDataTestCase):
    def test_defaults_keep_30_routine_requests_and_30_reserved(self):
        self.assertEqual(DEFAULT_LIMIT, 30)
        self.assertEqual(DEFAULT_HARD_LIMIT, 60)

    def test_below_threshold_reports_routine_and_reserved_capacity(self):
        info = budget_state(23)
        self.assertEqual(info["state"], "ok")
        self.assertEqual(info["percent_used"], 76)
        self.assertEqual(info["remaining"], 7)
        self.assertEqual(info["reserve_remaining"], 30)

    def test_warning_starts_at_24_of_30(self):
        info = budget_state(24)
        self.assertEqual(info["state"], "warning")
        self.assertEqual(info["percent_used"], 80)
        self.assertEqual(info["remaining"], 6)
        self.assertEqual(info["reserve_remaining"], 30)

    def test_90_percent_bucket_is_27_of_30(self):
        info = budget_state(27)
        self.assertEqual(info["percent_used"], 90)
        self.assertEqual(info["state"], "warning")

    def test_routine_budget_exhausts_at_30_without_spending_reserve(self):
        info = budget_state(30)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["percent_used"], 100)
        self.assertEqual(info["remaining"], 0)
        self.assertEqual(info["reserve_remaining"], 30)

    def test_existing_usage_of_39_keeps_21_emergency_requests_unspent(self):
        info = budget_state(39)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["remaining"], 0)
        self.assertEqual(info["reserve_remaining"], 21)

    def test_usage_above_hard_cap_is_capped_at_100_percent(self):
        info = budget_state(66)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["percent_used"], 100)
        self.assertEqual(info["remaining"], 0)
        self.assertEqual(info["reserve_remaining"], 0)

    def test_hard_ceiling_consumes_the_entire_reserve(self):
        info = budget_state(60)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["reserve_remaining"], 0)

    def test_invalid_usage_fails_closed(self):
        for bad in (None, True, "24", 24.0, -1):
            with self.subTest(value=bad):
                self.assertEqual(budget_state(bad)["state"], "invalid")

    def test_invalid_limits_fail_closed(self):
        self.assertEqual(budget_state(1, limit=0)["state"], "invalid")
        self.assertEqual(budget_state(1, limit=61, hard_limit=60)["state"], "invalid")
        self.assertEqual(budget_state(1, hard_limit=True)["state"], "invalid")


class WarnDecisionTests(IsolatedDataTestCase):
    def test_no_warning_below_80_percent(self):
        decision = warn_decision(23, utc_date="2026-12-11")
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "below threshold")

    def test_first_80_percent_crossing_sends(self):
        decision = warn_decision(24, utc_date="2026-12-11")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)

    def test_same_bucket_same_day_is_throttled(self):
        decision = warn_decision(
            25,
            last_warned={"utc_date": "2026-12-11", "bucket": 80},
            utc_date="2026-12-11",
        )
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "already warned for this bucket today")

    def test_higher_bucket_same_day_warns_again(self):
        decision = warn_decision(
            27,
            last_warned={"utc_date": "2026-12-11", "bucket": 80},
            utc_date="2026-12-11",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 90)

    def test_normal_cap_warns_in_100_bucket(self):
        decision = warn_decision(30, utc_date="2026-12-11")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 100)
        self.assertEqual(decision["reason"], "budget exhausted")

    def test_legacy_overrun_does_not_create_unbounded_buckets(self):
        decision = warn_decision(66, utc_date="2026-12-11")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 100)
        self.assertEqual(decision["percent_used"], 100)

    def test_new_day_allows_a_new_warning(self):
        decision = warn_decision(
            24,
            last_warned={"utc_date": "2026-12-10", "bucket": 100},
            utc_date="2026-12-11",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)

    def test_invalid_ledger_never_sends(self):
        decision = warn_decision(None, utc_date="2026-12-11")
        self.assertFalse(decision["send"])
        self.assertIn("fail closed", decision["reason"])


if __name__ == "__main__":
    unittest.main()
