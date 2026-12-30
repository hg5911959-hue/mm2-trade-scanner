import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from test_support import IsolatedDataTestCase
from tools.robase_prices import (
    _TableParser, _parse_item_detail, _parse_jina_item_detail,
    fetch_snapshot, parse_robase_html,
)


class RobasePriceParserTests(IsolatedDataTestCase):
    def test_parses_public_table_and_marks_low_sample_unverified(self):
        html = """
        <table><tr><th>#</th><th>Item</th><th>Price</th><th>7d</th><th>30d</th>
        <th>Value</th><th>Cap</th><th>Volume</th><th>Supply</th></tr>
        <tr><td>1</td><td><a>Harvester Ancient</a></td><td>$5.01</td><td>4%</td>
        <td>16%</td><td>$20</td><td>$500k</td><td>$10k 1,510 sold</td><td>99k</td></tr>
        <tr><td>2</td><td>Chroma Bauble Chroma</td><td>$451.25</td><td>—</td>
        <td>—</td><td>$15</td><td>$87k</td><td>$475 1 sold</td><td>193</td></tr>
        </table>
        """
        snapshot = parse_robase_html(html, "2026-11-21T12:00:00Z")
        self.assertEqual(len(snapshot["items"]), 2)
        by_name = {item["name"]: item for item in snapshot["items"]}
        self.assertEqual(by_name["Harvester"]["cash_price_usd"], 5.01)
        self.assertEqual(by_name["Harvester"]["price_display"], "$5.01")
        self.assertEqual(by_name["Harvester"]["sold_7d"], 1510)
        self.assertEqual(by_name["Harvester"]["status"], "verified")
        self.assertEqual(by_name["Chroma Bauble"]["status"], "unverified")
        self.assertEqual(snapshot["price_basis"], "seller_proceeds_after_marketplace_fees")

    def test_parses_robase_rendered_rows_with_empty_edge_cells_and_joined_tier(self):
        html = """
        <table><tbody id="rb-rows">
        <tr><td></td><td>1</td><td>HarvesterAncient</td><td>$5.02</td>
        <td>4%</td><td>16%</td><td>$20 value 250</td><td>$499k</td>
        <td>$10k 1,510 sold</td><td>99k</td><td></td></tr>
        </tbody></table>
        """
        snapshot = parse_robase_html(html, "2026-11-21T12:00:00Z")
        self.assertEqual(len(snapshot["items"]), 1)
        item = snapshot["items"][0]
        self.assertEqual(item["name"], "Harvester")
        self.assertEqual(item["cash_price_usd"], 5.02)
        self.assertEqual(item["sold_7d"], 1510)
        self.assertEqual(item["status"], "verified")

    def test_ignores_non_data_rows_and_rejects_duplicate_names(self):
        partial = parse_robase_html("<table><tr><td>1</td><td>Harvester</td><td>$5</td></tr></table>")
        self.assertEqual(partial["items"], [])
        duplicate = """
        <table>
        <tr><td>1</td><td>Harvester Ancient</td><td>$5</td><td>4</td><td>4</td><td>1</td><td>1</td><td>10 sold</td><td>1</td></tr>
        <tr><td>2</td><td>Harvester Ancient</td><td>$5</td><td>4</td><td>4</td><td>1</td><td>1</td><td>10 sold</td><td>1</td></tr>
        </table>
        """
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_robase_html(duplicate)




    def test_extracts_all_public_item_links_from_homepage(self):
        parser = _TableParser()
        parser.feed(
            '<a href="/item/harvester">Harvester</a>'
            '<a href="https://robase.gg/item/chroma-emberscythe">Chroma Emberscythe</a>'
            '<a href="https://example.com/item/fake">ignore</a>'
        )
        self.assertEqual(
            parser.item_links,
            {"https://robase.gg/item/harvester", "https://robase.gg/item/chroma-emberscythe"},
        )

    def test_canonical_chroma_7d_detail_fixture_preserves_required_schema(self):
        fixture = Path(__file__).parent / "fixtures" / "chroma_7d_item_detail.html"
        html = fixture.read_text(encoding="utf-8")
        item = _parse_item_detail(
            "https://robase.gg/item/sweet", html, "2026-11-26T12:00:00Z"
        )
        self.assertEqual(item["price_basis"], "chromas_gg_7d_price")
        self.assertEqual(item["selected_marketplace"], "chromas.gg")
        self.assertEqual(item["cash_price_usd"], 2.80)
        self.assertEqual(item["selected_marketplace_sold_7d"], 86)
        self.assertEqual(set(item["marketplace_prices"]), {"chromas.gg"})

    def test_item_detail_uses_chromas_gg_price_7d_only_even_when_starpets_is_cheaper(self):
        html = """
        <main>
          <table>
            <thead><tr><th>#</th><th>Marketplace</th><th>Price (7d)</th><th>Sold (7d)</th>
            <th>Volume (7d)</th><th>Volume (30d)</th><th>Share</th><th>Fee</th><th>Earned (30d)</th><th>Last sale</th></tr></thead>
            <tbody>
              <tr><td>1</td><td><i></i>StarPets</td><td>$1.90</td><td>761</td><td>$4,053.65</td><td>$18,404.80</td><td>91.0%</td><td>32%</td><td>$5,889.54</td><td>yesterday</td></tr>
              <tr><td>2</td><td><i></i>chromas.gg</td><td>$2.80</td><td>86</td><td>$253.42</td><td>$1,449.32</td><td>7.2%</td><td>5%</td><td>$72.47</td><td>yesterday</td></tr>
            </tbody>
          </table>
          <h2>About Sweet</h2>
          <p>Sweet is a Godly item in Roblox Murder Mystery 2 (MM2).</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/sweet", html, "2026-11-26T12:00:00Z"
        )
        self.assertEqual(item["cash_price_usd"], 2.80)
        self.assertEqual(item["price_display"], "$2.80")
        self.assertEqual(item["selected_marketplace"], "chromas.gg")
        self.assertEqual(item["selected_marketplace_sold_7d"], 86)
        self.assertEqual(set(item["marketplace_prices"]), {"chromas.gg"})
        self.assertEqual(item["price_basis"], "chromas_gg_7d_price")

    def test_item_detail_does_not_fall_back_to_starpets_when_chromas_has_no_7d_sales(self):
        html = """
        <main>
          <table>
            <tr><td>1</td><td>StarPets</td><td>$1.90</td><td>761</td><td>$4,053.65</td><td>$18,404.80</td><td>91.0%</td><td>32%</td><td>$5,889.54</td><td>yesterday</td></tr>
            <tr><td>2</td><td>chromas.gg</td><td>$2.80</td><td>0</td><td>$0</td><td>$0</td><td>0%</td><td>5%</td><td>$0</td><td>—</td></tr>
          </table>
          <h2>About Sweet</h2>
          <p>Sweet is a Godly item in Roblox Murder Mystery 2 (MM2). It has not sold in the last 7 days; over the last 30 days it sold for $451.25 on average after the marketplace fee.</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/sweet", html, "2026-11-26T12:00:00Z"
        )
        self.assertIsNone(item["cash_price_usd"])
        self.assertEqual(item["all_marketplaces_price_usd"], 451.25)
        self.assertEqual(item["price_display"], "")
        self.assertIsNone(item["selected_marketplace"])
        self.assertEqual(item["marketplace_prices"]["chromas.gg"]["sold_7d"], 0)
        self.assertIsNone(item["marketplace_prices"]["chromas.gg"]["price_usd"])
        self.assertEqual(item["marketplace_prices"]["chromas.gg"]["price_display"], "")

    def test_item_detail_accepts_rendered_about_heading_and_description(self):
        html = """
        <main>
          <h2>About Harvester</h2>
          <p>Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $4.99 on average after the marketplace fee.</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/harvester", html, "2026-11-22T09:00:00Z"
        )
        self.assertEqual(item["name"], "Harvester")
        self.assertEqual(item["robase_category"], "Ancient")
        self.assertEqual(item["price_display"], "")
        self.assertEqual(item["all_marketplaces_price_display"], "$4.99")
        self.assertIsNone(item["cash_price_usd"])

    def test_item_detail_parses_multiword_chroma_heading_without_splitting_name(self):
        html = """
        <main>
          <h2>About Chroma Alienbeam</h2>
          <p>Chroma Alienbeam is a Chroma item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $332.50 on average after the marketplace fee.</p>
          <p>1 copy changed hands in the last 7 days for $350 (5 in 30 days).</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/chroma-alienbeam", html, "2026-11-22T10:00:00Z"
        )
        self.assertEqual(item["name"], "Chroma Alienbeam")
        self.assertEqual(item["robase_category"], "Chroma")
        self.assertEqual(item["price_display"], "")
        self.assertEqual(item["all_marketplaces_price_display"], "$332.50")
        self.assertEqual(item["sold_7d"], 1)
        self.assertEqual(item["sold_30d"], 5)

    def test_item_detail_prefers_explicit_sold_period_stats_over_about_copy(self):
        html = """
        <main>
          <h2>About Chroma Constellation</h2>
          <div>Sold (7d) 1</div>
          <div>Sold (30d) 4</div>
          <p>Chroma Constellation is a Chroma item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $446.50 on average after the marketplace fee.</p>
          <p>1 copy changed hands in the last 7 days for $470.00.</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/chroma-constellation", html, "2026-11-23T22:00:00Z"
        )
        self.assertIsNone(item["price_window_days"])
        self.assertEqual(item["all_marketplaces_price_window_days"], 7)
        self.assertEqual(item["sold_7d"], 1)
        self.assertEqual(item["sold_30d"], 4)

    def test_item_detail_uses_30_day_window_when_7_day_stats_show_no_sales(self):
        html = """
        <main>
          <h2>About Chroma Vampire's Gun</h2>
          <div>Sold (7d) 0</div>
          <div>Sold (30d) 1</div>
          <p>Chroma Vampire's Gun is a Chroma item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $392.99 on average after the marketplace fee.</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/chroma-vampires-gun", html, "2026-11-23T22:00:00Z"
        )
        self.assertEqual(item["sold_7d"], 0)
        self.assertEqual(item["sold_30d"], 1)
        self.assertIsNone(item["price_window_days"])
        self.assertEqual(item["all_marketplaces_price_window_days"], 30)

    def test_item_detail_falls_back_to_about_sales_counts_when_stats_are_absent(self):
        html = """
        <main>
          <h2>About Harvester</h2>
          <p>Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $4.99 on average after the marketplace fee.</p>
          <p>1,403 copies changed hands in the last 7 days for $9,611 (7,722 in 30 days).</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/harvester", html, "2026-11-23T22:00:00Z"
        )
        self.assertEqual(item["sold_7d"], 1403)
        self.assertEqual(item["sold_30d"], 7722)

    def test_item_detail_anchors_name_and_extracts_exact_bloxswaps_image_slug(self):
        html = """
        <html><head>
          <title>Cane price | ROBASE Items and Markets</title>
          <meta property="og:image" content="https://cdn.bloxluck.com/item-images/cane-k-2018.png">
        </head><body>
          <nav>Prices after fees Buyer price Cane #217 Rare $9.29</nav>
          <h2>About Cane</h2>
          <p>Cane is a Rare item in Roblox Murder Mystery 2 (MM2).
          It has not sold in the last 7 days; over the last 30 days it sold for
          $9.29 on average after the marketplace fee, and buyers paid $13.66.</p>
          <p>15 copies sold in the last 30 days, none in the last 7.</p>
          <p>Its value is 150. BloxSwaps counts 977 copies in the game,
          held by 535 players.</p>
        </body></html>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/cane-562", html, "2026-11-22T09:00:00Z"
        )
        self.assertEqual(item["name"], "Cane")
        self.assertEqual(item["robase_category"], "Rare")
        self.assertEqual(item["og_image_slug"], "cane-k-2018")
        self.assertEqual(item["bloxswaps_slug"], "cane-k-2018")
        self.assertIsNone(item["price_window_days"])
        self.assertEqual(item["all_marketplaces_price_window_days"], 30)
        self.assertEqual(item["sold_7d"], 0)
        self.assertEqual(item["sold_30d"], 15)


    def test_2026_variants_without_og_images_use_exact_page_slug_identities(self):
        expected = {
            "cowboy-1150": ("Cowboy", "Rare", "cowboy-k-2026"),
            "ghost-1149": ("Ghost", "Uncommon", "ghost-g-2026"),
            "golden-1146": ("Golden", "Legendary", "golden-k-2026"),
            "laser-1148": ("Laser", "Rare", "laser-k-2026"),
            "phaser-1151": ("Phaser", "Rare", "phaser-k-2026"),
            "prince-1152": ("Prince", "Rare", "prince-g-2026"),
            "shadow-1147": ("Shadow", "Legendary", "shadow-g-2026"),
        }
        for page_slug, (name, category, bloxswaps_slug) in expected.items():
            with self.subTest(page_slug=page_slug):
                html = f"""
                <main>
                  <h2>About {name}</h2>
                  <p>{name} is a {category} item in Roblox Murder Mystery 2 (MM2).
                  Over the last 7 days it sold for $0.34 on average after the marketplace fee.</p>
                </main>
                """
                item = _parse_item_detail(
                    f"https://robase.gg/item/{page_slug}",
                    html,
                    "2026-11-22T12:00:00Z",
                )
                self.assertEqual(item["og_image_slug"], "")
                self.assertEqual(item["bloxswaps_slug"], bloxswaps_slug)


    def test_item_detail_preserves_displayed_price_and_bloxswaps_metadata(self):
        html = """
        <main>
          <p>Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
          Over the last 7 days it sold for $4.99 on average after the marketplace fee,
          and buyers paid $6.78.</p>
          <p>1,403 copies changed hands in the last 7 days for $9,611 (7,722 in 30 days).</p>
          <p>Its value is 250, so 1,000 value in Harvester costs $19.96.
          BloxSwaps counts 99,868 copies in the game, held by 70,527 players, a market cap of $498.2k.</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/harvester", html, "2026-11-22T09:00:00Z",
            '"etag-1"', "Sat, 22 Nov 2026 09:00:00 GMT",
        )
        self.assertEqual(item["name"], "Harvester")
        self.assertEqual(item["robase_category"], "Ancient")
        self.assertEqual(item["price_display"], "")
        self.assertIsNone(item["cash_price_usd"])
        self.assertEqual(item["all_marketplaces_price_usd"], 4.99)
        self.assertEqual(item["sold_7d"], 1403)
        self.assertEqual(item["sold_30d"], 7722)
        self.assertEqual(item["bloxswaps_value"], 250)
        self.assertEqual(item["bloxswaps_copies"], 99868)
        self.assertEqual(item["bloxswaps_holders"], 70527)
        self.assertEqual(item["status"], "verified")

    def test_failed_refresh_retains_last_complete_snapshot_and_marks_it_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robase_prices.json"
            old_checked = (
                datetime.now(timezone.utc) - timedelta(minutes=5)
            ).isoformat().replace("+00:00", "Z")
            previous = {
                "schema_version": 6,
                "price_basis": "chromas_gg_7d_price",
                "catalog_expected_count": 200,
                "catalog_complete": True,
                "fetched_at_utc": old_checked,
                "items": [
                    {
                        "name": f"Item {index}",
                        "robase_slug": f"item-{index}",
                        "cash_price_usd": 3.25,
                        "price_display": "$3.25",
                        "status": "verified",
                        "last_checked_at_utc": old_checked,
                    }
                    for index in range(200)
                ],
            }
            output.write_text(json.dumps(previous), encoding="utf-8")
            homepage = (
                "<p>All MM2 items 200</p>"
                + "".join(
                    f'<a href="/item/item-{index}">Item {index}</a>'
                    for index in range(200)
                )
            )

            class FakeResponse:
                status = 200
                headers = {}

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, traceback):
                    return False

                def read(self, limit):
                    return homepage.encode("utf-8")

            with (
                patch("tools.robase_prices.urlopen", return_value=FakeResponse()) as homepage_request,
                patch(
                    "tools.robase_prices._fetch_item_detail",
                    side_effect=RuntimeError("simulated item-page outage"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "last valid snapshot was retained"):
                    fetch_snapshot(output)

            sent_request = homepage_request.call_args.args[0]
            self.assertIn("Mozilla/5.0", sent_request.get_header("User-agent"))
            self.assertIn("text/html", sent_request.get_header("Accept"))
            self.assertEqual(sent_request.get_header("Accept-language"), "en-US,en;q=0.9")

            retained = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(retained["catalog_complete"])
            self.assertEqual(retained["last_refresh_status"], "failed")
            self.assertEqual(retained["items"][0]["cash_price_usd"], 3.25)
            self.assertEqual(retained["items"][0]["last_checked_at_utc"], old_checked)
            report = json.loads(
                output.with_name(output.name + ".refresh-failed.json").read_text(encoding="utf-8")
            )
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["failure_count"], 200)


    def test_blocked_homepage_refreshes_every_item_from_complete_cached_slug_index(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robase_prices.json"
            previous_checked = (
                datetime.now(timezone.utc) - timedelta(hours=2)
            ).isoformat().replace("+00:00", "Z")
            refreshed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            previous = {
                "schema_version": 6,
                "price_basis": "chromas_gg_7d_price",
                "catalog_expected_count": 200,
                "catalog_complete": True,
                "fetched_at_utc": previous_checked,
                "items": [
                    {
                        "name": f"Item {index}",
                        "robase_slug": f"item-{index}",
                        "source": f"https://robase.gg/item/item-{index}",
                        "cash_price_usd": 3.25,
                        "price_display": "$3.25",
                        "status": "verified",
                        "last_checked_at_utc": previous_checked,
                        "marketplace_prices": {"chromas.gg": {
                            "marketplace": "chromas.gg",
                            "price_usd": 3.25,
                            "price_display": "$3.25",
                            "sold_7d": 5,
                        }},
                    }
                    for index in range(200)
                ],
            }
            output.write_text(json.dumps(previous), encoding="utf-8")

            def refresh_item(url, cached):
                slug = url.rsplit("/", 1)[-1]
                self.assertIsNotNone(cached)
                self.assertEqual(cached["robase_slug"], slug)
                refreshed = dict(cached)
                refreshed["last_checked_at_utc"] = refreshed_at
                refreshed["price_updated_at_utc"] = refreshed_at
                return refreshed, "not_modified"

            with (
                patch(
                    "tools.robase_prices.urlopen",
                    side_effect=RuntimeError("HTTP Error 403: Forbidden"),
                ) as homepage_request,
                patch(
                    "tools.robase_prices._fetch_item_detail",
                    side_effect=refresh_item,
                ) as detail_request,
            ):
                snapshot = fetch_snapshot(output)

            homepage_request.assert_called_once()
            self.assertEqual(detail_request.call_count, 200)
            self.assertTrue(snapshot["catalog_complete"])
            self.assertEqual(snapshot["last_refresh_status"], "success")
            self.assertEqual(snapshot["catalog_expected_count"], 200)
            self.assertEqual(snapshot["item_pages_unchanged"], 200)
            self.assertEqual(snapshot["item_page_failures"], [])
            self.assertTrue(all(
                row["last_checked_at_utc"] == refreshed_at
                for row in snapshot["items"]
            ))

    def test_blocked_homepage_does_not_promote_cached_prices_when_item_refresh_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robase_prices.json"
            old_checked = (
                datetime.now(timezone.utc) - timedelta(hours=2)
            ).isoformat().replace("+00:00", "Z")
            previous = {
                "schema_version": 6,
                "price_basis": "chromas_gg_7d_price",
                "catalog_expected_count": 200,
                "catalog_complete": True,
                "items": [
                    {
                        "name": f"Item {index}",
                        "robase_slug": f"item-{index}",
                        "source": f"https://robase.gg/item/item-{index}",
                        "cash_price_usd": 3.25,
                        "price_display": "$3.25",
                        "status": "verified",
                        "last_checked_at_utc": old_checked,
                    }
                    for index in range(200)
                ],
            }
            output.write_text(json.dumps(previous), encoding="utf-8")

            with (
                patch(
                    "tools.robase_prices.urlopen",
                    side_effect=RuntimeError("HTTP Error 403: Forbidden"),
                ),
                patch(
                    "tools.robase_prices._fetch_item_detail",
                    side_effect=RuntimeError("item pages also unavailable"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "last valid snapshot was retained"):
                    fetch_snapshot(output)

            retained = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(retained["last_refresh_status"], "failed")
            self.assertEqual(retained["items"][0]["last_checked_at_utc"], old_checked)
            self.assertEqual(retained["items"][0]["cash_price_usd"], 3.25)


    def test_jina_markdown_parser_uses_only_chromas_gg_seven_day_market_row(self):
        document = """
