import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scanner
from test_support import IsolatedDataTestCase


class AlertFreshnessHistoryTests(IsolatedDataTestCase):
    def test_feed_and_scanner_first_seen_are_distinct(self):
        listings = [{
            "id": "trade-1",
            "source": "bloxswaps",
            "source_ad_id": "post-1",
            "posted_at": "2026-12-10T00:00:00Z",
        }]
        first_seen_ads = {"post-1": "2026-12-11T00:00:00Z"}

        result, changed = scanner._assign_first_seen_timestamps(
            listings,
            ["post-1"],
            first_seen_ads,
            "2026-12-12T00:00:00Z",
        )

        self.assertFalse(changed)
        self.assertEqual(result["post-1"], "2026-12-11T00:00:00Z")
        self.assertEqual(
            listings[0]["feed_first_seen_at_utc"],
            "2026-12-10T00:00:00+00:00",
        )
        self.assertEqual(
            listings[0]["scanner_first_seen_at_utc"],
            "2026-12-11T00:00:00+00:00",
        )
        # Keep the legacy field's established scanner-first-seen meaning.
        self.assertEqual(
            listings[0]["first_seen_at_utc"],
            "2026-12-11T00:00:00Z",
        )

    def test_history_records_per_offer_feed_age_and_scanner_latency(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history.csv"
            listing = {
                "id": "trade-1",
                "url": "https://bloxswaps.com/trade-mm2?trade-id=trade-1",
                "owner_url": "",
                "valuation_mode": "cash",
                "first_seen_at_utc": "2026-12-11T00:00:00Z",
                "scanner_first_seen_at_utc": "2026-12-11T00:00:00+00:00",
                "feed_first_seen_at_utc": "2026-12-10T00:00:00+00:00",
                "alert_attempted_at_utc": "2026-12-12T00:00:00Z",
                "alerted_at_utc": "2026-12-12T00:00:00Z",
            }
            opportunity = {
                "difference": 3.0,
                "cash_profit_worst": 3.0,
                "margin": 0.2,
                "give_total": 10.0,
                "receive_total": 13.0,
            }

            with patch.object(scanner, "HISTORY_FILE", history):
                scanner.append_history(listing, opportunity)

            with history.open("r", encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["feed_age_at_alert_seconds"], "172800.0")
        self.assertEqual(row["scanner_observed_to_alert_seconds"], "86400.0")
        self.assertEqual(row["feed_first_seen_at_utc"], "2026-12-10T00:00:00+00:00")
        self.assertEqual(row["scanner_first_seen_at_utc"], "2026-12-11T00:00:00+00:00")

    def test_missing_or_future_timestamps_are_not_inferred(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history.csv"
            listing = {
                "id": "trade-2",
                "url": "https://bloxswaps.com/trade-mm2?trade-id=trade-2",
                "owner_url": "",
                "valuation_mode": "cash",
                "first_seen_at_utc": "2026-12-13T00:00:00Z",
                "scanner_first_seen_at_utc": "2026-12-13T00:00:00Z",
                "feed_first_seen_at_utc": "",
                "alert_attempted_at_utc": "2026-12-12T00:00:00Z",
                "alerted_at_utc": "2026-12-12T00:00:00Z",
            }
            opportunity = {
                "difference": 3.0,
                "cash_profit_worst": 3.0,
                "margin": 0.2,
                "give_total": 10.0,
                "receive_total": 13.0,
            }

            with patch.object(scanner, "HISTORY_FILE", history):
                scanner.append_history(listing, opportunity)

            with history.open("r", encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["feed_age_at_alert_seconds"], "")
        self.assertEqual(row["scanner_observed_to_alert_seconds"], "")


if __name__ == "__main__":
    unittest.main()
