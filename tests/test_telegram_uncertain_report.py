import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from test_support import IsolatedDataTestCase
from tools.telegram_uncertain_report import build_uncertain_report


class TelegramUncertainReadOnlyReportTests(IsolatedDataTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.uncertain = {
            "version": 2,
            "ids": ["trade-a", "trade-b", "trade-no-context"],
            "created_at": {"trade-no-context": 1797000000.0},
        }
        self.context = {
            "version": 1,
            "details": {
                "trade-a": {
                    "attempted_at_utc": "2026-12-12T12:00:00+00:00",
                    "delivery_path": "recovered",
                    "source": "bloxswaps",
                    "listing_url": "https://bloxswaps.com/private-listing",
                    "owner_url": "https://bloxswaps.com/private-owner",
                    "source_ad_id": "private-ad-id",
                },
                "trade-b": {
                    "attempted_at_utc": "2026-12-11T12:00:00+00:00",
                    "source": "https://untrusted.example/source",
                    "delivery_path": "https://untrusted.example/path",
                },
                "orphan-context": {
                    "attempted_at_utc": "2026-12-10T12:00:00+00:00",
                    "listing_url": "https://bloxswaps.com/orphan",
                },
            },
        }
        self.alerted = {"version": 2, "alerted": ["trade-a"]}
        self._write("telegram_uncertain.json", self.uncertain)
        self._write("telegram_uncertain_context.json", self.context)
        self._write("alerted.json", self.alerted)

    def _write(self, name, value):
        (self.root / name).write_text(
            json.dumps(value), encoding="utf-8"
        )

    def test_report_is_sanitized_and_does_not_mutate_any_state_file(self):
        paths = [
            self.root / "telegram_uncertain.json",
            self.root / "telegram_uncertain_context.json",
            self.root / "alerted.json",
        ]
        before = {path.name: path.read_bytes() for path in paths}

        report = build_uncertain_report(
            self.root,
            now=datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc),
        )

        after = {path.name: path.read_bytes() for path in paths}
        self.assertEqual(before, after)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["state_mutated"])
        self.assertEqual(report["summary"]["uncertain_count"], 3)
        self.assertEqual(report["summary"]["confirmed_in_alerted_history"], 1)
        self.assertEqual(report["summary"]["not_confirmed_in_alerted_history"], 2)
        self.assertEqual(report["summary"]["missing_context_count"], 1)
        self.assertEqual(report["summary"]["orphan_context_count"], 1)
        self.assertEqual(report["entries"][0]["id"], "trade-a")
        self.assertTrue(report["entries"][0]["confirmed_in_alerted_history"])
        self.assertEqual(report["entries"][0]["age_hours"], 24.0)
        self.assertEqual(report["entries"][1]["source"], "unknown")
        self.assertEqual(report["entries"][1]["delivery_path"], "unknown")
        self.assertEqual(report["entries"][2]["attempted_at_utc"], "2026-12-11T14:40:00Z")

        rendered = json.dumps(report)
        self.assertNotIn('"listing_url":', rendered)
        self.assertNotIn('"owner_url":', rendered)
        self.assertNotIn('"source_ad_id":', rendered)
        self.assertNotIn("private-listing", rendered)
        self.assertNotIn("private-owner", rendered)
        self.assertNotIn("private-ad-id", rendered)
        self.assertNotIn("orphan-context", [entry["id"] for entry in report["entries"]])

    def test_confirmed_delivery_is_reported_but_never_removed(self):
        report = build_uncertain_report(self.root)
        ids = [entry["id"] for entry in report["entries"]]
        self.assertEqual(ids, self.uncertain["ids"])
        self.assertEqual(report["summary"]["uncertain_count"], 3)
        self.assertEqual(report["entries"][0]["action"], "manual_review_only")

    def test_unsupported_uncertain_schema_fails_closed(self):
        self._write("telegram_uncertain.json", {"version": 99, "ids": []})
        with self.assertRaisesRegex(ValueError, "schema is unsupported"):
            build_uncertain_report(self.root)

    def test_duplicate_or_invalid_ids_fail_closed(self):
        for ids in (["same", "same"], ["https://untrusted.example/private"]):
            with self.subTest(ids=ids):
                self._write(
                    "telegram_uncertain.json",
                    {"version": 2, "ids": ids, "created_at": {}},
                )
                with self.assertRaisesRegex(ValueError, "IDs are invalid"):
                    build_uncertain_report(self.root)

    def test_naive_report_time_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            build_uncertain_report(
                self.root,
                now=datetime(2026, 12, 13, 12, 0),
            )


if __name__ == "__main__":
    unittest.main()
