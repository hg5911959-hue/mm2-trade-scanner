"""Regression tests for the #327 throttled 80% RBLXValue budget warning.

The module under test is pure: no API calls, no ledger I/O, no data writes.
"""
import unittest

from test_support import IsolatedDataTestCase
from tools.budget_warning import (
    DEFAULT_LIMIT,
    DEFAULT_RESERVE,
    budget_state,
    warn_decision,
)


class BudgetStateTests(IsolatedDataTestCase):
    def test_ok_below_threshold(self):
        info = budget_state(47, limit=60, reserve=30)
        self.assertEqual(info["state"], "ok")
        self.assertEqual(info["percent_used"], 78)
        self.assertFalse(info["below_reserve"])

    def test_warning_at_80_percent(self):
        info = budget_state(48, limit=60, reserve=30)
        self.assertEqual(info["state"], "warning")
        self.assertEqual(info["percent_used"], 80)
        self.assertTrue(info["below_reserve"])

    def test_exhausted_at_limit(self):
        info = budget_state(60, limit=60, reserve=30)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["remaining"], 0)

    def test_over_limit_reports_exhausted_with_negative_remaining(self):
        info = budget_state(61, limit=60, reserve=30)
        self.assertEqual(info["state"], "exhausted")
        self.assertEqual(info["remaining"], -1)

    def test_defaults_match_production_budget(self):
        self.assertEqual(DEFAULT_LIMIT, 60)
        self.assertEqual(DEFAULT_RESERVE, 30)

    def test_invalid_ledger_fails_closed(self):
        for bad in (None, True, "48", 48.0, -1):
            with self.subTest(value=bad):
                self.assertEqual(budget_state(bad)["state"], "invalid")

    def test_invalid_limit_or_reserve_fails_closed(self):
        self.assertEqual(budget_state(10, limit=0)["state"], "invalid")
        self.assertEqual(budget_state(10, limit=-60)["state"], "invalid")
        self.assertEqual(budget_state(10, limit=60, reserve=-1)["state"], "invalid")


class WarnDecisionTests(IsolatedDataTestCase):
    def test_no_warning_below_threshold(self):
        decision = warn_decision(47, utc_date="2026-12-07")
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "below threshold")

    def test_first_crossing_sends_warning(self):
        decision = warn_decision(48, utc_date="2026-12-07")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)
        self.assertEqual(decision["reason"], "threshold crossed")

    def test_same_bucket_same_day_is_throttled(self):
        decision = warn_decision(
            52,
            last_warned={"utc_date": "2026-12-07", "bucket": 80},
            utc_date="2026-12-07",
        )
        self.assertFalse(decision["send"])
        self.assertEqual(decision["reason"], "already warned for this bucket today")

    def test_higher_bucket_same_day_warns_again(self):
        decision = warn_decision(
            56,
            last_warned={"utc_date": "2026-12-07", "bucket": 80},
            utc_date="2026-12-07",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 90)

    def test_new_day_warns_again_after_prior_day_bucket(self):
        decision = warn_decision(
            48,
            last_warned={"utc_date": "2026-12-06", "bucket": 100},
            utc_date="2026-12-07",
        )
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 80)

    def test_exhaustion_uses_the_100_bucket(self):
        decision = warn_decision(60, utc_date="2026-12-07")
        self.assertTrue(decision["send"])
        self.assertEqual(decision["bucket"], 100)
        self.assertEqual(decision["reason"], "budget exhausted")

    def test_invalid_ledger_never_sends(self):
        decision = warn_decision(None, utc_date="2026-12-07")
        self.assertFalse(decision["send"])
        self.assertIn("fail closed", decision["reason"])


if __name__ == "__main__":
    unittest.main()