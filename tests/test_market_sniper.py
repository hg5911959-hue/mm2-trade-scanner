import unittest
from datetime import UTC, datetime, timedelta
from tools.market_sniper import scan_market
NOW = datetime(2026, 12, 20, 22, 40, tzinfo=UTC)
def snapshot(*, price=5.0, sales=5, item_age_minutes=5):
    checked = NOW - timedelta(minutes=item_age_minutes)
    return {"schema_version": 6, "catalog_complete": True, "catalog_expected_count": 222,
        "price_basis": "chromas_gg_7d_price", "fetched_at_utc": (NOW - timedelta(minutes=5)).isoformat(),
        "items": [{"name": "Example", "robase_category": "Godly", "og_image_slug": "example-knife",
            "status": "verified", "selected_marketplace": "chromas.gg", "price_window_days": 7,
            "selected_marketplace_sold_7d": sales, "cash_price_usd": price,
            "price_basis": "chromas_gg_7d_price", "last_checked_at_utc": checked.isoformat()}]
            + [{"name": f"unused-{i}", "status": "unverified"} for i in range(221)]}
def market(*, price=2.0, kind="knife", chroma=False, updated=None, duplicate=False):
    item = {"name": "Example", "kind": kind, "chroma": chroma,
        "lowest": {"usd": {"price": price, "site": "starpets"}},
        "sites": {"starpets": {"url": "https://starpets.gg/item/example"}},
        "url": "https://bloxview.net/item/example"}
    return {"game": "mm2", "license": "https://bloxview.net/api-terms",
        "updatedAt": (updated or NOW - timedelta(minutes=2)).isoformat(),
        "items": [item, dict(item)] if duplicate else [item]}
class MarketSniperTests(unittest.TestCase):
    def test_verified_cross_market_spread_is_review_not_guaranteed_profit(self):
        report = scan_market(snapshot(), market(), now=NOW)
        self.assertEqual(report["diagnostics"]["qualified_spreads"], 1)
        candidate = report["candidates"][0]
        self.assertEqual(candidate["signal"], "REVIEW")
        self.assertEqual(candidate["gross_spread_before_external_costs_usd"], 3.0)
        self.assertEqual(candidate["buy_site"], "starpets")
        self.assertFalse(report["rules"]["guaranteed_or_executable_profit"])
    def test_less_than_three_sales_fails_closed(self):
        report = scan_market(snapshot(sales=2), market(), now=NOW)
        self.assertEqual(report["candidates"], [])
        self.assertEqual(report["diagnostics"]["low_sample_or_missing_price"], 1)
    def test_ambiguous_identity_fails_closed(self):
        report = scan_market(snapshot(), market(duplicate=True), now=NOW)
        self.assertEqual(report["candidates"], [])
        self.assertEqual(report["diagnostics"]["identity_unmatched_or_ambiguous"], 1)
    def test_stale_item_price_fails_closed(self):
        report = scan_market(snapshot(item_age_minutes=45), market(), now=NOW)
        self.assertEqual(report["candidates"], [])
        self.assertEqual(report["diagnostics"]["stale_item_rows"], 1)
    def test_wrong_kind_fails_closed(self):
        report = scan_market(snapshot(), market(kind="gun"), now=NOW)
        self.assertEqual(report["candidates"], [])
        self.assertEqual(report["diagnostics"]["identity_unmatched_or_ambiguous"], 1)
    def test_spread_below_two_dollars_is_watch_only(self):
        report = scan_market(snapshot(price=3.0), market(price=2.0), now=NOW)
        self.assertEqual(report["candidates"][0]["signal"], "WATCH")
        self.assertEqual(report["diagnostics"]["qualified_spreads"], 0)
    def test_wrong_price_basis_rejected(self):
        data = snapshot()
        data["price_basis"] = "all_marketplaces"
        with self.assertRaises(ValueError):
            scan_market(data, market(), now=NOW)
    def test_future_dated_bloxview_data_rejected(self):
        with self.assertRaises(ValueError):
            scan_market(snapshot(), market(updated=NOW + timedelta(minutes=6)), now=NOW)
if __name__ == "__main__":
    unittest.main()
