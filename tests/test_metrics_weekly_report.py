import json, tempfile, unittest
from test_support import IsolatedDataTestCase
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
from tools.metrics import update_metrics
from tools.weekly_report import build_ineligible_weapon_summary, build_report, send_report


class MetricsReportTests(IsolatedDataTestCase):
    def test_metrics_atomic_counter_and_14_day_retention(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "metrics.json"
            update_metrics(p, increments={"scans": 1, "alerts_sent": 2}, now=datetime(2026, 11, 13, tzinfo=timezone.utc))
            data = json.loads(p.read_text())
            self.assertEqual(data["2026-11-13"]["alerts_sent"], 2)
            self.assertFalse(p.with_name("metrics.json.tmp").exists())

    def test_report_from_fixture_metrics(self):
        report = build_report(
            {"2026-11-13": {"scans": 10, "scan_failures": 1, "alerts_sent": 8, "alerts_deferred": 3, "rblxvalue_requests": 12}},
            {"stale": False}, {"permanent": False}, 60,
            datetime(2026, 11, 13, tzinfo=timezone.utc),
        )
        self.assertIn("Scan success: 90.0%", report)
        self.assertIn("Alerts sent: 8 | deferred: 3", report)
        self.assertIn("12/60", report)
        self.assertIn("fresh", report)

    def test_ineligible_weapon_summary_reports_missing_price_and_low_sales(self):
        items = {}
        identities = {}
        for index in range(222):
            slug = f"item-{index}"
            items[slug] = {
                "name": f"Item {index}",
                "cash_price_usd": 10.0,
                "selected_marketplace": "chromas.gg",
                "price_sample_count": 3,
                "status": "verified",
            }
            if index < 214:
                identities[slug] = {
                    "robase_slug": slug,
                    "robase_name": f"Weapon {index}",
                    "bloxswaps_type": "knife" if index % 2 else "gun",
                }
        for index in range(24):
            row = items[f"item-{index}"]
            row["cash_price_usd"] = None
            row["selected_marketplace"] = None
            row["price_sample_count"] = 0
        for index in range(24, 28):
            items[f"item-{index}"]["price_sample_count"] = 2
        summary = build_ineligible_weapon_summary(
            {"expected_count": 222, "items_by_slug": items}, identities
        )
        self.assertIn("186/214 eligible; 28 ineligible", summary)
        self.assertIn("No Chroma.gg Price (7d) (24)", summary)
        self.assertIn("Fewer than 3 completed sales (4)", summary)
        self.assertIn("Weapon 0", summary)
        self.assertIn("Weapon 24 (2/3 sales)", summary)

    def test_ineligible_weapon_summary_fails_closed_on_incomplete_identity_map(self):
        with self.assertRaisesRegex(RuntimeError, "complete 222-item"):
            build_ineligible_weapon_summary(
                {"expected_count": 222, "items_by_slug": {}}, {}
            )

    def test_report_includes_watch_index_growth_and_oldest_age(self):
        report = build_report(
            {
                "2026-11-09": {"watch_index_size": 100, "oldest_watch_age_minutes": 120},
                "2026-11-10": {"watch_index_size": 125},
                "2026-11-13": {"watch_index_size": 160, "oldest_watch_age_minutes": 180},
            },
            now=datetime(2026, 11, 13, tzinfo=timezone.utc),
        )
        self.assertIn("Watch index: 100 -> 160 (+60 over sampled days)", report)
        self.assertIn("daily peak: 160", report)
        self.assertIn("oldest watched offer: 3.0h", report)
        self.assertNotIn("\\n", report)

    def test_report_uses_latest_available_watch_age_when_today_has_no_scan(self):
        report = build_report(
            {"2026-11-12": {"watch_index_size": 150, "oldest_watch_age_minutes": 90}},
            now=datetime(2026, 11, 13, tzinfo=timezone.utc),
        )
        self.assertIn("oldest watched offer: 1.5h", report)

    def test_report_marks_watch_growth_unavailable_without_samples(self):
        report = build_report({}, now=datetime(2026, 11, 13, tzinfo=timezone.utc))
        self.assertIn("Watch index growth: unavailable", report)

    def test_report_summarizes_feed_age_and_scanner_latency_separately(self):
        report = build_report(
            {
                "2026-11-13": {
                    "feed_age_at_alert_seconds_total": 172800,
                    "feed_age_at_alert_samples": 2,
                    "scanner_observed_to_alert_seconds_total": 60,
                    "scanner_observed_to_alert_samples": 2,
                }
            },
            now=datetime(2026, 11, 13, tzinfo=timezone.utc),
            alert_age_records=[{
                "listing_id": "trade-12345678",
                "source_ad_id": "post-123",
                "feed_first_seen_at_utc": "2026-11-11T00:00:00+00:00",
                "scanner_first_seen_at_utc": "2026-11-12T23:59:00+00:00",
                "alerted_at_utc": "2026-11-13T00:00:00+00:00",
                "feed_age_at_alert_seconds": 172800,
                "scanner_observed_to_alert_seconds": 60,
            }],
        )
        self.assertIn("avg feed age 1d 0h (n=2)", report)
        self.assertIn("avg scanner-observed delay 30s (n=2)", report)
        self.assertIn("per-offer details below", report)
        self.assertIn("trade-12345678: feed 2d 0h; scanner delay 1m 0s", report)

    def test_report_with_empty_metrics(self):
        self.assertIn("Scan success: 0.0%", build_report({}, now=datetime(2026, 11, 13, tzinfo=timezone.utc)))

    def test_report_optional_sections_use_real_line_breaks(self):
        report = build_report(
            {}, now=datetime(2026, 11, 13, tzinfo=timezone.utc),
            blocker_summary="Blockers", preflight_checks=["PASS"],
        )
        self.assertIn("\n\nBlockers", report)
        self.assertIn("\n\nPreflight checks: PASS", report)
        self.assertNotIn("\\n", report)


    def test_weekly_report_requires_telegram_api_ok_true(self):
        class Response:
            status = 200
            def read(self, limit):
                return b'{"ok":false,"description":"chat not found"}'
            def __enter__(self): return self
            def __exit__(self, *args): return False

        with patch("tools.weekly_report.TELEGRAM_OPENER.open", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "API rejected"):
                send_report("weekly status", token="placeholder", chat="123")

    def test_weekly_report_accepts_confirmed_telegram_delivery(self):
        class Response:
            status = 200
            def read(self, limit): return b'{"ok":true}'
            def __enter__(self): return self
            def __exit__(self, *args): return False

        with patch("tools.weekly_report.TELEGRAM_OPENER.open", return_value=Response()):
            self.assertTrue(send_report("weekly status", token="placeholder", chat="123"))

    def test_weekly_report_rejects_malformed_telegram_response(self):
        class Response:
            status = 200
            def read(self, limit): return b"not-json"
            def __enter__(self): return self
            def __exit__(self, *args): return False

        with patch("tools.weekly_report.TELEGRAM_OPENER.open", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "invalid response"):
                send_report("weekly status", token="placeholder", chat="123")

    def test_report_missing_metrics_file_is_represented_as_empty(self):
        with tempfile.TemporaryDirectory() as d:
            missing = Path(d) / "missing.json"
            self.assertFalse(missing.exists())
            self.assertIn("Scan success: 0.0%", build_report({}))


if __name__ == "__main__":
    unittest.main()
