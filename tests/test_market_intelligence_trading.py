import unittest
from datetime import datetime, timezone

from test_support import IsolatedDataTestCase
from market_intelligence.trading import build_price_index, evaluate_trade, value_portfolio

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def snapshot():
    return {
        "price_basis": "chromas_gg_7d_price",
        "catalog_complete": True,
        "catalog_expected_count": 222,
        "fetched_at_utc": "2026-12-03T11:55:00Z",
        "items": [
            {"name": "Turkey", "robase_slug": "turkey", "bloxswaps_slug": "turkey-k", "robase_category": "Godly", "source": "https://robase.gg/item/turkey",
             "price_basis": "chromas_gg_7d_price", "status": "verified", "selected_marketplace": "chromas.gg",
             "price_window_days": 7, "selected_marketplace_sold_7d": 12,
             "marketplace_prices": {"chromas.gg": {"marketplace": "chromas.gg", "sold_7d": 12, "price_usd": 29.10}},
             "cash_price_usd": 29.10, "last_checked_at_utc": "2026-12-03T11:55:00Z"},
            {"name": "Raygun", "robase_slug": "raygun", "bloxswaps_slug": "raygun-g", "robase_category": "Godly", "source": "https://robase.gg/item/raygun",
             "price_basis": "chromas_gg_7d_price", "status": "verified", "selected_marketplace": "chromas.gg",
             "price_window_days": 7, "selected_marketplace_sold_7d": 8,
             "marketplace_prices": {"chromas.gg": {"marketplace": "chromas.gg", "sold_7d": 8, "price_usd": 31.48}},
             "cash_price_usd": 31.48, "last_checked_at_utc": "2026-12-03T11:55:00Z"},
            {"name": "Low Sample", "robase_slug": "low-sample", "bloxswaps_slug": "low-sample-k", "robase_category": "Rare", "source": "https://robase.gg/item/low-sample",
             "price_basis": "chromas_gg_7d_price", "status": "verified", "selected_marketplace": "chromas.gg",
             "price_window_days": 7, "selected_marketplace_sold_7d": 2,
             "marketplace_prices": {"chromas.gg": {"marketplace": "chromas.gg", "sold_7d": 2, "price_usd": 9.00}},
             "cash_price_usd": 9.00, "last_checked_at_utc": "2026-12-03T11:55:00Z"},
            {"name": "Other Market", "robase_slug": "other-market", "bloxswaps_slug": "other-market-g", "robase_category": "Rare", "source": "https://robase.gg/item/other-market",
             "price_basis": "chromas_gg_7d_price", "status": "verified", "selected_marketplace": None,
             "price_window_days": 7, "selected_marketplace_sold_7d": 0,
             "marketplace_prices": {"chromas.gg": {"marketplace": "chromas.gg", "sold_7d": 0, "price_usd": None}},
             "cash_price_usd": None, "last_checked_at_utc": "2026-12-03T11:55:00Z"},
        ] + [
            {"name": f"Unpriced item {index}", "robase_slug": f"unpriced-{index}", "bloxswaps_slug": f"unpriced-{index}-k", "robase_category": "Common",
             "source": f"https://robase.gg/item/unpriced-{index}",
             "price_basis": "chromas_gg_7d_price", "status": "verified",
             "selected_marketplace": None, "selected_marketplace_sold_7d": 0,
             "price_window_days": 7, "cash_price_usd": None,
             "marketplace_prices": {"chromas.gg": {"marketplace": "chromas.gg", "sold_7d": 0, "price_usd": None}}}
            for index in range(218)
        ],
    }