> Title: Harvester price
URL Source: https://robase.gg/item/harvester
Markdown Content:
## Markets
| # | Marketplace | Price (7d) | Sold (7d) | Volume (7d) | Volume (30d) | Share | Fee | Earned (30d) | Last sale |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | [StarPets](https://starpets.gg/) | $7.01 | 1,338 | $13,801.99 | $45,207.57 | 84.2% | 32% | $14,466.42 | yesterday |
| 2 | [chromas.gg](https://chromas.gg/) | $5.49 | 259 | $1,496.34 | $5,207.22 | 9.7% | 5% | $260.36 | yesterday |
| 3 | [bhopp.com](https://bhopp.com/) | $5.43 | 219 | $1,251.49 | $3,263.41 | 6.1% | 5% | $163.17 | yesterday |
## About Harvester
Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
1,816 copies changed hands in the last 7 days for $16.5k (7,089 in 30 days).
Its value is 250, so 1,000 value in Harvester costs $24.09.
BloxSwaps counts 99,868 copies in the game, held by 70,527 players.
"""
        cached = {
            "name": "Harvester",
            "robase_slug": "harvester",
            "source": "https://robase.gg/item/harvester",
            "status": "verified",
            "price_basis": "chromas_gg_7d_price",
            "selected_marketplace": "chromas.gg",
            "selected_marketplace_sold_7d": 250,
            "price_display": "$5.40",
            "price_updated_at_utc": "2026-11-30T00:00:00Z",
            "marketplace_prices": {"chromas.gg": {
                "marketplace": "chromas.gg",
                "price_usd": 5.40,
                "price_display": "$5.40",
                "sold_7d": 250,
            }},
            "bloxswaps_slug": "harvester",
            "og_image_url": "https://cdn.bloxluck.com/item-images/harvester.png",
        }
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/harvester",
            document,
            "2026-12-01T17:00:00Z",
            cached,
        )
        self.assertEqual(fresh["cash_price_usd"], 5.49)
        self.assertEqual(fresh["price_display"], "$5.49")
        self.assertEqual(fresh["selected_marketplace"], "chromas.gg")
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 259)
        self.assertEqual(fresh["sold_7d"], 1816)
        self.assertEqual(fresh["sold_30d"], 7089)
        self.assertEqual(fresh["bloxswaps_value"], 250)
        self.assertEqual(fresh["bloxswaps_copies"], 99868)
        self.assertEqual(fresh["bloxswaps_holders"], 70527)
        self.assertEqual(fresh["price_updated_at_utc"], "2026-12-01T17:00:00Z")
        self.assertEqual(fresh["price_basis"], "chromas_gg_7d_price")

    def test_jina_markdown_parser_never_falls_back_to_other_marketplaces(self):
        document = """
## Markets
| # | Marketplace | Price (7d) | Sold (7d) | Volume (7d) |
| --- | --- | --- | --- | --- |
| 1 | [StarPets](https://starpets.gg/) | $7.01 | 1,338 | $13,801.99 |
| 2 | [chromas.gg](https://chromas.gg/) | — | 0 | $0.00 |
| 3 | [bhopp.com](https://bhopp.com/) | $5.43 | 219 | $1,251.49 |
## About Harvester
Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
"""
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/harvester",
            document,
            "2026-12-01T17:00:00Z",
            {"name": "Harvester", "robase_slug": "harvester"},
        )
        self.assertIsNone(fresh["cash_price_usd"])
        self.assertIsNone(fresh["selected_marketplace"])
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 0)
        self.assertEqual(fresh["price_basis"], "chromas_gg_7d_price")

    def test_index_403_uses_jina_transport_only_when_explicitly_enabled(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robase_prices.json"
            previous_checked = (
                datetime.now(timezone.utc) - timedelta(hours=2)
            ).isoformat().replace("+00:00", "Z")
            refreshed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            previous = {
                "schema_version": 6,
                "price_basis": "chromas_gg_7d_price",
                "catalog_expected_count": 200,
                "catalog_complete": True,
                "items": [
                    {
                        "name": f"Item {index}",
                        "robase_slug": f"item-{index}",
                        "source": f"https://robase.gg/item/item-{index}",
                        "cash_price_usd": 3.25,
                        "price_display": "$3.25",
                        "status": "verified",
                        "last_checked_at_utc": previous_checked,
                        "price_basis": "chromas_gg_7d_price",
                    }
                    for index in range(200)
                ],
            }
            output.write_text(json.dumps(previous), encoding="utf-8")

            def refresh_item(url, cached):
                refreshed = dict(cached)
                refreshed["last_checked_at_utc"] = refreshed_at
                refreshed["status"] = "verified"
                return refreshed, "unchanged"

            with (
                patch.dict("os.environ", {"ROBASE_JINA_FALLBACK": "true"}),
                patch(
                    "tools.robase_prices.urlopen",
                    side_effect=RuntimeError("HTTP Error 403: Forbidden"),
                ) as homepage_request,
                patch(
                    "tools.robase_prices._fetch_item_detail_jina",
                    side_effect=refresh_item,
                ) as jina_request,
                patch(
                    "tools.robase_prices._fetch_item_detail",
                    side_effect=RuntimeError("ROBASE item page HTTP 403"),
                ) as direct_request,
            ):
                snapshot = fetch_snapshot(output)

            homepage_request.assert_called_once()
            self.assertEqual(direct_request.call_count, 200)
            self.assertEqual(jina_request.call_count, 200)
            self.assertTrue(snapshot["catalog_complete"])
            self.assertEqual(snapshot["last_refresh_status"], "success")
            self.assertEqual(snapshot["item_pages_unchanged"], 200)


    def test_index_403_keeps_direct_item_transport_as_first_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "robase_prices.json"
            checked = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            previous = {
                "schema_version": 6,
                "price_basis": "chromas_gg_7d_price",
                "catalog_expected_count": 200,
                "catalog_complete": True,
                "items": [
                    {
                        "name": f"Item {index}",
                        "robase_slug": f"item-{index}",
                        "source": f"https://robase.gg/item/item-{index}",
                        "cash_price_usd": 3.25,
                        "price_display": "$3.25",
                        "status": "verified",
                        "last_checked_at_utc": checked,
                        "price_basis": "chromas_gg_7d_price",
                    }
                    for index in range(200)
                ],
            }
            output.write_text(json.dumps(previous), encoding="utf-8")

            def refresh_item(url, cached):
                refreshed = dict(cached)
                refreshed["last_checked_at_utc"] = checked
                refreshed["status"] = "verified"
                return refreshed, "unchanged"

            with (
                patch.dict("os.environ", {"ROBASE_JINA_FALLBACK": "true"}),
                patch(
                    "tools.robase_prices.urlopen",
                    side_effect=RuntimeError("HTTP Error 403: Forbidden"),
                ) as homepage_request,
                patch(
                    "tools.robase_prices._fetch_item_detail",
                    side_effect=refresh_item,
                ) as direct_request,
                patch("tools.robase_prices._fetch_item_detail_jina") as jina_request,
            ):
                snapshot = fetch_snapshot(output)

            homepage_request.assert_called_once()
            self.assertEqual(direct_request.call_count, 200)
            jina_request.assert_not_called()
            self.assertTrue(snapshot["catalog_complete"])
            self.assertEqual(snapshot["item_pages_unchanged"], 200)


    def test_jina_markdown_parser_marks_missing_chromas_market_as_no_sample(self):
        document = """
## Markets
| # | Marketplace | Price (7d) | Sold (7d) | Volume (7d) |
| --- | --- | --- | --- | --- |
| 1 | [StarPets](https://starpets.gg/) | $7.01 | 1,338 | $13,801.99 |
| 2 | [bhopp.com](https://bhopp.com/) | $5.43 | 219 | $1,251.49 |
## About Harvester
Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
"""
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/harvester",
            document,
            "2026-12-01T17:00:00Z",
            {"name": "Harvester", "robase_slug": "harvester"},
        )
        self.assertIsNone(fresh["cash_price_usd"])
        self.assertIsNone(fresh["selected_marketplace"])
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 0)
        self.assertEqual(
            fresh["marketplace_prices"]["chromas.gg"]["sold_7d"], 0
        )


    def test_jina_parser_decodes_html_entities_for_cached_special_character_names(self):
        document = """
## Markets
| # | Marketplace | Price (7d) | Sold (7d) |
| --- | --- | --- | --- |
| 1 | [chromas.gg](https://chromas.gg/) | $0.475 | 2 |
## About &lt;3
&lt;3 is a Common item in Roblox Murder Mystery 2 (MM2).
"""
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/3",
            document,
            "2026-12-30T00:00:00Z",
            {"name": "<3", "robase_slug": "3"},
        )
        self.assertEqual(fresh["name"], "<3")
        self.assertEqual(fresh["robase_slug"], "3")
        self.assertEqual(fresh["robase_category"], "Common")
        self.assertEqual(fresh["cash_price_usd"], 0.475)
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 2)


    def test_jina_markdown_parser_accepts_empty_markets_section_without_price(self):
        document = """
## Markets
No marketplace sales were recorded for this item.
## About Harvester
Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
"""
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/harvester",
            document,
            "2026-12-01T17:00:00Z",
            {"name": "Harvester", "robase_slug": "harvester"},
        )
        self.assertIsNone(fresh["cash_price_usd"])
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 0)


    def test_item_detail_marks_missing_chromas_market_as_zero_sample(self):
        html = """
        <main>
          <h2>Markets</h2>
          <table>
            <tr><td>1</td><td>StarPets</td><td>$7.01</td><td>1,338</td><td>$13,801.99</td><td>$45,207.57</td><td>84.2%</td><td>32%</td><td>$14,466.42</td><td>yesterday</td></tr>
          </table>
          <h2>About Harvester</h2>
          <p>Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/harvester", html, "2026-12-01T17:20:00Z"
        )
        self.assertIsNone(item["cash_price_usd"])
        self.assertIsNone(item["selected_marketplace"])
        self.assertEqual(item["selected_marketplace_sold_7d"], 0)
        self.assertEqual(item["marketplace_prices"]["chromas.gg"]["sold_7d"], 0)

    def test_item_detail_accepts_empty_markets_heading_as_zero_chromas_sample(self):
        html = """
        <main>
          <h2>Markets</h2>
          <p>No completed marketplace sales are currently listed.</p>
          <h2>About Harvester</h2>
          <p>Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).</p>
        </main>
        """
        item = _parse_item_detail(
            "https://robase.gg/item/harvester", html, "2026-12-01T17:20:00Z"
        )
        self.assertIsNone(item["cash_price_usd"])
        self.assertEqual(item["marketplace_prices"]["chromas.gg"]["sold_7d"], 0)


    def test_jina_parser_handles_compact_single_line_latte_markdown(self):
        document = (
            "Title: Latte price URL Source: https://robase.gg/item/latte "
            "Markdown Content: All marketplaces price after fee Sold (bars) "
            "## Markets Where the item sells: the last 7 and 30 days "
            "| # | Marketplace | Price (7d) | Sold (7d) | Volume (7d) | "
            "| --- | --- | --- | --- | --- | "
            "| 1 | [StarPets](https://starpets.gg/) | $3.50 | 76 | $391.26 | "
            "| 2 | [chromas.gg](https://chromas.gg/) | $2.84 | 6 | $17.91 | "
            "| 3 | [bhopp.com](https://bhopp.com/) | $3.31 | 2 | $6.96 | "
            "## About Latte Latte is a Legendary item in Roblox Murder Mystery 2 (MM2). "
            "84 copies changed hands in the last 7 days for $416 (291 in 30 days). "
            "Its value is 140. BloxSwaps counts 5,651 copies in the game, held by 4,330 players."
        )
        fresh = _parse_jina_item_detail(
            "https://robase.gg/item/latte",
            document,
            "2026-12-01T17:30:00Z",
            {"name": "Latte", "robase_slug": "latte"},
        )
        self.assertEqual(fresh["name"], "Latte")
        self.assertEqual(fresh["robase_category"], "Legendary")
        self.assertEqual(fresh["cash_price_usd"], 2.84)
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 6)
        self.assertEqual(fresh["sold_7d"], 84)
        self.assertEqual(fresh["sold_30d"], 291)
        self.assertEqual(fresh["bloxswaps_value"], 140)
        self.assertEqual(fresh["bloxswaps_copies"], 5651)
        self.assertEqual(fresh["bloxswaps_holders"], 4330)

    def test_jina_401_and_403_direct_engine_fall_back_to_default_reader(self):
        document = """
        ## Markets
        | # | Marketplace | Price (7d) | Sold (7d) |
        | --- | --- | --- | --- |
        | 1 | [chromas.gg](https://chromas.gg/) | $5.49 | 259 |
        ## About Harvester
        Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
        """

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self, limit):
                return document.encode("utf-8")[:limit]

        from tools.robase_prices import _fetch_item_detail_jina

        for status_code in (401, 403):
            with self.subTest(status_code=status_code):
                with (
                    patch("tools.robase_prices._wait_for_jina_rate_slot"),
                    patch(
                        "tools.robase_prices.urlopen",
                        side_effect=[
                            HTTPError(
                                "https://r.jina.ai/...",
                                status_code,
                                "Direct engine rejected",
                                {},
                                None,
                            ),
                            FakeResponse(),
                        ],
                    ) as request,
                ):
                    fresh, status = _fetch_item_detail_jina(
                        "https://robase.gg/item/harvester",
                        {"name": "Harvester", "robase_slug": "harvester"},
                    )
                self.assertEqual(request.call_count, 2)
                self.assertEqual(request.call_args_list[0].args[0].headers.get("X-engine"), "direct")
                self.assertNotIn("X-engine", request.call_args_list[1].args[0].headers)
                self.assertEqual(fresh["cash_price_usd"], 5.49)
                self.assertEqual(status, "updated")

    def test_jina_direct_engine_5xx_falls_back_to_default_reader_renderer(self):
        document = """
        ## Markets
        | # | Marketplace | Price (7d) | Sold (7d) |
        | --- | --- | --- | --- |
        | 1 | [chromas.gg](https://chromas.gg/) | $5.49 | 259 |
        ## About Harvester
        Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
        """

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self, limit):
                return document.encode("utf-8")[:limit]

        errors = [
            HTTPError("https://r.jina.ai/...", 500, "Direct engine failed", {}, None)
            for _ in range(3)
        ]
        with (
            patch("tools.robase_prices._wait_for_jina_rate_slot"),
            patch("tools.robase_prices.time.sleep"),
            patch(
                "tools.robase_prices.urlopen",
                side_effect=[*errors, FakeResponse()],
            ) as request,
        ):
            from tools.robase_prices import _fetch_item_detail_jina
            fresh, status = _fetch_item_detail_jina(
                "https://robase.gg/item/harvester",
                {"name": "Harvester", "robase_slug": "harvester"},
            )

        self.assertEqual(request.call_count, 4)
        self.assertTrue(all(
            call.args[0].headers.get("X-engine") == "direct"
            for call in request.call_args_list[:3]
        ))
        self.assertNotIn("X-engine", request.call_args_list[3].args[0].headers)
        self.assertEqual(fresh["cash_price_usd"], 5.49)
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 259)
        self.assertEqual(status, "updated")


    def test_jina_422_direct_engine_falls_back_to_default_reader_renderer(self):
        document = """
        ## Markets
        | # | Marketplace | Price (7d) | Sold (7d) |
        | --- | --- | --- | --- |
        | 1 | [chromas.gg](https://chromas.gg/) | $5.49 | 259 |
        ## About Harvester
        Harvester is an Ancient item in Roblox Murder Mystery 2 (MM2).
        """
        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self, limit):
                return document.encode("utf-8")[:limit]

        with (
            patch("tools.robase_prices._wait_for_jina_rate_slot"),
            patch(
                "tools.robase_prices.urlopen",
                side_effect=[
                    HTTPError("https://r.jina.ai/...", 422, "Unprocessable Entity", {}, None),
                    FakeResponse(),
                ],
            ) as request,
        ):
            from tools.robase_prices import _fetch_item_detail_jina
            fresh, status = _fetch_item_detail_jina(
                "https://robase.gg/item/harvester",
                {"name": "Harvester", "robase_slug": "harvester"},
            )
        self.assertEqual(request.call_count, 2)
        self.assertEqual(fresh["cash_price_usd"], 5.49)
        self.assertEqual(fresh["selected_marketplace_sold_7d"], 259)
        self.assertEqual(status, "updated")
