import unittest

from test_support import IsolatedDataTestCase
from tools.scan_diagnostics import summarize_scan_state


class ScanDiagnosticsTests(IsolatedDataTestCase):
    def test_reports_watch_pending_unmatched_and_identity_coverage(self):
        result = summarize_scan_state(
            watch_state={
                "old": {"created_at": 100.0},
                "new": {"created_at": 300.0},
            },
            pending_ids={"pending-old": 150.0, "pending-new": 350.0},
            unmatched_name_count=538,
            mapping_audit={
                "expected": 214,
                "missing": ["missing-one", "missing-two"],
                "ambiguous": ["ambiguous-one"],
                "non_weapons": ["pet-one", "pet-two"],
            },
            now_epoch=400.0,
        )

        self.assertEqual(result["watch_index_size"], 2)
        self.assertEqual(result["oldest_watch_age_hours"], 0.08)
        self.assertEqual(result["pending_backlog_size"], 2)
        self.assertEqual(result["oldest_pending_age_hours"], 0.07)
        self.assertEqual(result["unmatched_name_count"], 538)
        self.assertEqual(result["identity_map_expected"], 214)
        self.assertEqual(result["identity_map_mapped"], 211)
        self.assertEqual(result["identity_map_non_weapon_count"], 2)
        self.assertEqual(result["identity_map_coverage_percent"], 98.6)

    def test_ignores_invalid_timestamps_without_exposing_identifiers(self):
        result = summarize_scan_state(
            watch_state={
                "valid": {"created_at": 300.0},
                "invalid": {"created_at": float("nan")},
                "boolean": {"created_at": True},
            },
            pending_ids={"bad": "not-a-timestamp"},
            unmatched_name_count=None,
            mapping_audit=None,
            now_epoch=400.0,
        )

        self.assertEqual(result["watch_index_size"], 3)
        self.assertEqual(result["oldest_watch_age_hours"], 0.03)
        self.assertIsNone(result["oldest_pending_age_hours"])
        self.assertIsNone(result["unmatched_name_count"])
        self.assertIsNone(result["identity_map_coverage_percent"])
        self.assertNotIn("valid", str(result))

    def test_rejects_invalid_clock(self):
        for value in (True, 0, float("inf"), float("nan")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "now_epoch"):
                    summarize_scan_state(
                        watch_state={},
                        pending_ids={},
                        unmatched_name_count=0,
                        mapping_audit=None,
                        now_epoch=value,
                    )


if __name__ == "__main__":
    unittest.main()