class TradingEvaluatorTests(IsolatedDataTestCase):
    def test_only_verified_chromas_seven_day_rows_are_indexed(self):
        self.assertEqual(set(build_price_index(snapshot(), now=NOW)), {"turkey", "raygun"})

    def test_unselected_zero_sale_row_must_reconcile_sales_count(self):
        data = snapshot()
        del data["items"][3]["selected_marketplace_sold_7d"]
        with self.assertRaisesRegex(ValueError, "inconsistent sales or price"):
            build_price_index(data, now=NOW)

    def test_unselected_zero_sale_row_rejects_boolean_sales_count(self):
        data = snapshot()
        data["items"][3]["selected_marketplace_sold_7d"] = False
        with self.assertRaisesRegex(ValueError, "inconsistent sales or price"):
            build_price_index(data, now=NOW)

    def test_trade_sides_must_be_sequences_of_items_not_strings(self):
        with self.assertRaisesRegex(ValueError, "both give and receive"):
            evaluate_trade("Turkey", [{"name": "Raygun"}], snapshot(), now=NOW)
        with self.assertRaisesRegex(ValueError, "both give and receive"):
            evaluate_trade([{"name": "Turkey"}], "Raygun", snapshot(), now=NOW)

    def test_trade_uses_chromas_seller_proceeds(self):
        result = evaluate_trade([{"name": "Turkey"}], [{"name": "Raygun"}],
                                snapshot(), now=NOW)
        self.assertEqual(result["recommendation"], "positive_cash_spread")
        self.assertEqual(result["cash_delta_usd"], "2.38")

    def test_multiple_quantities_are_counted(self):
        result = evaluate_trade([{"name": "Turkey"}],
                                [{"name": "Raygun", "quantity": 2}],
                                snapshot(), now=NOW)
        self.assertEqual(result["receive_net_7d_usd"], "62.96")
        self.assertEqual(result["cash_delta_usd"], "33.86")

    def test_low_sample_item_makes_result_incomplete(self):
        result = evaluate_trade([{"name": "Turkey"}], [{"name": "Low Sample"}],
                                snapshot(), now=NOW)
        self.assertEqual(result["recommendation"], "insufficient_data")
        self.assertEqual(result["missing_or_ineligible_items"], ["Low Sample"])
        self.assertIsNone(result["cash_delta_usd"])

    def test_other_market_is_not_a_fallback(self):
        data = snapshot()
        data["items"][3]["selected_marketplace"] = "starpets.gg"
        with self.assertRaisesRegex(ValueError, "non-Chroma marketplace"):
            evaluate_trade([{"name": "Turkey"}], [{"name": "Other Market"}],
                           data, now=NOW)

    def test_selected_price_must_match_chromas_marketplace_breakdown(self):
        data = snapshot()
        data["items"][0]["cash_price_usd"] = 99.00
        with self.assertRaisesRegex(ValueError, "does not match Chroma.gg"):
            build_price_index(data, now=NOW)

    def test_selected_sales_must_match_chromas_marketplace_breakdown(self):
        data = snapshot()
        data["items"][0]["selected_marketplace_sold_7d"] = 99
        with self.assertRaisesRegex(ValueError, "sales count mismatch"):
            build_price_index(data, now=NOW)

    def test_invalid_price_index_limits_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "max_age_seconds"):
            build_price_index(snapshot(), now=NOW, max_age_seconds=0)
        with self.assertRaisesRegex(ValueError, "min_sales_7d"):
            build_price_index(snapshot(), now=NOW, min_sales_7d=0)

    def test_boolean_schema_version_cannot_be_valued(self):
        portfolio = {"schema_version": True, "positions": {}}
        with self.assertRaisesRegex(ValueError, "portfolio schema"):
            value_portfolio(portfolio, snapshot(), now=NOW)

    def test_non_usd_portfolio_cannot_be_valued_as_usd(self):
        portfolio = {"schema_version": 1, "currency": "EUR", "positions": {}}
        with self.assertRaisesRegex(ValueError, "currency must be USD"):
            value_portfolio(portfolio, snapshot(), now=NOW)

    def test_stale_snapshot_fails_closed(self):
        data = snapshot()
        data["fetched_at_utc"] = "2026-12-03T10:00:00Z"
        with self.assertRaisesRegex(ValueError, "stale"):
            build_price_index(data, now=NOW)

    def test_future_snapshot_fails_closed(self):
        data = snapshot()
        data["fetched_at_utc"] = "2026-12-03T12:01:00Z"
        with self.assertRaisesRegex(ValueError, "future"):
            build_price_index(data, now=NOW)

    def test_incomplete_catalogue_fails_closed(self):
        data = snapshot()
        data["catalog_complete"] = False
        with self.assertRaisesRegex(ValueError, "incomplete"):
            build_price_index(data, now=NOW)

    def test_catalogue_rejects_unverified_rows_even_when_marked_complete(self):
        data = snapshot()
        data["items"][10]["status"] = "unverified"
        with self.assertRaisesRegex(ValueError, "unverified item row"):
            build_price_index(data, now=NOW)

    def test_catalogue_rejects_wrong_robase_source_identity(self):
        data = snapshot()
        data["items"][0]["source"] = "https://robase.gg/item/not-turkey"
        with self.assertRaisesRegex(ValueError, "source identity mismatch"):
            build_price_index(data, now=NOW)

    def test_catalogue_rejects_invalid_slug_and_category(self):
        data = snapshot()
        data["items"][0]["robase_slug"] = "../turkey"
        with self.assertRaisesRegex(ValueError, "invalid ROBASE source slug"):
            build_price_index(data, now=NOW)
        data = snapshot()
        data["items"][0]["robase_category"] = "Pet"
        with self.assertRaisesRegex(ValueError, "invalid ROBASE weapon category"):
            build_price_index(data, now=NOW)

    def test_catalogue_requires_unique_bloxswaps_weapon_identity(self):
        data = snapshot()
        data["items"][1]["bloxswaps_slug"] = data["items"][0]["bloxswaps_slug"]
        with self.assertRaisesRegex(ValueError, "duplicate BloxSwaps weapon identity"):
            build_price_index(data, now=NOW)

    def test_catalogue_rejects_missing_bloxswaps_weapon_identity(self):
        data = snapshot()
        del data["items"][0]["bloxswaps_slug"]
        with self.assertRaisesRegex(ValueError, "BloxSwaps weapon identity"):
            build_price_index(data, now=NOW)

    def test_catalogue_must_declare_exact_222_item_universe(self):
        data = snapshot()
        data["catalog_expected_count"] = 221
        with self.assertRaisesRegex(ValueError, "exact 222-item universe"):
            build_price_index(data, now=NOW)

    def test_catalogue_row_count_must_match_declared_universe(self):
        data = snapshot()
        data["items"].pop()
        with self.assertRaisesRegex(ValueError, "row count"):
            build_price_index(data, now=NOW)

    def test_wrong_price_basis_fails_closed(self):
        data = snapshot()
        data["price_basis"] = "all_marketplaces"
        with self.assertRaisesRegex(ValueError, "Chroma.gg 7d"):
            build_price_index(data, now=NOW)

    def test_unpriced_rows_must_still_have_valid_verification_timestamps(self):
        data = snapshot()
        data["items"][3]["last_checked_at_utc"] = "not-a-timestamp"
        with self.assertRaisesRegex(ValueError, "verification timestamp is invalid"):
            build_price_index(data, now=NOW)

    def test_negative_selected_market_price_is_rejected(self):
        data = snapshot()
        data["items"][0]["cash_price_usd"] = -1
        data["items"][0]["marketplace_prices"]["chromas.gg"]["price_usd"] = -1
        with self.assertRaisesRegex(ValueError, "must be positive"):
            build_price_index(data, now=NOW)

    def test_non_string_item_names_are_rejected(self):
        data = snapshot()
        data["items"][0]["name"] = 123
        with self.assertRaisesRegex(ValueError, "name must be a string"):
            build_price_index(data, now=NOW)

    def test_future_item_timestamp_is_excluded(self):
        data = snapshot()
        data["items"][0]["last_checked_at_utc"] = "2026-12-03T12:01:00Z"
        index = build_price_index(data, now=NOW)
        self.assertNotIn("turkey", index)
        self.assertIn("raygun", index)

    def test_duplicate_identity_is_rejected(self):
        data = snapshot()
        data["items"].append(dict(data["items"][0], name=" turkey "))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_price_index(data, now=NOW)

    def test_duplicate_side_item_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evaluate_trade([{"name": "Turkey"}, {"name": " turkey "}],
                           [{"name": "Raygun"}], snapshot(), now=NOW)

    def test_invalid_quantity_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "quantity"):
            evaluate_trade([{"name": "Turkey", "quantity": 0}],
                           [{"name": "Raygun"}], snapshot(), now=NOW)

    def test_negative_spread_is_not_recommended(self):
        result = evaluate_trade([{"name": "Raygun"}], [{"name": "Turkey"}],
                                snapshot(), now=NOW)
        self.assertEqual(result["recommendation"], "negative_cash_spread")
        self.assertEqual(result["cash_delta_usd"], "-2.38")

    def test_empty_side_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "both give and receive"):
            evaluate_trade([], [{"name": "Turkey"}], snapshot(), now=NOW)

    def test_portfolio_value_uses_verified_seller_proceeds(self):
        portfolio = {
            "schema_version": 1,
            "positions": {
                "turkey": {"name": "Turkey", "quantity": 1, "cost_basis_usd": "31.00"},
                "raygun": {"name": "Raygun", "quantity": 2, "cost_basis_usd": "40.00"},
            },
        }
        result = value_portfolio(portfolio, snapshot(), now=NOW)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["cost_basis_usd"], "71.00")
        self.assertEqual(result["market_value_net_7d_usd"], "92.06")
        self.assertEqual(result["unrealized_profit_usd"], "21.06")

    def test_portfolio_value_fails_closed_when_any_item_is_unpriced(self):
        portfolio = {
            "schema_version": 1,
            "positions": {
                "turkey": {"name": "Turkey", "quantity": 1, "cost_basis_usd": "31.00"},
                "unlisted": {"name": "Unlisted", "quantity": 1, "cost_basis_usd": "2.00"},
            },
        }
        result = value_portfolio(portfolio, snapshot(), now=NOW)
        self.assertEqual(result["status"], "incomplete")
        self.assertIsNone(result["market_value_net_7d_usd"])
        self.assertIsNone(result["unrealized_profit_usd"])
        self.assertEqual(result["missing_or_ineligible_items"], ["Unlisted"])

    def test_empty_portfolio_has_zero_value(self):
        result = value_portfolio({"schema_version": 1, "positions": {}},
                                 snapshot(), now=NOW)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["market_value_net_7d_usd"], "0.00")


if __name__ == "__main__":
    unittest.main()
