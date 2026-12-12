import csv
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import scanner
from test_support import IsolatedDataTestCase
from tools.alert_freshness import (
    append_alert_freshness,
    build_alert_freshness_record,
    validate_alert_freshness_document,
)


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
            now = datetime.now(UTC).replace(microsecond=0)
            listing = {
                "id": "trade-1",
                "source": "bloxswaps",
                "source_ad_id": "post-1",
                "url": "https://bloxswaps.com/trade-mm2?trade-id=trade-1",
                "owner_url": "",
                "valuation_mode": "cash",
                "first_seen_at_utc": (now - timedelta(days=1)).isoformat(),
                "scanner_first_seen_at_utc": (now - timedelta(days=1)).isoformat(),
                "feed_first_seen_at_utc": (now - timedelta(days=2)).isoformat(),
                "alert_attempted_at_utc": now.isoformat(),
                "alerted_at_utc": now.isoformat(),
            }
            opportunity = {
                "difference": 3.0,
                "cash_profit_worst": 3.0,
                "margin": 0.2,
                "give_total": 10.0,
                "receive_total": 13.0,
            }

            freshness = Path(directory) / "alert_freshness.json"
            with (
                patch.object(scanner, "HISTORY_FILE", history),
                patch.object(scanner, "ALERT_FRESHNESS_FILE", freshness),
            ):
                scanner.append_history(listing, opportunity)

            with history.open("r", encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))
            durable = json.loads(freshness.read_text(encoding="utf-8"))

        self.assertEqual(row["feed_age_at_alert_seconds"], "172800.0")
        self.assertEqual(row["scanner_observed_to_alert_seconds"], "86400.0")
        self.assertEqual(durable["records"][0]["feed_age_at_alert_seconds"], 172800)
        self.assertEqual(durable["records"][0]["scanner_observed_to_alert_seconds"], 86400)
        self.assertEqual(
            set(durable["records"][0]),
            {
                "listing_id", "source_ad_id", "feed_first_seen_at_utc",
                "scanner_first_seen_at_utc", "alerted_at_utc",
                "feed_age_at_alert_seconds", "scanner_observed_to_alert_seconds",
            },
        )
        self.assertEqual(validate_alert_freshness_document(durable), [])

    def test_missing_or_future_timestamps_are_not_inferred(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history.csv"
            now = datetime.now(UTC).replace(microsecond=0)
            future = (now + timedelta(days=1)).isoformat()
            listing = {
                "id": "trade-2",
                "source": "bloxswaps",
                "source_ad_id": "post-2",
                "url": "https://bloxswaps.com/trade-mm2?trade-id=trade-2",
                "owner_url": "",
                "valuation_mode": "cash",
                "first_seen_at_utc": future,
                "scanner_first_seen_at_utc": future,
                "feed_first_seen_at_utc": "",
                "alert_attempted_at_utc": now.isoformat(),
                "alerted_at_utc": now.isoformat(),
            }
            opportunity = {
                "difference": 3.0,
                "cash_profit_worst": 3.0,
                "margin": 0.2,
                "give_total": 10.0,
                "receive_total": 13.0,
            }

            freshness = Path(directory) / "alert_freshness.json"
            with (
                patch.object(scanner, "HISTORY_FILE", history),
                patch.object(scanner, "ALERT_FRESHNESS_FILE", freshness),
            ):
                scanner.append_history(listing, opportunity)

            with history.open("r", encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))
            durable = json.loads(freshness.read_text(encoding="utf-8"))

        self.assertEqual(row["feed_age_at_alert_seconds"], "")
        self.assertEqual(row["scanner_observed_to_alert_seconds"], "")
        self.assertIsNone(durable["records"][0]["feed_age_at_alert_seconds"])
        self.assertIsNone(durable["records"][0]["scanner_observed_to_alert_seconds"])


    def test_alert_freshness_prunes_old_records_and_rejects_extra_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alert_freshness.json"
            now = datetime.now(UTC).replace(microsecond=0)
            old_alerted = (now - timedelta(days=8)).isoformat()
            old_listing = {
                "id": "old-trade",
                "source_ad_id": "old-post",
                "feed_first_seen_at_utc": (now - timedelta(days=10)).isoformat(),
                "scanner_first_seen_at_utc": (now - timedelta(days=9)).isoformat(),
            }
            old_record = build_alert_freshness_record(old_listing, alerted_at=old_alerted)
            path.write_text(json.dumps({
                "schema_version": 1,
                "window_days": 7,
                "records": [old_record],
            }), encoding="utf-8")
            stale = append_alert_freshness(
                path,
                {"id": "stale-trade"},
                alerted_at=old_alerted,
                now=now,
            )
            self.assertEqual(stale["records"], [])
            listing = {
                "id": "new-trade",
                "source_ad_id": "new-post",
                "feed_first_seen_at_utc": (now - timedelta(hours=2)).isoformat(),
                "scanner_first_seen_at_utc": (now - timedelta(minutes=1)).isoformat(),
            }
            document = append_alert_freshness(path, listing, alerted_at=now.isoformat(), now=now)
            self.assertEqual([row["listing_id"] for row in document["records"]], ["new-trade"])
            duplicate = append_alert_freshness(path, listing, alerted_at=now.isoformat(), now=now)
            self.assertEqual(len(duplicate["records"]), 1)

            corrupt = json.loads(path.read_text(encoding="utf-8"))
            corrupt["records"][0]["profit_cash_usd"] = 12.0
            path.write_text(json.dumps(corrupt), encoding="utf-8")
            before = path.read_text(encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "disallowed fields"):
                append_alert_freshness(path, listing, alerted_at=now.isoformat(), now=now)
            self.assertEqual(path.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
