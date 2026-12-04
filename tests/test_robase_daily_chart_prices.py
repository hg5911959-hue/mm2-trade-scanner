import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from test_support import IsolatedDataTestCase

from tools.robase_daily_chart_prices import (
    DEFAULT_HISTORY,
    FIELDS,
    chromas_points_or_empty,
    parse_chromas_fee_from_reader_text,
    parse_jina_reader_json,
    expected_weapon_slugs,
    get_marketplace_fee,
    load_daily_prices,
    load_exact_previous_day_prices,
    load_previous_day_prices,
    previous_completed_day,
)


class DailyChartPriceLookupTests(IsolatedDataTestCase):
    def _write(self, rows):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "history.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_default_history_is_chromas_only(self):
        self.assertEqual(DEFAULT_HISTORY.name, "weapons_daily_chromas_after_fees.csv")

    def test_marketplace_fee_requires_explicit_finite_rate(self):
        self.assertAlmostEqual(get_marketplace_fee({"star": 0.32}, "star"), 0.32)
        for fees, code in (
            ({}, "new-market"),
            ({"star": float("nan")}, "star"),
            ({"star": float("inf")}, "star"),
            ({"star": -0.01}, "star"),
            ({"star": 1.0}, "star"),
            ({"star": True}, "star"),
        ):
            with self.subTest(fees=fees, code=code):
                with self.assertRaises(ValueError):
                    get_marketplace_fee(fees, code)

    def test_absent_or_null_chromas_series_means_zero_sales_not_catalogue_failure(self):
        self.assertEqual(chromas_points_or_empty({}), [])
        self.assertEqual(chromas_points_or_empty({"starpets": []}), [])
        self.assertEqual(chromas_points_or_empty({"chromas": None}), [])
        points = [{"day": "2026-11-24", "sold": 9, "price": 3.2}]
        self.assertEqual(chromas_points_or_empty({"chromas": points}), points)

    def test_malformed_chromas_series_still_fails_closed(self):
        for markets in (None, [], {"chromas": "not-a-list"}, {"chromas": {}}):
            with self.subTest(markets=markets):
                with self.assertRaises(ValueError):
                    chromas_points_or_empty(markets)

    def test_jina_reader_json_parser_unwraps_markdown_and_escaped_underscores(self):
        document = r"""Title: robase.gg
URL Source: https://robase.gg/api.php?item=heat&days=365
Markdown Content:
{"item":{"name":"Chroma\\_Heat"},"price\\_days":365,"markets":{"chromas":[{"day":"2026-11-24","sold":9,"price":2.81}]}}"""
        parsed = parse_jina_reader_json(document)
        self.assertEqual(parsed["item"]["name"], "Chroma_Heat")
        self.assertEqual(parsed["price_days"], 365)
        self.assertEqual(parsed["markets"]["chromas"][0]["sold"], 9)

    def test_jina_reader_json_parser_fails_closed_on_invalid_documents(self):
        for document in ("", "Title: ROBASE", "Markdown Content:\n{"):
            with self.subTest(document=document):
                with self.assertRaises(ValueError):
                    parse_jina_reader_json(document)

    def test_chromas_fee_parser_requires_one_explicit_consistent_fee(self):
        homepage = "Marketplaces keep part of each sale: StarPets 32%, chromas.gg 5%, bhopp.com 5%."
        self.assertEqual(parse_chromas_fee_from_reader_text(homepage), 0.05)
        self.assertEqual(
            parse_chromas_fee_from_reader_text(homepage + " chromas.gg 5%"),
            0.05,
        )
        with self.assertRaises(ValueError):
            parse_chromas_fee_from_reader_text("No marketplace fee is shown.")
        with self.assertRaises(ValueError):
            parse_chromas_fee_from_reader_text("chromas.gg 5% then chromas.gg 6%")

    def test_previous_day_uses_algeria_calendar_date_not_utc_date(self):
        now = datetime(2026, 11, 25, 23, 30, tzinfo=timezone.utc)
        self.assertEqual(previous_completed_day(now), "2026-11-25")

    def test_naive_clock_is_rejected(self):
        with self.assertRaises(ValueError):
            previous_completed_day(datetime(2026, 11, 25, 12, 0))

    def test_previous_day_returns_exact_chromas_gg_price(self):
        path = self._write([
            {"robase_slug": "bat", "item_id": "628", "item_name": "Bat", "date": "2026-11-24", "chromas_sold": "9", "chromas_price_after_fee": "2.67"},
            {"robase_slug": "heat", "item_id": "1", "item_name": "Heat", "date": "2026-11-24", "chromas_sold": "0", "chromas_price_after_fee": ""},
        ])
        now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
        target, rows = load_previous_day_prices(path, {"bat", "heat"}, now=now)
        self.assertEqual(target, "2026-11-24")
        self.assertEqual(rows["bat"]["cash_price_usd"], 2.67)
        self.assertEqual(rows["bat"]["chromas_sold"], 9)
        self.assertEqual(rows["bat"]["source"], "ROBASE Chroma.gg daily price after fee")
        self.assertIsNone(rows["heat"]["cash_price_usd"])
        self.assertEqual(rows["heat"]["status"], "unavailable_no_priced_sales")

    def test_missing_weapon_fails_closed(self):
        path = self._write([
            {"robase_slug": "bat", "item_id": "628", "item_name": "Bat", "date": "2026-11-24", "chromas_sold": "9", "chromas_price_after_fee": "2.67"},
        ])
        with self.assertRaisesRegex(ValueError, "incomplete daily weapon coverage"):
            load_daily_prices(path, "2026-11-24", {"bat", "heat"})

    def test_one_or_two_daily_sales_are_not_alert_eligible(self):
        path = self._write([
            {"robase_slug": "bat", "item_id": "628", "item_name": "Bat", "date": "2026-11-24", "chromas_sold": "1", "chromas_price_after_fee": "3.72"},
        ])
        row = load_daily_prices(path, "2026-11-24", {"bat"})["bat"]
        self.assertEqual(row["status"], "low_sample_daily_close")
        self.assertFalse(row["eligible_for_cash_alerts"])

    def test_duplicate_weapon_day_fails_closed(self):
        row = {"robase_slug": "bat", "item_id": "628", "item_name": "Bat", "date": "2026-11-24", "chromas_sold": "9", "chromas_price_after_fee": "2.67"}
        path = self._write([row, row])
        with self.assertRaisesRegex(ValueError, "duplicate weapon/date"):
            load_daily_prices(path, "2026-11-24", {"bat"})

    def test_non_finite_daily_prices_are_rejected(self):
        for bad_price in ("NaN", "Infinity", "-Infinity", "0", "-1"):
            with self.subTest(price=bad_price):
                path = self._write([
                    {"robase_slug": "bat", "item_id": "628", "item_name": "Bat",
                     "date": "2026-11-24", "chromas_sold": "3",
                     "chromas_price_after_fee": bad_price},
                ])
                with self.assertRaisesRegex(ValueError, "invalid priced-sales observation"):
                    load_daily_prices(path, "2026-11-24", {"bat"})

    def test_malformed_csv_row_is_rejected(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "history.csv"
        path.write_text(
            ",".join(FIELDS) + "\n"
            + "bat,628,Bat,2026-11-24,3,3.72,unexpected\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "malformed CSV row"):
            load_daily_prices(path, "2026-11-24", {"bat"})

    def test_exact_identity_map_rejects_duplicate_robase_slugs(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "identity.json"
        path.write_text(json.dumps({
            "a": {"robase_slug": "bat"},
            "b": {"robase_slug": "bat"},
        }), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique, non-empty ROBASE slugs"):
            expected_weapon_slugs(path, expected_count=2)

    def test_exact_identity_map_is_required_for_weapon_universe(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "identity.json"
        path.write_text(json.dumps({"a": {"robase_slug": "bat"}, "b": {"robase_slug": "heat"}}), encoding="utf-8")
        self.assertEqual(expected_weapon_slugs(path, expected_count=2), {"bat", "heat"})
        history = self._write([
            {"robase_slug": "bat", "item_id": "628", "item_name": "Bat", "date": "2026-11-24", "chromas_sold": "9", "chromas_price_after_fee": "2.67"},
            {"robase_slug": "heat", "item_id": "1", "item_name": "Heat", "date": "2026-11-24", "chromas_sold": "0", "chromas_price_after_fee": ""},
        ])
        target, prices = load_exact_previous_day_prices(
            history,
            path,
            now=datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc),
            expected_count=2,
        )
        self.assertEqual(target, "2026-11-24")
        self.assertEqual(prices["bat"]["cash_price_usd"], 2.67)


if __name__ == "__main__":
    unittest.main()
