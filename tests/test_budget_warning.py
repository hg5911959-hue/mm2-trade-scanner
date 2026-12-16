"""Regression tests for the 60-request RBLXValue rolling-budget warning policy."""
import unittest

from test_support import IsolatedDataTestCase
from tools.budget_warning import (
    DEFAULT_HARD_LIMIT,
    DEFAULT_LIMIT,
    budget_state,
    warn_decision,
)


class BudgetStateTests(IsolatedDataTestCase):
    def test_defaults_use_full_60_request_cap(self):
        self.assertEqual(DEFAULT_LIMIT, 60)
        self.assertEqual(DEFAULT_HARD_LIMIT, 60)

    def test_below_threshold_reports_remaining_capacity(self):
        info = budget_state(47)
        self.assertEqual(info["state"], "ok")
        self.assertEqual(info["percent_used"], 78)
        self.assertEqual(info["remaining"], 13)
        self.assertEqual(info["reserve_remaining"], 0)

    def test_warning_starts_at_48_of_60(self):
        info = budget_state(48)
        self.assertEqual(info["state"], "warning")
        self.assertEqual(info["percent_used"], 80)
        self.assertEqual(info["remaining"], 12)
        self.assertEqual(info["reserve_remaining"], 0)

    def test_90_percent_bucket_is_54_of_60(self):
        info = budget_state(54)
        self.assertEqual(info["percent_used"], 90)
        self.assertEqual(info["state"], "warning")

    def test_full_60_request_budget_exhausts(self):
        info = budget_state(60)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["percent_used"], 100)
        self.assertEqual(info["remaining"], 0)
        self.assertEqual(info["reserve_remaining"], 0)

    def test_usage_above_hard_cap_is_capped_at_100_percent(self):
        info = budget_state(66)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["percent_used"], 100)
        self.assertEqual(info["remaining"], 0)
        self.assertEqual(info["reserve_remaining"], 0)

    def test_hard_ceiling_consumes_all_reserved_capacity(self):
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
        decision = warn_decision(47, utc_date="2026-12-11")
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "below threshold")

    def test_first_80_percent_crossing_sends(self):
        decision = warn_decision(48, utc_date="2026-12-11")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)

    def test_same_bucket_same_day_is_throttled(self):
        decision = warn_decision(
            50,
            last_warned={"utc_date": "2026-12-11", "bucket": 80, "limit": 60},
            utc_date="2026-12-11",
        )
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "already warned for this bucket today")

    def test_higher_bucket_same_day_warns_again(self):
        decision = warn_decision(
            54,
            last_warned={"utc_date": "2026-12-11", "bucket": 80},
            utc_date="2026-12-11",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 90)

    def test_normal_cap_warns_in_100_bucket(self):
        decision = warn_decision(60, utc_date="2026-12-11")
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
            48,
            last_warned={"utc_date": "2026-12-10", "bucket": 100, "limit": 60},
            utc_date="2026-12-11",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)

    def test_legacy_30_request_warning_does_not_suppress_60_request_warning(self):
        decision = warn_decision(
            48,
            last_warned={"utc_date": "2026-12-11", "bucket": 100},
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
