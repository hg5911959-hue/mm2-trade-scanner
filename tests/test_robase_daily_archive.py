"""Unit tests for the Chroma.gg daily archive row builder."""

from test_support import IsolatedDataTestCase
from urllib.error import HTTPError

from tools.robase_daily_archive import (
    build_chromas_daily_rows,
    fetch_jina_document,
    validate_chromas_series_against_snapshot,
    trim_chart_to_completed_day,
    verify_bat_screenshot,
)


class ChromaDailyArchiveRowTests(IsolatedDataTestCase):
    def base_item(self, markets):
        return {
            "item": {"id": 123, "name": "Bat"},
            "from": "2026-10-05",
            "to": "2026-12-03",
            "markets": markets,
        }

    def test_jina_fetch_uses_free_reader_proxy_and_rate_interval(self):
        captured = {}
        delays = []

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self, limit):
                return b"Title: robase.gg\\nMarkdown Content:\\n{}"

        def fake_opener(request, timeout):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            captured["engine"] = request.get_header("X-engine")
            return FakeResponse()

        document = fetch_jina_document(
            "https://robase.gg/api.php?item=heat&days=365",
            request_opener=fake_opener,
            sleeper=delays.append,
            interval_seconds=3.2,
        )
        self.assertIn("Markdown Content:", document)
        self.assertEqual(
            captured["url"],
            "https://r.jina.ai/http://robase.gg/api.php?item=heat&days=365",
        )
        self.assertEqual(captured["timeout"], 30)
        self.assertEqual(captured["engine"], "direct")
        self.assertEqual(delays, [3.2])

    def test_direct_engine_401_falls_back_to_unauthenticated_reader(self):
        calls = []
        delays = []

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self, limit):
                return b"Title: robase.gg\\nMarkdown Content:\\n{}"

        def fake_opener(request, timeout):
            calls.append(request.get_header("X-engine"))
            if len(calls) == 1:
                raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)
            return FakeResponse()

        document = fetch_jina_document(
            "https://robase.gg/api.php?item=alienbeam&days=365",
            request_opener=fake_opener,
            sleeper=delays.append,
            interval_seconds=3.2,
        )
        self.assertIn("Markdown Content:", document)
        self.assertEqual(calls, ["direct", None])
        self.assertEqual(delays, [3.2, 3.2])

    def test_current_partial_day_is_trimmed_to_60_completed_chromas_days(self):
        payload = {
            "item": {"id": 123, "name": "Bat"},
            "from": "2025-12-04",
            "to": "2026-12-04",
            "markets": {"chromas": [
                {"day": "2025-12-04", "sold": 77, "price": 77.0},
                {"day": "2026-12-03", "sold": 2, "price": 3.0},
                {"day": "2026-12-04", "sold": 99, "price": 99.0},
            ]},
        }
        trimmed = trim_chart_to_completed_day(payload, "2026-12-03")
        self.assertEqual(trimmed["from"], "2026-10-05")
        self.assertEqual(trimmed["to"], "2026-12-03")
        self.assertEqual([p["day"] for p in trimmed["markets"]["chromas"]], ["2026-12-03"])
        rows = build_chromas_daily_rows("bat", trimmed, 0.05)
        self.assertEqual(len(rows), 60)
        self.assertEqual(rows[-1]["date"], "2026-12-03")

    def test_current_partial_day_trim_rejects_unexpected_date_window(self):
        payload = self.base_item({"chromas": []})
        payload["to"] = "2026-12-05"
        with self.assertRaises(ValueError):
            trim_chart_to_completed_day(payload, "2026-12-03")

    def test_history_window_rejects_api_start_after_required_60_day_start(self):
        payload = self.base_item({"chromas": []})
        payload["from"] = "2026-10-06"
        with self.assertRaises(ValueError):
            trim_chart_to_completed_day(payload, "2026-12-03")

    def test_missing_daily_series_is_allowed_only_when_7d_snapshot_has_no_sales(self):
        empty_snapshot = {"selected_marketplace_sold_7d": 0, "cash_price_usd": None}
        self.assertEqual(validate_chromas_series_against_snapshot(None, empty_snapshot, "bat"), {})
        self.assertEqual(
            validate_chromas_series_against_snapshot({"starpets": []}, empty_snapshot, "bat"),
            {"starpets": []},
        )
        with self.assertRaises(ValueError):
            validate_chromas_series_against_snapshot(
                None,
                {"selected_marketplace_sold_7d": 5, "cash_price_usd": 2.81},
                "bat",
            )
        with self.assertRaises(ValueError):
            validate_chromas_series_against_snapshot(
                {"chromas": []},
                {"selected_marketplace_sold_7d": 0, "cash_price_usd": 2.81},
                "bat",
            )
        with self.assertRaises(ValueError):
            validate_chromas_series_against_snapshot(
                [],
                empty_snapshot,
                "bat",
            )
        with self.assertRaises(ValueError):
            validate_chromas_series_against_snapshot(
                None,
                {"selected_marketplace_sold_7d": 0},
                "bat",
            )

    def test_absent_chromas_series_creates_zero_sale_blank_price_rows(self):
        rows = build_chromas_daily_rows("bat", self.base_item({}), 0.05)
        self.assertEqual(len(rows), 60)
        self.assertEqual(sum(row["chromas_sold"] for row in rows), 0)
        self.assertTrue(all(row["chromas_price_after_fee"] == "" for row in rows))
        self.assertEqual(rows[0]["date"], "2026-10-05")
        self.assertEqual(rows[-1]["date"], "2026-12-03")

    def test_null_chromas_series_creates_zero_sale_blank_price_rows(self):
        rows = build_chromas_daily_rows("bat", self.base_item({"chromas": None}), 0.05)
        self.assertEqual(len(rows), 60)
        self.assertTrue(all(row["chromas_sold"] == 0 for row in rows))
        self.assertTrue(all(row["chromas_price_after_fee"] == "" for row in rows))

    def test_chromas_daily_price_is_after_explicit_fee(self):
        payload = self.base_item(
            {"chromas": [{"day": "2026-11-24", "sold": 9, "price": 2.81}]}
        )
        rows = build_chromas_daily_rows("bat", payload, 0.05)
        bat_day = next(row for row in rows if row["date"] == "2026-11-24")
        self.assertEqual(bat_day["chromas_sold"], 9)
        self.assertAlmostEqual(bat_day["chromas_price_after_fee"], 2.6695, places=7)
        self.assertEqual(round(bat_day["chromas_price_after_fee"], 2), 2.67)

    def test_numeric_string_sales_and_prices_are_supported(self):
        payload = self.base_item(
            {"chromas": [{"day": "2026-11-24", "sold": "9", "price": "2.81"}]}
        )
        rows = build_chromas_daily_rows("bat", payload, 0.05)
        bat_day = next(row for row in rows if row["date"] == "2026-11-24")
        self.assertEqual(bat_day["chromas_sold"], 9)
        self.assertAlmostEqual(bat_day["chromas_price_after_fee"], 2.6695, places=7)

    def test_duplicate_or_out_of_window_chromas_days_fail_closed(self):
        duplicate = self.base_item(
            {
                "chromas": [
                    {"day": "2026-11-24", "sold": 9, "price": 2.81},
                    {"day": "2026-11-24", "sold": 8, "price": 2.80},
                ]
            }
        )
        outside = self.base_item(
            {"chromas": [{"day": "2025-12-04", "sold": 1, "price": 2.81}]}
        )
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", duplicate, 0.05)
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", outside, 0.05)

    def test_malformed_market_payload_and_bad_date_window_fail_closed(self):
        malformed = self.base_item({"chromas": "not-a-list"})
        bad_window = self.base_item({"chromas": []})
        bad_window["from"] = "2026-10-06"
        missing_sold = self.base_item(
            {"chromas": [{"day": "2026-11-24", "price": 2.81}]}
        )
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", malformed, 0.05)
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", bad_window, 0.05)
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", missing_sold, 0.05)

    def test_bat_screenshot_verification_checks_after_fee_price_and_sales(self):
        bat_api = {
            "item": {"id": 44, "name": "Bat"},
            "markets": {
                "chromas": [
                    {"day": "2026-11-24", "sold": "9", "price": "2.81"}
                ]
            },
        }
        result = verify_bat_screenshot(bat_api, 0.05)
        self.assertTrue(result["matches_screenshot"])
        self.assertEqual(result["sold"], 9)
        self.assertAlmostEqual(result["after_fee_price"], 2.6695, places=7)
        self.assertEqual(result["price_display_2dp"], 2.67)

        mismatch = {
            "item": {"id": 44, "name": "Bat"},
            "markets": {"chromas": [{"day": "2026-11-24", "sold": 8, "price": 2.81}]},
        }
        self.assertFalse(verify_bat_screenshot(mismatch, 0.05)["matches_screenshot"])

    def test_invalid_fee_and_item_identity_fail_closed(self):
        payload = self.base_item({"chromas": []})
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", payload, 1.0)
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("../bat", payload, 0.05)
        payload["item"]["name"] = ""
        with self.assertRaises(ValueError):
            build_chromas_daily_rows("bat", payload, 0.05)

