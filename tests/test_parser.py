import unittest
from test_support import IsolatedDataTestCase
import csv
import scanner
import watchdog
import json
import re
import tempfile
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch

from scanner import parse_listings, parse_page, calculate_side, load_supreme_values

def with_rsc(html):
    """Attach explicit RSC item names to HTML fixtures so tests exercise identity matching."""
    listings, _ = parse_page(html)
    posts = []
    for listing in listings:
        rows = []
        for field, role in (("receive_items", "OFFERED"), ("give_items", "REQUESTED")):
            for item in listing.get(field, []):
                quantity = item.get("quantity")
                if quantity is None:
                    quantity = 1
                rows.append({
                    "displayName": item["name"],
                    "quantity": quantity,
                    "tradeRole": role,
                })
        posts.append({
            "id": listing["source_ad_id"],
            "tradePostItems": rows,
            "requestedWildcards": [],
            "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
            "user": {"robloxUserId": "123", "robloxUsername": "fixture", "robloxDisplayName": "Fixture"},
        })
    page = {"items": posts, "meta": {"cursor": None}}
    payload = json.dumps({"initialPage": page}, ensure_ascii=False, separators=(",", ":"))
    return '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>' + html


def normalize_fixture_id(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).casefold()).strip("-")


def cash_ready_values(values):
    ready = {}
    for key, record in values.items():
        copied = dict(record)
        if isinstance(copied.get("variants"), list):
            copied["variants"] = [
                {**variant, "stability": variant.get("stability", "Stable")}
                for variant in copied["variants"]
            ]
        else:
            copied.setdefault("stability", "Stable")
        ready[key] = copied
    return ready


class ParserTests(IsolatedDataTestCase):
    def test_extracts_both_trade_sides_and_links(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone"></div>
          <div>Recherche <img alt="Chroma Laser"></div>
          <a href="/fr/trade-mm2?ad=abc123">Discussion</a>
          <a href="/fr/users/12345?tab=trade-ads">Owner</a>
        </article>
        """
        listings = parse_listings(html)
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["receive_items"][0]["name"], "Chroma Gemstone")
        self.assertEqual(listings[0]["give_items"][0]["name"], "Chroma Laser")
        self.assertIn("ad=abc123", listings[0]["url"])
        self.assertIn("/users/12345", listings[0]["owner_url"])

    def test_owner_link_outside_nested_trade_side_panel_is_found(self):
        html = """
        <article>
          <div class="trade-items">
            <div>Propose <img alt="Chroma Gemstone"></div>
            <div>Recherche <img alt="Chroma Laser"></div>
          </div>
          <a href="/fr/users/98765?tab=trade-ads">Owner</a>
          <a href="/fr/trade-mm2?ad=nested-card">Discussion</a>
        </article>
        """
        listings, stats = parse_page(html)
        self.assertEqual(len(listings), 1)
        self.assertIn("/fr/users/98765", listings[0]["owner_url"])
        self.assertEqual(stats["owner_link_count"], 1)

    def test_excludes_addition_listings(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone"></div>
          <div>Recherche <img alt="Chroma Laser"></div>
          <span>Ajouts</span>
        </article>
        """
        self.assertEqual(parse_listings(html), [])

    def test_empty_or_unrecognized_html_returns_no_cards(self):
        self.assertEqual(parse_listings("<html><body>maintenance</body></html>"), [])

    def test_listing_id_ignores_relative_time_text(self):
        def make_html(age):
            return f"""
            <article>
              <div>Propose <img alt="Chroma Gemstone"></div>
              <div>Recherche <img alt="Chroma Laser"></div>
              <span>il y a {age} min</span>
              <a href="/fr/trade-mm2?ad=changing">Discussion</a>
              <a href="/fr/users/12345?tab=trade-ads">Owner</a>
            </article>
            """
        self.assertEqual(parse_listings(make_html(2))[0]["id"], parse_listings(make_html(3))[0]["id"])

    def test_listing_id_ignores_item_order(self):
        html_a = """
        <article><div>Propose <img alt="Chroma Gemstone"><img alt="Chroma Laser"></div>
        <div>Recherche <img alt="Chroma Fang"></div>
        <a href="/fr/users/12345">Owner</a></article>"""
        html_b = """
        <article><div>Propose <img alt="Chroma Laser"><img alt="Chroma Gemstone"></div>
        <div>Recherche <img alt="Chroma Fang"></div>
        <a href="/fr/users/12345">Owner</a></article>"""
        self.assertEqual(parse_listings(html_a)[0]["id"], parse_listings(html_b)[0]["id"])

    def test_repeated_identical_weapon_images_are_counted_individually(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone"><img alt="Chroma Gemstone"></div>
          <div>Recherche <img alt="Chroma Laser"></div>
          <a href="/fr/users/12345">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(len(listing["receive_items"]), 2)
        values = {
            "chroma gemstone": {"name": "Chroma Gemstone", "value": 10},
            "chroma laser": {"name": "Chroma Laser", "value": 5},
        }
        total, breakdown, missing = calculate_side(listing["receive_items"], values)
        self.assertEqual(total, 20)
        self.assertEqual(missing, [])
        self.assertIn("x2", breakdown[0])

    def test_quantity_in_image_alt_is_parsed(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone x2"></div>
          <div>Recherche <img alt="Chroma Laser"></div>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Chroma Gemstone", 2)],
        )

    def test_non_finite_or_non_positive_values_are_treated_as_unknown(self):
        items = [{"name": "Bad Value Knife", "quantity": 1}]
        for invalid in (float("nan"), float("inf"), 0, -5):
            total, breakdown, missing = calculate_side(
                items, {"bad value knife": {"name": "Bad Value Knife", "value": invalid}}
            )
            self.assertEqual(total, 0)
            self.assertEqual(breakdown, [])
            self.assertEqual(missing, ["Bad Value Knife"])

    def test_items_without_numeric_supreme_value_are_ignored(self):
        items = [
            {"name": "Brew", "quantity": 1},
            {"name": "Drool", "quantity": 1},
            {"name": "Snowstorm", "quantity": 1},
        ]
        values = {"snowstorm": {"name": "Snowstorm", "value": 250}}
        total, breakdown, missing = calculate_side(items, values)
        self.assertEqual(total, 250)
        self.assertEqual(missing, [])
        self.assertEqual(breakdown, ["• Snowstorm x1 — 250 each = 250 | Stability: N/A"])

    def test_calculate_side_multiplies_quantities_and_groups_duplicates(self):
        items = [
            {"name": "Chroma Gemstone", "quantity": 2},
            {"name": "Chroma Gemstone", "quantity": 1},
        ]
        values = {"chroma gemstone": {"name": "Chroma Gemstone", "value": 10}}
        total, breakdown, missing = calculate_side(items, values)
        self.assertEqual(total, 30)
        self.assertEqual(missing, [])
        self.assertIn("x3", breakdown[0])

    def test_all_ajouts_is_distinguished_from_parser_failure(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone"></div>
          <div>Recherche <img alt="Chroma Laser"></div>
          <span>Ajouts</span>
        </article>
        """
        listings, stats = parse_page(html)
        self.assertEqual(listings, [])
        self.assertEqual(stats["candidate_count"], 1)
        self.assertEqual(stats["addition_count"], 1)

    def test_parenthesized_structured_wildcard_labels_are_excluded(self):
        for label, expected in (
            ("Ajout(s)", "ajout"),
            ("Offre(s)", "offres"),
            ("Offer(s)", "offres"),
        ):
            with self.subTest(label=label):
                self.assertEqual(scanner.requested_wildcard_kind([label]), expected)
        self.assertEqual(
            scanner.requested_wildcard_kind([{"name": "Trade", "type": "Offres"}]),
            "offres",
        )

    def test_explicit_stack_quantity_is_parsed(self):
        html = """
        <article>
          <div>Propose <img alt="Chroma Gemstone"><span>x3</span></div>
          <div>Recherche <img alt="Chroma Laser"></div>
          <a href="/fr/users/12345">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(listing["receive_items"][0]["quantity"], 3)

    def test_stack_quantity_in_bloxswaps_badge_is_parsed(self):
        html = """
        <article>
          <div>Propose
            <div class="trade-item">
              <span class="item-quantity">2</span>
              <img alt="Harvester">
            </div>
            <div class="trade-item">
              <img alt="Spirit">
              <span class="quantity-badge">x3</span>
            </div>
          </div>
          <div>Recherche <img alt="Harvester"></div>
          <a href="/fr/users/12345">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Harvester", 2), ("Spirit", 3)],
        )

    def test_overlay_quantity_badge_before_nested_weapon_image_is_detected(self):
        html = """
        <article>
          <div>Propose
            <div class="offer-items">
              <div class="item-wrap">
                <span class="overlay">×2</span>
                <div class="weapon-image"><img alt="Snowcannon"></div>
              </div>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
          <span class="price">750.0</span>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Snowcannon", 2)],
        )

    def test_quantity_from_data_attribute_is_parsed(self):
        html = """
        <article>
          <div>Propose <img alt="Harvester" data-quantity="2"></div>
          <div>Recherche <img alt="Spirit"></div>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(listing["receive_items"][0]["quantity"], 2)

    def test_live_bloxswaps_layout_reads_x2_after_coin_icon_and_price(self):
        # Mirrors the live feed's visible order: weapon image, item name,
        # coin icon, numeric listing price, then the x2 stack badge.
        html = """
        <article>
          <div>Propose
            <a href="/item/snowcannon">
              <img alt="Image de Snowcannon dans Murder Mystery 2">
            </a>
            Snowcannon
            <img alt="coin">
            750.0
            <span>x2</span>
          </div>
          <div>Recherche
            <img alt="Image de Spirit dans Murder Mystery 2">
            Spirit
            <img alt="coin">
            540.0
          </div>
          <a href="/fr/users/12345">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Snowcannon", 2)],
        )
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["give_items"]],
            [("Spirit", 1)],
        )

    def test_quantity_badge_does_not_leak_from_next_item(self):
        html = """
        <article>
          <div>Propose
            <div class="item-wrap"><img alt="Knife A"></div>
            <div class="item-wrap"><img alt="Knife B"><span>x2</span></div>
          </div>
          <div>Recherche <img alt="Knife C"></div>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Knife A", 1), ("Knife B", 2)],
        )

    def test_displayed_price_is_never_used_as_stack_quantity(self):
        html = """
        <article>
          <div>Propose
            <img alt="Image de Snowcannon dans Murder Mystery 2">
            Snowcannon <img alt="coin"> 750.0
          </div>
          <div>Recherche <img alt="Image de Spirit dans Murder Mystery 2"> Spirit</div>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(listing["receive_items"][0]["quantity"], 1)

    def test_stale_supreme_cache_is_never_used_when_api_fails(self):
        values = {
            f"item {i}": {
                "name": f"Item {i}", "value": i + 1, "secondary_value": None,
                "variants": [{"name": f"Item {i}", "value": i + 1, "secondary_value": None}],
            }
            for i in range(100)
        }
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "supreme_values.json"
            cache_path.write_text(json.dumps({"schema_version": 2, "fetched_at": 1, "values": values}), encoding="utf-8")
            with patch("scanner.VALUES_FILE", cache_path), patch(
                "scanner.RBLXVALUE_API_KEY", "test-key"
            ), patch(
                "scanner.api_get_json_conditional", side_effect=RuntimeError("API unavailable")
            ):
                with self.assertRaisesRegex(RuntimeError, "refusing stale-cache calculations"):
                    load_supreme_values()



class ReliabilityTests(IsolatedDataTestCase):
    def setUp(self):
        self.cash_filter_patch = patch("scanner.CASH_FILTER", True)
        self.cash_filter_patch.start()
        self.addCleanup(self.cash_filter_patch.stop)
        self.cash_state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.cash_state_dir.cleanup)
        names = {
            "Knife A": 10, "Knife B": 20,
            "Harvester": 10, "Spirit": 20,
            "Heartblade": 10, "Xmas": 20,
        }
        items = {
            scanner.normalize_cash_name(name): {
                "name": name, "cash_price_usd": price, "status": "verified",
                "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            for name, price in names.items()
        }
        self.cash_catalog_patch = patch(
            "scanner.load_cash_price_catalog",
            return_value={"items": items, "sha256": "reliability-fixture", "row_count": len(items)},
        )
        self.cash_catalog_patch.start()
        self.addCleanup(self.cash_catalog_patch.stop)
        self.cash_snapshot_patch = patch(
            "scanner.CASH_PRICE_SNAPSHOT_FILE",
            Path(self.cash_state_dir.name) / "cash-price-snapshot.json",
        )
        self.cash_snapshot_patch.start()
        self.addCleanup(self.cash_snapshot_patch.stop)
    def test_same_name_items_keep_identity_and_never_become_a_fake_range(self):
        items = [
            {"id": 380, "slug": "rainbow-gun", "name": "Rainbow Gun",
             "category": "godly", "type": "gun", "value_source_b": 405, "value_source_a": 410},
            {"id": 470, "slug": "rainbow-gun-rare", "name": "Rainbow Gun",
             "category": "rare", "type": "gun", "value_source_b": 4, "value_source_a": 3},
        ] + [
            {"id": i + 1000, "slug": f"test-item-{i}", "name": f"Test Item {i}",
             "category": "godly", "type": "knife", "value_source_b": i + 20, "value_source_a": None}
            for i in range(99)
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "supreme_values.json"
            with (
                patch("scanner.VALUES_FILE", cache_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.api_get_json_conditional", side_effect=[
                    ({"items": items[:100], "total": len(items)}, None, False),
                    ({"items": items[100:], "total": len(items)}, None, False),
                ]),
                patch("scanner.time.sleep"),
            ):
                values = load_supreme_values()

        variants = values["rainbow gun"]["variants"]
        self.assertEqual(len(variants), 2)
        self.assertIsNone(values["rainbow gun"]["value"])
        self.assertEqual(
            {(row["slug"], row["category"], row["value"], row["value_status"]) for row in variants},
            {
                ("rainbow-gun", "godly", 405.0, "numeric"),
                ("rainbow-gun-rare", "rare", None, "tier_item_count"),
            },
        )

        godly_item = [{
            "name": "Rainbow Gun", "quantity": 1,
            "catalog_slug": "rainbow-gun", "catalog_rarity": "GODLY",
            "catalog_type": "Gun", "catalog_chroma": False,
        }]
        give_total, _, give_missing = scanner.calculate_side(godly_item, values, side="give")
        receive_total, _, receive_missing = scanner.calculate_side(godly_item, values, side="receive")
        self.assertEqual((give_total, receive_total), (405, 405))
        self.assertEqual(give_missing, [])
        self.assertEqual(receive_missing, [])
        self.assertEqual(scanner.calculate_side_bounds(godly_item, values)[0:2], (405, 405))

        rare_item = [{
            "name": "Rainbow Gun", "quantity": 1,
            "catalog_slug": "rainbow-gun-rare", "catalog_rarity": "RARE",
            "catalog_type": "Gun", "catalog_chroma": False,
        }]
        rare_total, _, rare_missing = scanner.calculate_side(rare_item, values, side="give")
        self.assertEqual(rare_total, 0)
        self.assertEqual(rare_missing, ["Rainbow Gun"])

        ambiguous_total, _, ambiguous_missing = scanner.calculate_side(
            [{"name": "Rainbow Gun", "quantity": 1}], values, side="give"
        )
        self.assertEqual(ambiguous_total, 0)
        self.assertTrue(ambiguous_missing)


    def test_supreme_ranges_are_item_level_not_duplicate_name_ranges(self):
        rows = [
            {"id": 385, "slug": "travelers-gun", "name": "Travelers Gun",
             "category": "godly", "type": "gun", "value_source_b": 4900,
             "value_source_a": 4950, "range": "4,800 - 4,900"},
        ] + [
            {"id": i + 2000, "slug": f"range-test-{i}", "name": f"Range Test {i}",
             "category": "godly", "type": "knife", "value_source_b": i + 20}
            for i in range(99)
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "supreme_values.json"
            with (
                patch("scanner.VALUES_FILE", cache_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.api_get_json_conditional", return_value=({"items": rows, "total": len(rows)}, None, False)),
                patch("scanner.time.sleep"),
            ):
                values = load_supreme_values()
        item = [{
            "name": "Traveler's Gun", "quantity": 1,
            "catalog_slug": "travelers-gun", "catalog_rarity": "GODLY",
            "catalog_type": "Gun", "catalog_chroma": False,
        }]
        self.assertEqual(scanner.calculate_side(item, values, side="give")[0], 4900)
        self.assertEqual(scanner.calculate_side(item, values, side="receive")[0], 4900)
        self.assertEqual(scanner.calculate_side_bounds(item, values)[0:2], (4900, 4900))


    def test_blox_catalogue_metadata_is_preserved_and_unknown_ids_are_not_name_guessed(self):
        post = {
            "id": "post-1",
            "user": {"robloxUserId": "123", "robloxUsername": "trader", "robloxDisplayName": "Trader"},
            "tradePostItems": [
                {"tradeRole": "OFFERED", "itemDetailsId": "known", "quantity": 1},
                {"tradeRole": "REQUESTED", "itemDetailsId": "missing", "displayName": "Harvester", "quantity": 1},
            ],
            "requestedWildcards": [],
        }
        item_map = {
            "known": {
                "displayName": "Rainbow Gun", "slug": "rainbow-gun",
                "rarity": "GODLY", "type": "Gun", "chroma": False,
            }
        }
        listing = scanner._api_trade_post_to_listing(post, item_map)
        self.assertEqual(listing["receive_items"][0]["catalog_slug"], "rainbow-gun")
        self.assertEqual(listing["receive_items"][0]["catalog_rarity"], "GODLY")
        self.assertEqual(listing["receive_items"][0]["catalog_type"], "Gun")
        self.assertEqual(listing["give_items"][0]["name"], "Harvester")
        self.assertEqual(listing["give_items"][0]["unmatched_item_id"], "missing")
        record, source, _ = scanner.resolve_value_record(
            "Harvester", {"harvester": {"name": "Harvester", "value": 265}},
            item=listing["give_items"][0],
        )
        self.assertIsNone(record)
        self.assertEqual(source, "unmatched")


    def test_common_uncommon_rare_x_tier_counts_are_not_scalar_values(self):
        self.assertEqual(scanner._supreme_numeric_value({"category": "rare", "value_source_b": 4}), (None, "tier_item_count"))
        self.assertEqual(scanner._supreme_numeric_value({"category": "uncommon", "value_source_b": 3}), (None, "tier_item_count"))
        self.assertEqual(scanner._supreme_numeric_value({"category": "common", "value_source_b": 65}), (65.0, "numeric"))
        self.assertEqual(scanner._supreme_numeric_value({"category": "godly", "value_source_b": 4}), (4.0, "numeric"))


    def test_travelers_gun_and_latte_resolve_by_slug_or_catalogue_type(self):
        values = {
            "travelers gun": {
                "name": "Travelers Gun", "variants": [{
                    "id": "385", "slug": "travelers-gun", "name": "Travelers Gun",
                    "category": "godly", "type": "gun", "value": 4900,
                    "value_min": 4900, "value_max": 4900,
                }],
            },
            "latte gun": {
                "name": "Latte gun", "variants": [{
                    "id": "456", "slug": "latte-gun", "name": "Latte gun",
                    "category": "legendary", "type": "gun", "value": 140,
                    "value_min": 140, "value_max": 140,
                }],
            },
            "latte knife": {
                "name": "Latte Knife", "variants": [{
                    "id": "457", "slug": "latte-knife", "name": "Latte Knife",
                    "category": "legendary", "type": "knife", "value": 140,
                    "value_min": 140, "value_max": 140,
                }],
            },
        }
        traveler = {
            "name": "Traveler's Gun", "catalog_slug": "travelers-gun",
            "catalog_rarity": "GODLY", "catalog_type": "Gun",
        }
        record, source, _ = scanner.resolve_value_record("Traveler's Gun", values, item=traveler)
        self.assertEqual(source, "slug")
        self.assertEqual(record["value"], 4900)

        latte_gun = {
            "name": "Latte", "catalog_slug": "latte",
            "catalog_rarity": "LEGENDARY", "catalog_type": "Gun",
        }
        record, source, _ = scanner.resolve_value_record("Latte", values, item=latte_gun)
        self.assertEqual(source, "metadata")
        self.assertEqual(record["value"], 140)

        latte_knife = {
            "name": "Latte", "catalog_slug": "latte-k-2023",
            "catalog_rarity": "LEGENDARY", "catalog_type": "Knife",
        }
        record, source, _ = scanner.resolve_value_record("Latte", values, item=latte_knife)
        self.assertEqual(source, "metadata")
        self.assertEqual(record["value"], 140)



    def test_metadata_resolves_bloxswaps_short_name_to_unique_rblx_suffix_variant(self):
        values = {
            "laser": {"name": "Laser", "variants": [{
                "id": "laser", "slug": "laser", "name": "Laser",
                "category": "godly", "type": "gun", "value": 22,
            }]},
            "vintage laser": {"name": "Vintage Laser", "variants": [{
                "id": "vintage-laser", "slug": "vintage-laser", "name": "Vintage Laser",
                "category": "vintage", "type": "gun", "value": 8,
            }]},
        }
        disint = {
            "name": "Laser", "catalog_slug": "disint",
            "catalog_rarity": "VINTAGE", "catalog_type": "Gun",
            "catalog_chroma": False,
        }
        record, source, candidates = scanner.resolve_value_record("Laser", values, item=disint)
        self.assertEqual(source, "metadata")
        self.assertEqual(candidates, [])
        self.assertEqual(record["variants"][0]["slug"], "vintage-laser")
        self.assertEqual(record["value"], 8)

        godly_laser = {
            "name": "Laser", "catalog_slug": "laser",
            "catalog_rarity": "GODLY", "catalog_type": "Gun",
            "catalog_chroma": False,
        }
        record, source, _ = scanner.resolve_value_record("Laser", values, item=godly_laser)
        self.assertEqual(source, "slug")
        self.assertEqual(record["variants"][0]["slug"], "laser")

    def test_chroma_catalogue_flag_selects_chroma_variant_without_corrupting_rarity(self):
        values = {
            "chroma fire bear": {"name": "Chroma Fire Bear", "variants": [{
                "id": "cfb", "slug": "chroma-fire-bear", "name": "Chroma Fire Bear",
                "category": "godly", "type": "knife", "value": 1200,
            }]},
        }
        item = {
            "name": "Fire Bear", "catalog_slug": "chroma-fire-bear",
            "catalog_rarity": "GODLY", "catalog_type": "Knife",
            "catalog_chroma": True,
        }
        record, source, _ = scanner.resolve_value_record("Fire Bear", values, item=item)
        self.assertEqual(source, "slug")
        self.assertEqual(record["value"], 1200)


    def test_conflicting_chroma_flag_keeps_variant_unresolved(self):
        values = {
            "chroma fire bear": {"name": "Chroma Fire Bear", "variants": [{
                "id": "cfb", "slug": "chroma-fire-bear", "name": "Chroma Fire Bear",
                "category": "godly", "type": "knife", "value": 1200,
            }]},
        }
        item = {
            "name": "Fire Bear", "catalog_slug": "chroma-fire-bear",
            "catalog_rarity": "GODLY", "catalog_type": "Knife",
            "catalog_chroma": False,
        }
        record, source, _ = scanner.resolve_value_record("Fire Bear", values, item=item)
        self.assertIsNone(record)
        self.assertEqual(source, "ambiguous")

    def test_chroma_flag_does_not_turn_rarity_into_a_fake_category(self):
        values = {
            "fire bear": {"name": "Fire Bear", "variants": [{
                "id": "fb", "slug": "fire-bear", "name": "Fire Bear",
                "category": "godly", "type": "knife", "value": 300,
            }]},
        }
        item = {
            "name": "Fire Bear", "catalog_slug": "fire-bear",
            "catalog_rarity": "GODLY", "catalog_type": "Knife",
            "catalog_chroma": False,
        }
        record, source, _ = scanner.resolve_value_record("Fire Bear", values, item=item)
        self.assertEqual(source, "slug")
        self.assertEqual(record["value"], 300)

    def test_catalog_year_disambiguates_only_an_exact_year_variant(self):
        values = {
            "candy corn 2020": {"name": "Candy Corn 2020", "variants": [{
                "id": "cc20", "slug": "candy-corn-2020", "name": "Candy Corn 2020",
                "category": "common", "type": "knife", "value": 2,
            }]},
            "candy corn 2025": {"name": "Candy Corn 2025", "variants": [{
                "id": "cc25", "slug": "candy-corn-2025", "name": "Candy Corn 2025",
                "category": "common", "type": "knife", "value": 8,
            }]},
        }
        item = {
            "name": "Candy Corn", "catalog_rarity": "COMMON",
            "catalog_type": "Knife", "catalog_year": 2025,
        }
        record, source, _ = scanner.resolve_value_record("Candy Corn", values, item=item)
        self.assertEqual(source, "metadata")
        self.assertEqual(record["value"], 8)

    def test_catalog_year_does_not_guess_when_no_exact_year_variant_exists(self):
        values = {
            "candy corn 2020": {"name": "Candy Corn 2020", "variants": [{
                "id": "cc20", "slug": "candy-corn-2020", "name": "Candy Corn 2020",
                "category": "common", "type": "knife", "value": 2,
            }]},
            "candy corn 2025": {"name": "Candy Corn 2025", "variants": [{
                "id": "cc25", "slug": "candy-corn-2025", "name": "Candy Corn 2025",
                "category": "common", "type": "knife", "value": 8,
            }]},
        }
        item = {
            "name": "Candy Corn", "catalog_rarity": "COMMON",
            "catalog_type": "Knife", "catalog_year": 2026,
        }
        record, source, candidates = scanner.resolve_value_record("Candy Corn", values, item=item)
        self.assertIsNone(record)
        self.assertEqual(source, "ambiguous")
        self.assertEqual(len(candidates), 2)

    def test_bloxswaps_api_item_preserves_catalogue_year(self):
        post = {
            "id": "year-post",
            "user": {"robloxUserId": "123", "robloxUsername": "trader"},
            "tradePostItems": [
                {"tradeRole": "OFFERED", "itemDetailsId": "item-2025", "quantity": 1},
                {"tradeRole": "REQUESTED", "itemDetailsId": "other", "quantity": 1},
            ],
        }
        item_map = {
            "item-2025": {
                "displayName": "Candy Corn", "slug": "candy-corn-2025",
                "rarity": "COMMON", "type": "Knife", "year": 2025,
            },
            "other": {
                "displayName": "Harvester", "slug": "harvester",
                "rarity": "GODLY", "type": "Knife", "year": 2018,
            },
        }
        listing = scanner._api_trade_post_to_listing(post, item_map)
        self.assertEqual(listing["receive_items"][0]["catalog_year"], 2025)

    def test_non_numeric_tier_notation_does_not_override_numeric_godly_value(self):
        items = [
            {"id": 470, "slug": "rainbow-gun-rare", "name": "Rainbow Gun",
             "category": "rare", "type": "gun", "value_source_b": "4T1"},
            {"id": 380, "slug": "rainbow-gun", "name": "Rainbow Gun",
             "category": "godly", "type": "gun", "value_source_b": 400},
        ] + [
            {"id": i + 3000, "slug": f"numeric-item-{i}", "name": f"Numeric Item {i}",
             "category": "godly", "type": "knife", "value_source_b": i + 20}
            for i in range(99)
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "supreme_values.json"
            with (
                patch("scanner.VALUES_FILE", cache_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.api_get_json_conditional", side_effect=[
                    ({"items": items[:100], "total": len(items)}, None, False),
                    ({"items": items[100:], "total": len(items)}, None, False),
                ]),
                patch("scanner.time.sleep"),
            ):
                values = load_supreme_values()
        item = [{
            "name": "Rainbow Gun", "quantity": 1,
            "catalog_slug": "rainbow-gun", "catalog_rarity": "GODLY",
            "catalog_type": "Gun",
        }]
        self.assertEqual(scanner.calculate_side(item, values, side="give")[0], 400)

    def test_stable_id_uses_ad_id_to_distinguish_identical_owner_offers(self):
        items = [{"name": "Chroma Gemstone", "quantity": 1}]
        first = scanner.stable_listing_id("https://bloxswaps.com/fr/users/1", items, items,
                                          "https://bloxswaps.com/fr/trade-mm2?ad=one")
        second = scanner.stable_listing_id("https://bloxswaps.com/fr/users/1", items, items,
                                           "https://bloxswaps.com/fr/trade-mm2?ad=two")
        self.assertNotEqual(first, second)

    def test_corrupt_alerted_state_fails_closed_instead_of_resending(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alerted.json"
            history = Path(directory) / "history.csv"
            path.write_text("{broken json", encoding="utf-8")
            with patch("scanner.ALERTED_FILE", path), patch("scanner.HISTORY_FILE", history):
                with self.assertRaisesRegex(RuntimeError, "refusing to send potentially duplicated alerts"):
                    scanner.load_alerted()

    def test_missing_first_run_state_files_are_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alerted.json"
            history = Path(directory) / "history.csv"
            with patch("scanner.ALERTED_FILE", path), patch("scanner.HISTORY_FILE", history):
                self.assertEqual(scanner.load_alerted(), [])

    def test_alerted_keeps_newest_ids_in_insertion_order(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alerted.json"
            history = Path(directory) / "history.csv"
            with patch("scanner.ALERTED_FILE", path), patch("scanner.HISTORY_FILE", history):
                total_ids = scanner.MAX_ALERTED + 5
                scanner.save_alerted([f"id-{i}" for i in range(total_ids)])
                saved = scanner.load_alerted()
        self.assertEqual(len(saved), scanner.MAX_ALERTED)
        self.assertEqual(saved[0], "id-5")
        self.assertEqual(saved[-1], f"id-{scanner.MAX_ALERTED + 4}")


    def test_state_writer_is_atomic_and_cleans_temp_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            scanner.atomic_write_text(path, '{"ok": true}')
            self.assertEqual(json.loads(path.read_text()), {"ok": True})
            self.assertFalse(path.with_name("state.json.tmp").exists())

    def test_realistic_harvester_two_for_spirit_uses_supreme_values(self):
        html = """
        <article>
          <div>Propose <img alt="Spirit"></div>
          <div>Recherche
            <div class="trade-item">
              <span class="item-quantity">2</span>
              <img alt="Harvester">
            </div>
          </div>
        </article>
        """
        listing = parse_listings(html)[0]
        supreme_values = {
            "harvester": {"name": "Harvester", "value": 265},
            "spirit": {"name": "Spirit", "value": 540, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, supreme_values)
        self.assertEqual(missing, [])
        self.assertEqual(listing["give_items"][0]["quantity"], 2)
        self.assertEqual(result["give_total"], 530)
        self.assertEqual(result["receive_total"], 540)
        self.assertEqual(result["difference"], 10)
        self.assertAlmostEqual(result["margin"], 10 / 530 * 100, places=2)

    def test_receive_side_decreasing_stability_is_excluded(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        values = {
            "knife a": {"name": "Knife A", "value": 10, "stability": "Stable"},
            "knife b": {"name": "Knife B", "value": 20, "stability": "Decreasing"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertIsNone(result)
        self.assertTrue(any("Knife B" in item and "Decreasing" in item for item in missing))

    def test_receive_side_unsafe_and_unverified_stability_are_excluded(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        for stability in ("Unsafe", None, "Unknown"):
            with self.subTest(stability=stability):
                values = {
                    "knife a": {"name": "Knife A", "value": 10, "stability": "Stable"},
                    "knife b": {"name": "Knife B", "value": 20, "stability": stability},
                }
                result, missing = scanner.evaluate_listing(listing, values)
                self.assertIsNone(result)
                self.assertTrue(any("Knife B" in item for item in missing))

    def test_valid_receive_stability_is_shown_in_trade_breakdown(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        values = {
            "knife a": {"name": "Knife A", "value": 10, "stability": "Stable"},
            "knife b": {"name": "Knife B", "value": 20, "stability": "Rising"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertTrue(any("Stability (RBLXValue): Rising" in line for line in result["receive_lines"]))
        self.assertTrue(any("Stability (RBLXValue): Stable" in line for line in result["give_lines"]))

    def test_untradeable_unstable_and_volatile_received_items_are_excluded(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        for stability in ("Untradeable", "Unstable", "Volatile"):
            with self.subTest(stability=stability):
                values = {
                    "knife a": {"name": "Knife A", "value": 10, "stability": "Stable"},
                    "knife b": {"name": "Knife B", "value": 20, "stability": stability},
                }
                result, missing = scanner.evaluate_listing(listing, values)
                self.assertIsNone(result)
                self.assertTrue(any(stability in item for item in missing))

    def test_decreasing_item_on_give_side_is_not_filtered_as_received_item(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        values = {
            "knife a": {"name": "Knife A", "value": 10, "stability": "Decreasing"},
            "knife b": {"name": "Knife B", "value": 20, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertIsNotNone(result)

    def test_evaluate_listing_accounts_for_quantities(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 2}],
            "receive_items": [{"name": "Knife B", "quantity": 3}],
        }
        values = {
            "knife a": {"name": "Knife A", "value": 10},
            "knife b": {"name": "Knife B", "value": 10, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertEqual(result["give_total"], 20)
        self.assertEqual(result["receive_total"], 30)
        self.assertEqual(result["difference"], 10)
        self.assertAlmostEqual(result["margin"], 50)

    def test_uncertain_give_quantity_uses_best_and_worst_case_and_requires_manual_review(self):
        listing = {
            "give_items": [{
                "name": "Harvester", "quantity": None,
                "quantity_source": "uncertain", "quantity_min": 1, "quantity_max": 3,
                "raw_excerpt": "Harvester x?",
            }],
            "receive_items": [{"name": "Spirit", "quantity": 1, "quantity_source": "structured"}],
        }
        values = {
            "harvester": {"name": "Harvester", "value": 265},
            "spirit": {"name": "Spirit", "value": 540, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertTrue(result["manual_review"])
        self.assertEqual(result["profit_best"], 275)
        self.assertEqual(result["profit_worst"], -255)
        self.assertFalse(scanner.qualifies(result, 0, 0))

    def test_uncertain_give_quantity_with_positive_worst_case_is_normal_alert(self):
        listing = {
            "give_items": [{
                "name": "Harvester", "quantity": None,
                "quantity_source": "uncertain", "quantity_min": 1, "quantity_max": 2,
            }],
            "receive_items": [{"name": "Spirit", "quantity": 1, "quantity_source": "structured"}],
        }
        values = {
            "harvester": {"name": "Harvester", "value": 265},
            "spirit": {"name": "Spirit", "value": 540, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertFalse(result["manual_review"])
        self.assertEqual(result["profit_worst"], 10)
        self.assertTrue(scanner.qualifies(result, 0, 0))

    def test_evaluate_listing_rejects_known_ignored_items_instead_of_assuming_zero(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}, {"name": "Brew", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }
        values = {
            "knife a": {"name": "Knife A", "value": 10},
            "knife b": {"name": "Knife B", "value": 20},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertIsNone(result)
        self.assertTrue(any("Brew" in item and "no numeric Supreme value" in item for item in missing))

    def test_trade_message_keeps_every_weapon_value_line(self):
        lines = [f"• Weapon {index} [Godly / Knife] x1 — {index} each = {index}" for index in range(1, 13)]
        message = scanner.format_trade_message(
            {"owner_url": "https://bloxswaps.com/fr/users/123", "url": ""},
            78, lines[:6], 78, lines[6:], 1,
        )
        for index in range(1, 13):
            self.assertIn(f"Weapon {index}", message)
        self.assertNotIn("and 4 more items", message)

    def test_evaluate_listing_rejects_unknown_values_and_unvalued_only_side(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Unknown Knife", "quantity": 1}],
        }
        values = {"knife a": {"name": "Knife A", "value": 10}}
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertIsNone(result)
        self.assertEqual(missing, ["Unknown Knife"])

        ignored_only = {
            "give_items": [{"name": "Brew", "quantity": 1}],
            "receive_items": [{"name": "Snowstorm", "quantity": 1}],
        }
        values["snowstorm"] = {"name": "Snowstorm", "value": 250}
        result, reason = scanner.evaluate_listing(ignored_only, values)
        self.assertIsNone(result)
        self.assertEqual(reason, ["Brew has no numeric Supreme value"])

    def test_watchdog_should_alert_windows(self):
        self.assertFalse(watchdog.should_alert(19))
        self.assertFalse(watchdog.should_alert(20))
        self.assertFalse(watchdog.should_alert(24))
        self.assertFalse(watchdog.should_alert(29))
        self.assertTrue(watchdog.should_alert(30))
        self.assertTrue(watchdog.should_alert(34))
        self.assertFalse(watchdog.should_alert(35))
        self.assertTrue(watchdog.should_alert(360))
        self.assertFalse(watchdog.should_alert(380))

    def test_qualifies_rejects_fair_trades_even_when_thresholds_are_zero(self):
        self.assertFalse(scanner.qualifies({"difference": 0, "margin": 0}, min_diff=0, min_percent=0))
        self.assertTrue(scanner.qualifies({"difference": 1, "margin": 1}, min_diff=0, min_percent=0))

    def test_qualifies_applies_both_absolute_and_percent_thresholds(self):
        result = {"difference": 10, "margin": 4.99}
        self.assertFalse(scanner.qualifies(result, min_diff=0, min_percent=5))
        result["margin"] = 5
        self.assertTrue(scanner.qualifies(result, min_diff=0, min_percent=5))
        self.assertFalse(scanner.qualifies(result, min_diff=11, min_percent=5))

    def test_ignored_item_names_returns_explicitly_ignored_names(self):
        listing = {"give_items": [{"name": "Brew", "quantity": 1}], "receive_items": []}
        self.assertEqual(scanner.ignored_item_names(listing), ["Brew"])

    def test_telegram_long_message_is_split_without_dropping_content(self):
        captured = []
        def fake_open(req, timeout):
            captured.append(json.loads(req.data.decode())["text"])
            from io import BytesIO
            return BytesIO(b'{"ok": true}')
        original = "weapon-value-line-" * 300
        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            scanner.send_telegram(original)
        self.assertGreater(len(captured), 1)
        self.assertTrue(all(len(part) <= scanner.TELEGRAM_MAX_CHARS for part in captured))
        self.assertTrue(all(part.endswith(scanner.RBLXVALUE_ATTRIBUTION) for part in captured))
        pieces = [
            part.split("\n", 1)[1].removesuffix("\n\n" + scanner.RBLXVALUE_ATTRIBUTION)
            for part in captured
        ]
        self.assertEqual("".join(pieces), original)

    def test_short_telegram_message_includes_exact_rblxvalue_credit(self):
        from io import BytesIO
        captured = []
        def fake_open(req, timeout):
            captured.append(json.loads(req.data.decode())["text"])
            return BytesIO(b'{"ok": true}')
        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            scanner.send_telegram("A short scanner status.")
        self.assertEqual(len(captured), 1)
        self.assertTrue(captured[0].endswith("Data from rblxvalue.com"))

    def test_robase_cash_telegram_messages_credit_robase_only(self):
        from io import BytesIO

        captured = []
        def fake_open(req, timeout):
            captured.append(json.loads(req.data.decode())["text"])
            return BytesIO(b'{"ok": true}')

        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            scanner.send_telegram("💵 CASH PROFIT: $4.25")

        self.assertEqual(len(captured), 1)
        self.assertIn(scanner.ROBASE_ATTRIBUTION, captured[0])
        self.assertNotIn(scanner.RBLXVALUE_ATTRIBUTION, captured[0])
        self.assertTrue(captured[0].endswith(scanner.ROBASE_ATTRIBUTION))

    def test_chroma_digest_gets_both_price_and_rblxvalue_attributions(self):
        from io import BytesIO

        captured = []
        def fake_open(req, timeout):
            captured.append(json.loads(req.data.decode())["text"])
            return BytesIO(b'{"ok": true, "result": {"message_id": 77}}')
        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            scanner.send_telegram(
                "💎 MM2 CHROMA.GG 7D OPPORTUNITIES\n"
                "Item prices use Chroma.gg Price (7d).\n"
                "RBLXValue Supreme non-loss gate."
            )
        self.assertEqual(len(captured), 1)
        self.assertIn(scanner.ROBASE_ATTRIBUTION, captured[0])
        self.assertIn(scanner.RBLXVALUE_ATTRIBUTION, captured[0])

    def test_telegram_partial_multipart_delivery_is_quarantined(self):
        from io import BytesIO
        from urllib.error import HTTPError

        calls = []
        def fake_open(req, timeout):
            calls.append(req)
            if len(calls) == 1:
                return BytesIO(b'{"ok": true}')
            raise HTTPError(
                req.full_url, 400, "bad request", {},
                BytesIO(b'{"ok": false, "description": "rejected"}')
            )

        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            with self.assertRaisesRegex(scanner.TelegramDeliveryUncertain, "partially delivered"):
                scanner.send_telegram("X" * 5000)
        self.assertEqual(len(calls), 2)

    def test_telegram_rate_limit_is_selected_from_safe_chat_type(self):
        self.assertEqual(scanner.telegram_alert_delay("private", 3.2), 1.05)
        self.assertEqual(scanner.telegram_alert_delay("group", 3.2), 3.2)
        self.assertEqual(scanner.telegram_alert_delay("supergroup", 3.2), 3.2)
        self.assertEqual(scanner.telegram_alert_delay("channel", 3.2), 3.2)
        self.assertEqual(scanner.telegram_alert_delay("unknown", 3.2), 3.2)
        self.assertEqual(scanner.telegram_alert_delay("", 4.5), 4.5)
        self.assertEqual(scanner.telegram_alert_delay("private", 0.2), 1.05)
        self.assertEqual(scanner.telegram_alert_delay("group", 1.0), 3.2)

    def test_telegram_respects_minimum_chat_interval(self):
        from io import BytesIO

        monotonic_values = iter([100.0, 100.0, 100.2, 101.0])
        with (
            patch("scanner.BOT_TOKEN", "test-token"),
            patch("scanner.CHAT_ID", "123"),
            patch("scanner.ALERT_DELAY_SECONDS", 1.0),
            patch("scanner._LAST_TELEGRAM_SEND_AT", 0.0),
            patch("scanner.time.monotonic", side_effect=lambda: next(monotonic_values)),
            patch("scanner.time.sleep") as sleep,
            patch("scanner.TELEGRAM_OPENER.open", side_effect=lambda req, timeout: BytesIO(b'{"ok": true}')),
        ):
            scanner.send_telegram("first")
            scanner.send_telegram("second")
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.8, places=6)

    def test_telegram_429_is_retried_only_once(self):
        from io import BytesIO
        from urllib.error import HTTPError

        calls = []
        def rate_limited(req, timeout):
            calls.append(req)
            raise HTTPError(
                req.full_url, 429, "too many requests", {},
                BytesIO(b'{"ok": false, "error_code": 429, "parameters": {"retry_after": 1}}')
            )

        monotonic_values = iter([200.0, 200.0, 201.0, 201.0])
        with (
            patch("scanner.BOT_TOKEN", "test-token"),
            patch("scanner.CHAT_ID", "123"),
            patch("scanner.ALERT_DELAY_SECONDS", 0.0),
            patch("scanner._LAST_TELEGRAM_SEND_AT", 0.0),
            patch("scanner.time.monotonic", side_effect=lambda: next(monotonic_values)),
            patch("scanner.time.sleep") as sleep,
            patch("scanner.TELEGRAM_OPENER.open", side_effect=rate_limited),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                scanner.send_telegram("test")
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(sleep.call_args.args[0], 3)

    def test_telegram_send_does_not_retry_uncertain_network_failure(self):
        calls = []
        def fail_open(req, timeout):
            calls.append(req)
            from urllib.error import URLError
            raise URLError("connection reset after request")
        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fail_open
        ):
            with self.assertRaises(scanner.TelegramDeliveryUncertain):
                scanner.send_telegram("test")
        self.assertEqual(len(calls), 1)

    def test_uncertain_delivery_quarantine_never_expires_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "uncertain.json"
            with patch("scanner.UNCERTAIN_FILE", path), patch("scanner.time.time", return_value=1000):
                scanner.save_uncertain_ids({"old-listing"})
            with patch(
                "scanner.UNCERTAIN_FILE", path
            ), patch(
                "scanner.time.time", return_value=1000 + 90 * 24 * 60 * 60
            ):
                state, expired = scanner.load_uncertain_state()
                self.assertEqual(state, {"old-listing": 1000.0})
                self.assertEqual(expired, [])
                self.assertEqual(scanner.load_uncertain_ids(), {"old-listing"})


    def test_uncertain_telegram_delivery_ids_are_persisted_and_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "telegram_uncertain.json"
            with patch("scanner.UNCERTAIN_FILE", path):
                scanner.save_uncertain_ids({"listing-a", "listing-b"})
                self.assertEqual(
                    scanner.load_uncertain_ids(), {"listing-a", "listing-b"}
                )

    def test_first_seen_state_round_trips_and_rejects_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "first_seen_ads.json"
            with patch("scanner.FIRST_SEEN_FILE", path):
                timestamp = "2026-11-12T19:00:00+00:00"
                scanner.save_first_seen_ads({"ad-1": timestamp})
                self.assertEqual(scanner.load_first_seen_ads(), {"ad-1": timestamp})
                path.write_text("{bad", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "First-seen"):
                    scanner.load_first_seen_ads()

    def test_history_migrates_legacy_rows_and_records_first_seen_and_alert_times(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            path.write_text(
                "detected_at_utc,listing_id,profit_supreme,profit_margin_percent,you_give,you_receive,listing_url,owner_url\n"
                "2026-11-11T10:00:00+00:00,old-id,5,50,10,15,https://example.test/old,\n",
                encoding="utf-8",
            )
            listing = {
                "id": "new-id", "url": "https://example.test/new", "owner_url": "",
                "first_seen_at_utc": "2026-11-12T19:00:00+00:00",
                "alert_attempted_at_utc": "2026-11-12T19:01:00+00:00",
                "alerted_at_utc": "2026-11-12T19:01:02+00:00",
            }
            result = {"difference": 5, "margin": 50, "give_total": 10, "receive_total": 15}
            with patch("scanner.HISTORY_FILE", path):
                scanner.append_history(listing, result)
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([row["listing_id"] for row in rows], ["old-id", "new-id"])
            self.assertEqual(rows[0]["alerted_at_utc"], "2026-11-11T10:00:00+00:00")
            self.assertEqual(rows[1]["first_seen_at_utc"], listing["first_seen_at_utc"])
            self.assertEqual(rows[1]["alert_attempted_at_utc"], listing["alert_attempted_at_utc"])
            self.assertEqual(rows[1]["alerted_at_utc"], listing["alerted_at_utc"])

    def test_history_write_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            listing = {"id": "abc", "url": "https://example.test/ad", "owner_url": ""}
            result = {"difference": 5, "margin": 50, "give_total": 10, "receive_total": 15}
            with patch("scanner.HISTORY_FILE", path):
                scanner.append_history(listing, result)
            self.assertEqual(len(path.read_text().splitlines()), 2)
            self.assertFalse(path.with_name("history.csv.tmp").exists())

    def test_owner_profile_is_the_primary_telegram_link(self):
        listing = {
            "url": "https://bloxswaps.com/fr/trade-mm2?ad=abc",
            "owner_url": "https://bloxswaps.com/fr/users/12345?tab=trade-ads",
        }
        message = scanner.format_trade_message(listing, 10, ["give"], 20, ["receive"], 10)
        self.assertIn('<a href="https://bloxswaps.com/fr/users/12345">Trader profile</a>', message)
        self.assertLess(message.index("👤 "), message.index("🔗 "))
        self.assertLess(message.index("👤 "), message.index("📤 <b>YOU GIVE</b>"))
        self.assertNotIn("QUANTITY PROVENANCE", message)
        self.assertNotIn("raw=", message)

    def test_unvalued_trade_message_is_explicit_and_links_owner(self):
        listing = {
            "give_items": [{"name": "Knife A", "quantity": 2}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
            "owner_url": "https://bloxswaps.com/fr/users/123",
            "url": "https://bloxswaps.com/fr/trade-mm2?ad=abc",
        }
        message = scanner.format_unvalued_message(listing, ["Knife B"])
        self.assertIn("Knife A x2", message)
        self.assertIn("PROFIT: NOT CALCULATED", message)
        self.assertIn("👤 https://bloxswaps.com/fr/users/123", message)

    def test_owner_link_survives_telegram_truncation(self):
        listing = {
            "url": "https://bloxswaps.com/fr/trade-mm2?ad=abc",
            "owner_url": "https://bloxswaps.com/fr/users/12345?tab=trade-ads",
        }
        many_items = [f"• Item {i} — 1 each = 1" for i in range(500)]
        message = scanner.format_trade_message(listing, 500, many_items, 500, many_items, 0)
        captured = []
        def fake_open(req, timeout):
            captured.append(json.loads(req.data.decode())["text"])
            from io import BytesIO
            return BytesIO(b'{"ok": true}')
        with patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), patch(
            "scanner.TELEGRAM_OPENER.open", side_effect=fake_open
        ):
            scanner.send_telegram(message)
        self.assertIn('<a href="https://bloxswaps.com/fr/users/12345">Trader profile</a>', captured[0])
        self.assertGreater(len(captured), 1)
        self.assertTrue(all(len(part) <= scanner.TELEGRAM_MAX_CHARS for part in captured))
        self.assertFalse(any("more items" in part for part in captured))

    def test_one_definite_telegram_failure_does_not_stop_later_alerts(self):
        html = """
        <article>
          <div>Propose <img alt="Knife B x5"></div>
          <div>Recherche <img alt="Knife A"></div>
          <a href="/fr/trade-mm2?ad=offer-one">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        <article>
          <div>Propose <img alt="Knife B x5"></div>
          <div>Recherche <img alt="Knife A"></div>
          <a href="/fr/trade-mm2?ad=offer-two">Discussion</a>
          <a href="/fr/users/456">Owner</a>
        </article>
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = {
                "knife a": {"name": "Knife A", "value": 10},
                "knife b": {"name": "Knife B", "value": 20},
            }
            with (
                patch("scanner.CASH_FILTER", False),
                patch("scanner.BOT_TOKEN", "test-token"),
                patch("scanner.CHAT_ID", "123"),
                patch("scanner.ALERTED_FILE", root / "alerted.json"),
                patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.FAILURE_FILE", root / "failure.json"),
                patch("scanner.HISTORY_FILE", root / "history.csv"),
                patch("scanner.SEEN_FILE", root / "seen_ads.json"),
                 patch("scanner.PENDING_FILE", root / "pending.json"),
                 patch("scanner.PENDING_RECHECK_SCHEDULE_FILE", root / "pending_schedule.json"),
                 patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                 patch("scanner.WATCH_FILE", root / "watch.json"),
                patch("scanner.load_supreme_values", return_value=cash_ready_values(values)),
                patch("scanner.fetch_bloxswaps", return_value=with_rsc(html)),
                patch("scanner.send_telegram", side_effect=[RuntimeError("rejected"), None]) as send,
                patch("scanner.alert_cash_price_runway"),
                patch("scanner.compare_secondary_values", return_value=""),
            ):
                scanner.main()
            self.assertEqual(send.call_count, 2)
            second_message = send.call_args_list[1].args[0]
            self.assertIn("WARNING: quantity 5+", second_message)
            self.assertIn("WARNING: unusually high profit", second_message)
            self.assertIn("Knife B", second_message)
            self.assertIn("<code>×5</code>", second_message)
            alerted = json.loads((root / "alerted.json").read_text(encoding="utf-8"))["alerted"]
            self.assertEqual(len(alerted), 1)
            seen = json.loads((root / "seen_ads.json").read_text(encoding="utf-8"))["ad_ids"]
            self.assertEqual(seen, ["offer-two"])
            pending = json.loads((root / "pending.json").read_text(encoding="utf-8"))["pending"]
            schedule = json.loads((root / "pending_schedule.json").read_text(encoding="utf-8"))["schedule"]
            self.assertIn("offer-one", pending)
            self.assertEqual(schedule["offer-one"]["reason"], "telegram_failure")


    def test_unbounded_unknown_stack_is_never_sent_as_a_profitable_trade(self):
        html = """
        <article>
          <div>Propose <img alt="Spirit"></div>
          <div>Recherche <span class="quantity-badge">x?</span><img alt="Harvester"></div>
          <a href="/fr/trade-mm2?ad=manual-review-test">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = {
                "harvester": {"name": "Harvester", "value": 265},
                "spirit": {"name": "Spirit", "value": 540},
            }
            with (
                patch("scanner.BOT_TOKEN", "test-token"),
                patch("scanner.CHAT_ID", "123"),
                patch("scanner.ALERTED_FILE", root / "alerted.json"),
                patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.FAILURE_FILE", root / "failure.json"),
                patch("scanner.HISTORY_FILE", root / "history.csv"),
                patch("scanner.SEEN_FILE", root / "seen_ads.json"),
                patch("scanner.PENDING_FILE", root / "pending.json"),
                patch("scanner.WATCH_FILE", root / "watch.json"),
                patch("scanner.load_supreme_values", return_value=cash_ready_values(values)),
                patch("scanner.fetch_bloxswaps", return_value=with_rsc(html)),
                patch("scanner.send_telegram") as send,
                patch("scanner.compare_secondary_values", return_value=""),
                patch("scanner.MIN_PROFIT_PERCENT", 0),
            ):
                scanner.main()
            trade_messages = [call.args[0] for call in send.call_args_list if "💎 MM2 TRADE" in call.args[0]]
            self.assertEqual(trade_messages, [])
            self.assertFalse(any("∞" in call.args[0] for call in send.call_args_list))
            self.assertFalse((root / "pending.json").exists())
            self.assertFalse((root / "alerted.json").exists())

    def test_unknown_receive_stack_does_not_produce_infinite_profit(self):
        listing = {
            "give_items": [{"name": "Heartblade", "quantity": 1, "quantity_source": "structured",
                            "quantity_min": 1, "quantity_max": 1}],
            "receive_items": [{"name": "Xmas", "quantity": None, "quantity_source": "uncertain",
                               "quantity_min": 1, "quantity_max": None, "quantity_reason": "quantity missing"}],
        }
        values = {
            "heartblade": {"name": "Heartblade", "value": 65},
            "xmas": {"name": "Xmas", "value": 8, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertIsNone(result)
        self.assertTrue(any("quantity unknown" in value for value in missing))


    def test_main_quarantines_uncertain_telegram_delivery_on_next_scan(self):
        html = """
        <article>
          <div>Propose <img alt="Knife B"></div>
          <div>Recherche <img alt="Knife A"></div>
          <a href="/fr/trade-mm2?ad=uncertain-test">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = {
                "knife a": {"name": "Knife A", "value": 10},
                "knife b": {"name": "Knife B", "value": 20},
            }
            with (
                patch("scanner.CASH_FILTER", False),
                patch("scanner.BOT_TOKEN", "test-token"),
                patch("scanner.CHAT_ID", "123"),
                patch("scanner.ALERTED_FILE", root / "alerted.json"),
                patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.FAILURE_FILE", root / "failure.json"),
                patch("scanner.HISTORY_FILE", root / "history.csv"),
                patch("scanner.SEEN_FILE", root / "seen_ads.json"),
                 patch("scanner.PENDING_FILE", root / "pending.json"),
                 patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.load_supreme_values", return_value=cash_ready_values(values)),
                patch("scanner.fetch_bloxswaps", return_value=with_rsc(html)),
                patch("scanner.send_telegram", side_effect=scanner.TelegramDeliveryUncertain("unknown")),
                patch("scanner.compare_secondary_values", return_value=""),
            ):
                scanner.main()
                self.assertTrue((root / "uncertain.json").exists())
                scanner.send_telegram.reset_mock()
                scanner.send_telegram.side_effect = None
                scanner.send_telegram.return_value = None
                scanner.main()
                self.assertEqual(scanner.send_telegram.call_count, 0)
                self.assertTrue((root / "uncertain.json").exists())

    def test_main_retries_unmatched_offer_after_value_mapping_becomes_available(self):
        html = """
        <article>
          <div>Propose <img alt="Knife B"></div>
          <div>Recherche <img alt="Knife A"></div>
          <a href="/fr/trade-mm2?ad=retry-me">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sent = []
            value_sets = [
                {"knife a": {"name": "Knife A", "value": 10}},
                {"knife a": {"name": "Knife A", "value": 10},
                 "knife b": {"name": "Knife B", "value": 20}},
            ]
            with patch("scanner.CASH_FILTER", False), patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), \
                 patch("scanner.ALERTED_FILE", root / "alerted.json"), \
                 patch("scanner.FAILURE_FILE", root / "failure.json"), \
                 patch("scanner.HISTORY_FILE", root / "history.csv"), \
                 patch("scanner.SEEN_FILE", root / "seen_ads.json"), \
                 patch("scanner.PENDING_FILE", root / "pending.json"), \
                 patch("scanner.PENDING_RECHECK_SCHEDULE_FILE", root / "pending_schedule.json"), \
                 patch("scanner.WATCH_FILE", root / "watch.json"), \
                 patch("scanner.UNMATCHED_FILE", root / "unmatched_names.json"), \
                 patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"), \
                 patch("scanner.load_supreme_values", side_effect=[cash_ready_values(value) for value in value_sets]), \
                 patch("scanner.fetch_bloxswaps", return_value=with_rsc(html)), \
                 patch("scanner.send_telegram", side_effect=lambda message: sent.append(message)), \
                 patch("scanner.alert_cash_price_runway"), \
                 patch("scanner.compare_secondary_values", return_value=""):
                scanner.main()
                scanner.main()
            # Unknown-valued offers generate a maintenance notice, remain pending, and are re-evaluated.
            trade_messages = [message for message in sent if "💎 MM2 TRADE" in message]
            self.assertEqual(len(trade_messages), 1)
            self.assertNotIn("MANUAL VALUE CHECK", "".join(trade_messages))
            self.assertTrue((root / "alerted.json").exists())
            seen = json.loads((root / "seen_ads.json").read_text(encoding="utf-8"))["ad_ids"]
            unmatched = json.loads((root / "unmatched_names.json").read_text(encoding="utf-8"))
            self.assertIn("knife b", unmatched)
            self.assertIn("retry-me", seen)
            self.assertFalse((root / "pending.json").exists())

    def test_all_qualified_offers_send_without_per_run_cap(self):
        def html(ad_ids):
            cards = []
            for ad in ad_ids:
                cards.append(f"""
                <article>
                  <div>Propose <img alt="Knife B"></div>
                  <div>Recherche <img alt="Knife A"></div>
                  <a href="/fr/trade-mm2?ad={ad}">Discussion</a>
                  <a href="/fr/users/123">Owner</a>
                </article>""")
            return "<html><body>" + "".join(cards) + "</body></html>"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sent = []
            page = html(["a", "b", "c", "d", "e"])
            values = {
                "knife a": {"name": "Knife A", "value": 10},
                "knife b": {"name": "Knife B", "value": 20},
            }
            with (
                patch("scanner.CASH_FILTER", False),
                patch("scanner.BOT_TOKEN", "test-token"),
                patch("scanner.CHAT_ID", "123"),
                patch("scanner.ALERTED_FILE", root / "alerted.json"),
                patch("scanner.FAILURE_FILE", root / "failure.json"),
                patch("scanner.HISTORY_FILE", root / "history.csv"),
                patch("scanner.SEEN_FILE", root / "seen_ads.json"),
                 patch("scanner.PENDING_FILE", root / "pending.json"),
                 patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.WATCH_FILE", root / "watch.json"),
                patch("scanner.load_supreme_values", return_value=cash_ready_values(values)),
                patch("scanner.fetch_bloxswaps", return_value=with_rsc(page)),
                patch("scanner.send_telegram", side_effect=lambda message: sent.append(message)),
                patch("scanner.compare_secondary_values", return_value=""),
                patch("scanner.alert_cash_price_runway"),
                patch("scanner.MAX_ALERTS_PER_RUN", 2),
                patch("scanner.ALERT_DELAY_SECONDS", 0),
            ):
                scanner.main()
                self.assertEqual(len(sent), 5)
                scanner.main()
                scanner.main()
                alerted = scanner.load_alerted()
            self.assertEqual(len(sent), 5)
            self.assertEqual(len(alerted), 5)
            self.assertEqual(len(set(alerted)), 5)
            self.assertEqual(len((root / "history.csv").read_text().splitlines()), 6)

    def test_overflow_qualified_offers_are_sent_as_independent_digest_messages(self):
        cards = []
        for ad in ("defer-a", "defer-b", "defer-c", "defer-d", "defer-e"):
            cards.append(f"""
            <article>
              <div>Propose <img alt="Knife B"></div>
              <div>Recherche <img alt="Knife A"></div>
              <a href="/fr/trade-mm2?ad={ad}">Discussion</a>
              <a href="/fr/users/123">Owner</a>
            </article>""")
        page = "<html><body>" + "".join(cards) + "</body></html>"
        values = {
            "knife a": {"name": "Knife A", "value": 10},
            "knife b": {"name": "Knife B", "value": 20},
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sent = []
            with (
                patch("scanner.CASH_FILTER", False),
                patch("scanner.BOT_TOKEN", "test-token"),
                patch("scanner.CHAT_ID", "123"),
                patch("scanner.ALERTED_FILE", root / "alerted.json"),
                patch("scanner.FAILURE_FILE", root / "failure.json"),
                patch("scanner.HISTORY_FILE", root / "history.csv"),
                patch("scanner.SEEN_FILE", root / "seen_ads.json"),
                patch("scanner.PENDING_FILE", root / "pending.json"),
                patch("scanner.PENDING_RECHECK_SCHEDULE_FILE", root / "pending_schedule.json"),
                patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"),
                patch("scanner.WATCH_FILE", root / "watch.json"),
                patch("scanner.load_supreme_values", return_value=cash_ready_values(values)),
                patch("scanner.fetch_bloxswaps", return_value=with_rsc(page)),
                patch("scanner.send_telegram", side_effect=lambda message: sent.append(message)),
                patch("scanner.compare_secondary_values", return_value=""),
                patch("scanner.ALERT_DELAY_SECONDS", 0),
            ):
                with patch("scanner.MAX_ALERTS_PER_SCAN", 2):
                    scanner.main()
                self.assertEqual(scanner.load_pending_ids(), {})
                individual = [message for message in sent if "💎 MM2 TRADE" in message and "DIGEST" not in message]
                digests = [message for message in sent if "MM2 TRADE " in message and "<b>DIGEST</b>" in message]
                self.assertEqual(len(individual), 2)
                self.assertEqual(len(digests), 3)
                for ad in ("defer-c", "defer-d", "defer-e"):
                    self.assertTrue(any(ad in message for message in digests))
                alerted = json.loads((root / "alerted.json").read_text(encoding="utf-8"))["alerted"]
                self.assertEqual(len(alerted), 5)
                sent_before = len(sent)
                with patch("scanner.MAX_ALERTS_PER_SCAN", 5):
                    scanner.main()
                self.assertEqual(len(sent), sent_before)

    def test_main_alerts_visible_qualifying_offers_once(self):
        def html(ad_ids):
            cards = []
            for ad in ad_ids:
                cards.append(f"""
                <article>
                  <div>Propose <img alt="Knife B"></div>
                  <div>Recherche <img alt="Knife A"></div>
                  <a href="/fr/trade-mm2?ad={ad}">Discussion</a>
                  <a href="/fr/users/123">Owner</a>
                </article>""")
            return "<html><body>" + "".join(cards) + "</body></html>"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sent = []
            sequence = [html(["old"]), html(["old", "new"]), html(["old", "new"])]
            with patch("scanner.CASH_FILTER", False), patch("scanner.BOT_TOKEN", "test-token"), patch("scanner.CHAT_ID", "123"), \
                 patch("scanner.ALERTED_FILE", root / "alerted.json"), \
                 patch("scanner.FAILURE_FILE", root / "failure.json"), \
                 patch("scanner.HISTORY_FILE", root / "history.csv"), \
                 patch("scanner.SEEN_FILE", root / "seen_ads.json"), \
                 patch("scanner.PENDING_FILE", root / "pending.json"), \
                 patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"), \
                 patch("scanner.load_supreme_values", return_value={
                     "knife a": {"name": "Knife A", "value": 10, "stability": "Stable"},
                     "knife b": {"name": "Knife B", "value": 20, "stability": "Stable"},
                 }), patch("scanner.fetch_bloxswaps", side_effect=[with_rsc(item) for item in sequence]), \
                 patch("scanner.send_telegram", side_effect=lambda message: sent.append(message)), \
                 patch("scanner.compare_secondary_values", return_value=""):
                scanner.main()
                scanner.main()
                scanner.main()
            trade_messages = [message for message in sent if "💎 MM2 TRADE" in message]
            self.assertEqual(len(trade_messages), 2)
            self.assertTrue((root / "history.csv").exists())
            self.assertTrue((root / "alerted.json").exists())



class CloudflareDetectionTests(IsolatedDataTestCase):
    def test_http_200_cloudflare_challenge_is_not_treated_as_empty_feed(self):
        challenge = b"<html><title>Just a moment...</title><div id='challenge-platform'></div></html>"
        with patch("scanner.request_with_retry", return_value=challenge):
            with self.assertRaisesRegex(RuntimeError, "(?i)cloudflare"):
                scanner.http_get("https://bloxswaps.com/fr/trade-mm2")


class ReceiveMarketQualityTests(IsolatedDataTestCase):
    def test_telegram_item_details_omit_rarity_but_keep_value_stability_and_demand(self):
        line = "• Knife B [godly / knife] x1 — 20 each = 20 | Stability (RBLXValue): Stable | Demand: 5/10 | Rarity: 4/10"
        rendered = scanner._format_telegram_item_line(line)
        self.assertIn("20 each", rendered)
        self.assertIn("Stability (RBLXValue):", rendered)
        self.assertIn("Demand 5/10", rendered)
        self.assertNotIn("Rarity", rendered)

    @staticmethod
    def _listing():
        return {
            "give_items": [{"name": "Knife A", "quantity": 1}],
            "receive_items": [{"name": "Knife B", "quantity": 1}],
        }

    @staticmethod
    def _values(receive_stability="Stable", receive_demand=5):
        return {
            "knife a": {"name": "Knife A", "variants": [{
                "id": "1", "slug": "knife-a", "name": "Knife A",
                "category": "godly", "type": "knife", "value": 10,
                "value_min": 10, "value_max": 10,
            }]},
            "knife b": {"name": "Knife B", "variants": [{
                "id": "2", "slug": "knife-b", "name": "Knife B",
                "category": "godly", "type": "knife", "value": 20,
                "value_min": 20, "value_max": 20,
                "stability": receive_stability, "demand": receive_demand,
                "rarity": 4,
            }]},
        }

    def test_stable_high_demand_receive_item_passes_and_is_explained(self):
        result, missing = scanner.evaluate_listing(
            self._listing(), self._values("Stable", 5)
        )
        self.assertEqual(missing, [])
        self.assertIsNotNone(result)
        self.assertEqual(result["receive_demand_score"], 5)
        self.assertEqual(result["receive_stability_score"], 3)
        self.assertIn("Demand: 5/10", result["receive_lines"][0])
        self.assertIn("Rarity: 4/10", result["receive_lines"][0])

    def test_low_demand_receive_item_is_excluded(self):
        result, missing = scanner.evaluate_listing(
            self._listing(), self._values("Stable", 2)
        )
        self.assertIsNone(result)
        self.assertTrue(any("Demand is low" in item for item in missing))

    def test_fluctuating_receive_item_is_excluded_from_best_alerts(self):
        result, missing = scanner.evaluate_listing(
            self._listing(), self._values("Fluctuating", 8)
        )
        self.assertIsNone(result)
        self.assertTrue(any("Fluctuating" in item for item in missing))

    def test_underpaid_for_receive_item_is_excluded_from_best_alerts(self):
        result, missing = scanner.evaluate_listing(
            self._listing(), self._values("Underpaid For", 8)
        )
        self.assertIsNone(result)
        self.assertTrue(any("Stability below Stable" in item for item in missing))

    def test_given_item_stability_does_not_filter_trade(self):
        listing = self._listing()
        values = self._values("Stable", 5)
        values["knife a"]["variants"][0]["stability"] = "Untradeable"
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertIsNotNone(result)

    def test_unverified_receive_demand_is_fail_closed(self):
        values = self._values("Stable", None)
        result, missing = scanner.evaluate_listing(self._listing(), values)
        self.assertIsNone(result)
        self.assertTrue(any("Demand unverified" in item for item in missing))


class UntypedCatalogEnrichmentTests(IsolatedDataTestCase):
    def _make_values(self, count=1):
        values = {}
        for index in range(count):
            slug = f"untyped-{index}"
            values[slug] = {
                "name": f"Untyped {index}",
                "variants": [{
                    "id": str(100 + index), "slug": slug, "name": f"Untyped {index}",
                    "category": "uncommon", "type": "", "value": None,
                    "raw_source_value": 25, "value_status": "not_listed",
                    "stability": "Stable", "demand": 3, "rarity": 4,
                }],
            }
        return values

    def test_detail_endpoint_recovers_missing_type_and_persists_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            values = self._make_values()
            cache_path = Path(directory) / "supreme_values.json"
            detail_path = Path(directory) / "detail_state.json"
            document = {
                "schema_version": 4, "source_last_updated": "2026-11-14 00:02:35",
                "source_items_total": 1091, "values": values,
            }
            detail = {
                "id": 100, "slug": "untyped-0", "name": "Untyped 0",
                "type": "Knife", "value_source_b": 25, "value_source_a": 20,
                "stability": "Stable", "demand": 3, "rarity": 4,
                "range": "20 - 25", "last_updated": "2026-11-14 00:02:35",
            }
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", detail_path),
                patch("scanner.VALUES_FILE", cache_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.api_get_json", return_value={"item": detail}) as api,
            ):
                changed = scanner._enrich_catalog_metadata_gaps(
                    values, document, {"last_updated": "2026-11-14 00:02:35"}
                )
                second = scanner._enrich_catalog_metadata_gaps(
                    values, document, {"last_updated": "2026-11-14 00:02:35"}
                )
            self.assertEqual(changed, 1)
            self.assertEqual(second, 0)
            api.assert_called_once_with("/items/untyped-0")
            variant = values["untyped-0"]["variants"][0]
            self.assertEqual(variant["type"], "knife")
            self.assertEqual(variant["value"], 25)
            self.assertEqual(variant["value_min"], 25)
            self.assertEqual(variant["value_max"], 25)
            self.assertTrue(cache_path.exists())

    def test_numeric_weapon_with_missing_stability_is_enriched(self):
        with tempfile.TemporaryDirectory() as directory:
            values = {
                "seer": {"name": "Seer", "variants": [{
                    "id": "1", "slug": "seer", "name": "Seer", "type": "knife",
                    "category": "godly", "value": 3, "value_min": 3, "value_max": 3,
                    "raw_source_value": 3, "value_status": "numeric",
                    "stability": None, "demand": 5, "rarity": 4,
                    "last_updated": "2026-11-13 00:00:00",
                }]}
            }
            document = {"source_last_updated": "source-v1", "values": values}
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", Path(directory) / "detail.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.api_get_json", return_value={"item": {
                    "id": 1, "slug": "seer", "type": "Knife", "stability": "Stable",
                    "demand": 5, "rarity": 4, "last_updated": "2026-11-13 00:00:00",
                }}),
            ):
                changed = scanner._enrich_catalog_metadata_gaps(values, document)
            self.assertEqual(changed, 1)
            self.assertEqual(values["seer"]["variants"][0]["stability"], "Stable")

    def test_detail_enrichment_never_exceeds_daily_lookup_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            values = self._make_values(7)
            document = {"source_last_updated": "2026-11-14 00:02:35", "values": values}
            def detail_for(path):
                slug = path.rsplit("/", 1)[-1]
                index = int(slug.rsplit("-", 1)[-1])
                return {"item": {"id": str(100 + index), "slug": slug, "type": "Knife"}}
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", Path(directory) / "detail.json"),
                patch("scanner.VALUES_FILE", Path(directory) / "values.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.api_get_json", side_effect=detail_for) as api,
            ):
                changed = scanner._enrich_catalog_metadata_gaps(values, document)
            self.assertEqual(api.call_count, 6)
            self.assertEqual(changed, 6)
            self.assertEqual(sum(bool(v["variants"][0]["type"]) for v in values.values()), 6)

    def test_unchanged_untyped_item_is_not_requeried_after_source_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            values = self._make_values()
            variant = values["untyped-0"]["variants"][0]
            variant["last_updated"] = "2026-11-13 00:00:00"
            document = {"source_last_updated": "source-v1", "values": values}
            detail = {"item": {
                "id": "100", "slug": "untyped-0", "name": "Untyped 0",
                "type": None, "last_updated": "2026-11-13 00:00:00",
            }}
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", Path(directory) / "detail.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.api_get_json", return_value=detail) as api,
            ):
                scanner._enrich_catalog_metadata_gaps(values, document, {"last_updated": "source-v1"})
                document["source_last_updated"] = "source-v2"
                scanner._enrich_catalog_metadata_gaps(values, document, {"last_updated": "source-v2"})
            api.assert_called_once_with("/items/untyped-0")

    def test_interrupted_pending_detail_lookup_retries_after_backoff(self):
        with tempfile.TemporaryDirectory() as directory:
            values = self._make_values()
            document = {"source_last_updated": "source-v1", "values": values}
            detail_path = Path(directory) / "detail.json"
            detail_path.write_text(json.dumps({
                "version": 1, "day": "", "daily_lookups": 0,
                "attempted": {
                    "untyped-0": {
                        "source_version": "source-v1", "item_last_updated": None,
                        "attempted_at": 1, "retry_after": 1, "status": "pending",
                    }
                },
            }), encoding="utf-8")
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", detail_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.time.time", return_value=100000),
                patch("scanner.api_get_json", return_value={"item": {
                    "id": "100", "slug": "untyped-0", "type": "Knife",
                }}) as api,
            ):
                changed = scanner._enrich_catalog_metadata_gaps(values, document)
            self.assertEqual(changed, 1)
            api.assert_called_once_with("/items/untyped-0")

    def test_detail_identity_mismatch_does_not_change_item_type(self):
        with tempfile.TemporaryDirectory() as directory:
            values = self._make_values()
            document = {"source_last_updated": "2026-11-14 00:02:35", "values": values}
            with (
                patch("scanner.RBLXVALUE_DETAIL_FILE", Path(directory) / "detail.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_MAX_DETAIL_LOOKUPS_PER_DAY", 6),
                patch("scanner.api_get_json", return_value={"item": {
                    "id": "999", "slug": "untyped-0", "type": "Knife"
                }}),
            ):
                changed = scanner._enrich_catalog_metadata_gaps(values, document)
            self.assertEqual(changed, 0)
            self.assertEqual(values["untyped-0"]["variants"][0]["type"], "")


class SourceMetaSnapshotTests(IsolatedDataTestCase):
    def test_cache_requires_both_source_timestamp_and_item_count_to_match(self):
        document = {"source_last_updated": "2026-11-14 00:00:00", "source_items_total": 1091}
        matching = {"last_updated": "2026-11-14 00:00:00", "items_total": 1091}
        changed_time = {"last_updated": "2026-11-14 12:00:00", "items_total": 1091}
        changed_count = {"last_updated": "2026-11-14 00:00:00", "items_total": 1092}
        self.assertTrue(scanner._source_snapshot_matches_meta(document, matching))
        self.assertFalse(scanner._source_snapshot_matches_meta(document, changed_time))
        self.assertFalse(scanner._source_snapshot_matches_meta(document, changed_count))
        self.assertFalse(scanner._source_snapshot_matches_meta({}, matching))

class RblxValueMetaPollingTests(IsolatedDataTestCase):
    def test_meta_is_cached_for_two_hours_and_refreshed_when_due(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rblxvalue_meta.json"
            payload = {
                "last_updated": "2026-11-14 00:00:00",
                "totals": {"items": 1091, "sets": 40},
                "update_interval_hours": 12,
            }
            with (
                patch("scanner.RBLXVALUE_META_FILE", path),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", side_effect=[1000, 1500, 8201]),
                patch("scanner.api_get_json", return_value=payload) as api,
            ):
                first = scanner._fetch_rblxvalue_meta()
                second = scanner._fetch_rblxvalue_meta()
                third = scanner._fetch_rblxvalue_meta()
            self.assertEqual(first["last_updated"], payload["last_updated"])
            self.assertEqual(second, first)
            self.assertEqual(third["items_total"], 1091)
            self.assertEqual(api.call_count, 2)
            self.assertEqual(api.call_args_list[0].args, ("/meta",))

    def test_recent_but_incomplete_meta_state_is_refetched(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rblxvalue_meta.json"
            path.write_text(json.dumps({
                "schema_version": 1, "checked_at_epoch": 990,
                "items_total": 1091,
            }), encoding="utf-8")
            payload = {
                "last_updated": "2026-11-14 00:00:00",
                "totals": {"items": 1091, "sets": 40},
            }
            with (
                patch("scanner.RBLXVALUE_META_FILE", path),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json", return_value=payload) as api,
            ):
                result = scanner._fetch_rblxvalue_meta()
            api.assert_called_once_with("/meta")
            self.assertEqual(result["last_updated"], payload["last_updated"])

    def test_forced_meta_check_bypasses_recent_successful_poll(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "meta.json"
            payload = {
                "last_updated": "2026-11-14 00:00:00",
                "totals": {"items": 1091, "sets": 40},
            }
            with (
                patch("scanner.RBLXVALUE_META_FILE", path),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", side_effect=[1000, 1100]),
                patch("scanner.api_get_json", return_value=payload) as api,
            ):
                first = scanner._fetch_rblxvalue_meta()
                second = scanner._fetch_rblxvalue_meta(force=True)
            self.assertEqual(first["last_updated"], second["last_updated"])
            self.assertEqual(api.call_count, 2)

    def test_meta_rejects_implausible_catalogue_totals(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("scanner.RBLXVALUE_META_FILE", Path(directory) / "meta.json"),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json", return_value={
                    "last_updated": "2026-11-14 00:00:00", "totals": {"items": 1}
                }),
            ):
                with self.assertRaisesRegex(RuntimeError, "Implausible source item total"):
                    scanner._fetch_rblxvalue_meta()


    def test_failed_meta_request_is_throttled_before_next_scan_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "meta.json"
            with (
                patch("scanner.RBLXVALUE_META_FILE", path),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", side_effect=[1000, 1200, 1201]),
                patch("scanner.api_get_json", side_effect=RuntimeError("temporary upstream failure")) as api,
            ):
                with self.assertRaisesRegex(RuntimeError, "temporary upstream failure"):
                    scanner._fetch_rblxvalue_meta()
                self.assertIsNone(scanner._fetch_rblxvalue_meta())
                self.assertIsNone(scanner._fetch_rblxvalue_meta(force=True))
            api.assert_called_once_with("/meta")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_attempt_at_epoch"], 1000)


class CacheTTLTests(IsolatedDataTestCase):
    def test_supreme_audit_records_every_identity_and_collision(self):
        with tempfile.TemporaryDirectory() as directory:
            audit_path = Path(directory) / "supreme_values_audit.json"
            values = {
                "same name": {
                    "name": "Same Name",
                    "variants": [
                        {"name": "Same Name", "id": "1", "slug": "same-a", "category": "godly", "type": "knife", "value": 10, "raw_source_value": 10, "value_status": "numeric", "stability": "Rising"},
                        {"name": "Same Name", "id": "2", "slug": "same-b", "category": "ancient", "type": "knife", "value": 20, "raw_source_value": 20, "value_status": "numeric"},
                    ],
                },
                "unvalued": {
                    "name": "Unvalued",
                    "variants": [
                        {"name": "Unvalued", "id": "3", "slug": "unvalued", "category": "common", "type": "gun", "value": None, "raw_source_value": "x4", "value_status": "tier_item_count", "range": "N/A"},
                    ],
                },
                "untyped": {
                    "name": "Untyped",
                    "variants": [
                        {"name": "Untyped", "id": "4", "slug": "untyped", "category": "uncommon", "value": 5, "value_status": "numeric"},
                    ],
                },
            }
            values["unvalued"]["variants"][0].update({"demand": 4, "rarity": 2, "acronym": "UV"})
            with patch("scanner.VALUES_AUDIT_FILE", audit_path):
                scanner._write_supreme_values_audit(values, fetched_at=123)
            report = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertEqual(report["counts"]["records"], 4)
            self.assertEqual(report["counts"]["numeric"], 3)
            self.assertEqual(report["counts"]["non_numeric"], 1)
            self.assertEqual(report["counts"]["identity_collisions"], 1)
            self.assertEqual(report["counts"]["weapons"], 3)
            self.assertEqual(report["counts"]["knives"], 2)
            self.assertEqual(report["counts"]["guns"], 1)
            self.assertEqual(report["counts"]["weapons_missing_stability"], 2)
            self.assertEqual(report["counts"]["records_missing_type"], 1)
            self.assertEqual(report["counts"]["weapon_candidates_unclassified"], 1)
            self.assertEqual({row["id"] for row in report["items"]}, {"1", "2", "3", "4"})
            self.assertEqual(next(row for row in report["items"] if row["id"] == "1")["stability"], "Rising")
            self.assertEqual(next(row for row in report["items"] if row["id"] == "3")["demand"], 4)
            self.assertEqual(next(row for row in report["items"] if row["id"] == "3")["range"], "N/A")
            self.assertEqual(next(row for row in report["items"] if row["id"] == "3")["acronym"], "UV")

    def test_supreme_stability_is_preserved_and_shown_for_each_weapon(self):
        rows = [
            {"id": 1, "slug": "harvester", "name": "Harvester",
             "category": "ancient", "type": "knife", "value_source_b": 265,
             "stability": "Doing Well"},
            {"id": 2, "slug": "spirit", "name": "Spirit",
             "category": "godly", "type": "knife", "value_source_b": 540,
             "stability": "Stable"},
        ] + [
            {"id": i + 100, "slug": f"stability-test-{i}", "name": f"Stability Test {i}",
             "category": "godly", "type": "knife", "value_source_b": i + 20,
             "stability": None if i == 0 else "Stable"}
            for i in range(98)
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "supreme_values.json"
            audit_path = Path(directory) / "supreme_values_audit.json"
            with (
                patch("scanner.VALUES_FILE", cache_path),
                patch("scanner.VALUES_AUDIT_FILE", audit_path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.api_get_json_conditional", return_value=({"items": rows, "total": len(rows)}, None, False)),
                patch("scanner.time.sleep"),
            ):
                values = load_supreme_values()
            total, lines, missing = scanner.calculate_side(
                [{"name": "Harvester", "quantity": 1, "catalog_slug": "harvester"}],
                values, side="give"
            )
            self.assertEqual(total, 265)
            self.assertEqual(missing, [])
            self.assertIn("Stability: Doing Well", lines[0])
            self.assertEqual(values["spirit"]["variants"][0]["stability"], "Stable")
            self.assertEqual(values["stability test 0"]["variants"][0]["stability"], None)
            saved = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], 5)
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertEqual(next(row for row in audit["items"] if row["slug"] == "harvester")["stability"], "Doing Well")

    def test_fresh_supreme_snapshot_is_reused_within_ttl(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            values = {
                f"item {i}": {
                    "name": f"Item {i}", "value": i + 1,
                    "variants": [{"id": str(i), "slug": f"item-{i}", "name": f"Item {i}", "category": "godly", "type": "knife", "value": i + 1, "value_min": i + 1, "value_max": i + 1, "raw_source_value": i + 1}],
                }
                for i in range(100)
            }
            path.write_text(json.dumps({"schema_version": 4, "fetched_at": 990, "values": values}), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.VALUES_TTL_SECONDS", 300),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.RBLXVALUE_API_KEY", ""),
                patch("scanner.api_get_json_conditional") as api,
            ):
                loaded = scanner.load_supreme_values()
            self.assertEqual(len(loaded), 100)
            api.assert_not_called()

    def test_cached_blended_value_is_replaced_by_raw_supreme_source_value(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            values = {
                f"item {i}": {
                    "name": f"Item {i}", "value": 999, "value_min": 800, "value_max": 1200,
                    "variants": [{
                        "id": str(i), "slug": f"item-{i}", "name": f"Item {i}",
                        "category": "godly", "type": "knife", "value": 999,
                        "value_min": 800, "value_max": 1200, "raw_source_value": i + 1,
                    }],
                }
                for i in range(100)
            }
            path.write_text(json.dumps({"schema_version": 4, "fetched_at": 990, "values": values}), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.VALUES_TTL_SECONDS", 300),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.RBLXVALUE_API_KEY", ""),
            ):
                loaded = scanner.load_supreme_values()
            variant = loaded["item 0"]["variants"][0]
            self.assertEqual(variant["value"], 1)
            self.assertEqual(variant["value_min"], 1)
            self.assertEqual(variant["value_max"], 1)
            self.assertEqual(loaded["item 0"]["value"], 1)
            self.assertEqual(loaded["item 0"]["value_min"], 1)
            self.assertEqual(loaded["item 0"]["value_max"], 1)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], 5)
            self.assertEqual(saved["value_source_policy"], "value_source_b_supreme_only_scalar_v1")

    def test_legacy_highest_only_supreme_cache_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            values = {f"item {i}": {"name": f"Item {i}", "value": i + 1} for i in range(100)}
            path.write_text(json.dumps({"fetched_at": 990, "values": values}), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.VALUES_TTL_SECONDS", 300),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.RBLXVALUE_API_KEY", ""),
            ):
                with self.assertRaisesRegex(RuntimeError, "fresh cached source_b snapshot"):
                    scanner.load_supreme_values()

    def test_expired_supreme_snapshot_is_never_used_without_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            values = {f"item {i}": {"name": f"Item {i}", "value": i + 1} for i in range(100)}
            path.write_text(json.dumps({"schema_version": 2, "fetched_at": 100, "values": values}), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.VALUES_TTL_SECONDS", 300),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.RBLXVALUE_API_KEY", ""),
            ):
                with self.assertRaisesRegex(RuntimeError, "fresh cached source_b snapshot"):
                    scanner.load_supreme_values()

    def test_fresh_bloxswaps_item_catalogue_is_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.json"
            items = {"item-id": {"id": "item-id", "displayName": "Snowcannon"}}
            path.write_text(json.dumps({"fetched_at": 990, "items": items}), encoding="utf-8")
            with (
                patch("scanner.BLOXSWAPS_ITEMS_FILE", path),
                patch("scanner.BLOXSWAPS_ITEMS_TTL_SECONDS", 3600),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.bloxswaps_api_get_json") as api,
            ):
                loaded = scanner.fetch_bloxswaps_items_map()
            self.assertEqual(loaded, items)
            api.assert_not_called()



class SupremePaginationIntegrityTests(IsolatedDataTestCase):
    @staticmethod
    def _rows(start, count):
        return [
            {"id": start + i, "slug": f"page-item-{start + i}",
             "name": f"Page Item {start + i}", "category": "godly",
             "type": "knife", "value_source_b": start + i + 1}
            for i in range(count)
        ]

    def _assert_refresh_rejected(self, responses):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "supreme_values.json"
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", Path(directory) / "audit.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.api_get_json_conditional", side_effect=responses),
                patch("scanner.time.sleep"),
            ):
                with self.assertRaisesRegex(RuntimeError, "refusing partial snapshot"):
                    scanner.load_supreme_values()
            self.assertFalse(cache.exists(), "partial API data must never replace the trusted cache")

    def test_short_non_final_page_is_rejected(self):
        self._assert_refresh_rejected([
            ({"items": self._rows(0, 100), "total": 150}, '"page-0"', False),
            ({"items": self._rows(100, 20), "total": 150}, '"page-100"', False),
        ])

    def test_changing_total_during_pagination_is_rejected(self):
        self._assert_refresh_rejected([
            ({"items": self._rows(0, 100), "total": 150}, '"page-0"', False),
            ({"items": self._rows(100, 50), "total": 200}, '"page-100"', False),
        ])



class SupremeMetadataGateTests(IsolatedDataTestCase):
    def test_expired_or_missing_cache_never_paginates_without_verified_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("scanner.VALUES_FILE", Path(directory) / "supreme.json"),
                patch("scanner.VALUES_AUDIT_FILE", Path(directory) / "audit.json"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.RBLXVALUE_META_POLL_ENABLED", True),
                patch("scanner._fetch_rblxvalue_meta", return_value=None),
                patch("scanner.api_get_json_conditional") as pages,
            ):
                with self.assertRaisesRegex(RuntimeError, "metadata is unavailable"):
                    scanner.load_supreme_values()
            pages.assert_not_called()


class RblxValueKeyHealthCheckTests(IsolatedDataTestCase):
    @staticmethod
    def _fresh_cache(path):
        values = {
            f"item {i}": {
                "name": f"Item {i}",
                "value": i + 1,
                "value_min": i + 1,
                "value_max": i + 1,
                "value_status": "numeric",
                "variants": [{
                    "id": str(i), "slug": f"item-{i}", "name": f"Item {i}",
                    "category": "godly", "type": "knife", "value": i + 1,
                    "value_min": i + 1, "value_max": i + 1,
                    "value_status": "numeric", "raw_source_value": i + 1,
                }],
            }
            for i in range(100)
        }
        path.write_text(json.dumps({
            "schema_version": 4, "fetched_at": 990, "values": values, "pages": {}
        }), encoding="utf-8")
        return values

    def test_fresh_cache_performs_one_small_key_check_when_due(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            expected = self._fresh_cache(cache)
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_secret"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional", return_value=({"items": [{"id": 1}], "credit": "Data from rblxvalue.com"}, None, False)) as api,
            ):
                loaded = scanner.load_supreme_values()
            self.assertEqual(loaded, expected)
            api.assert_called_once_with("/items", {"limit": 1, "offset": 0})
            saved = json.loads(health.read_text(encoding="utf-8"))
            self.assertEqual(saved["key_fingerprint"], scanner.rblxvalue_guard.key_fingerprint("rbx_test_secret"))
            self.assertTrue(saved["attribution_required"])
            self.assertNotIn("rbx_test_secret", health.read_text(encoding="utf-8"))

    def test_successful_key_check_is_throttled_for_six_hours(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            expected = self._fresh_cache(cache)
            health.write_text(json.dumps({
                "schema_version": 1,
                "key_fingerprint": scanner.rblxvalue_guard.key_fingerprint("test-key"),
                "last_attempt_at_epoch": 900,
                "last_success_at_epoch": 900,
                "attribution_required": False,
            }), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional") as api,
            ):
                self.assertEqual(scanner.load_supreme_values(), expected)
            api.assert_not_called()


    def test_legacy_success_state_without_credit_metadata_is_refreshed_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            expected = self._fresh_cache(cache)
            health.write_text(json.dumps({
                "schema_version": 1,
                "key_fingerprint": scanner.rblxvalue_guard.key_fingerprint("test-key"),
                "last_attempt_at_epoch": 900,
                "last_success_at_epoch": 900,
            }), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional", return_value=(
                    {"items": [{"id": 1}], "credit": "Data from rblxvalue.com"}, None, False
                )) as api,
            ):
                self.assertEqual(scanner.load_supreme_values(), expected)
            api.assert_called_once_with("/items", {"limit": 1, "offset": 0})
            saved = json.loads(health.read_text(encoding="utf-8"))
            self.assertTrue(saved["attribution_required"])



    def test_legacy_inconclusive_state_still_respects_retry_cooldown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            expected = self._fresh_cache(cache)
            health.write_text(json.dumps({
                "schema_version": 1,
                "key_fingerprint": scanner.rblxvalue_guard.key_fingerprint("test-key"),
                "last_attempt_at_epoch": 950,
                "last_success_at_epoch": 900,
            }), encoding="utf-8")
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional") as api,
            ):
                self.assertEqual(scanner.load_supreme_values(), expected)
            api.assert_not_called()


    def test_transient_health_check_failure_does_not_discard_fresh_cache_or_repeat_each_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            expected = self._fresh_cache(cache)
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional", side_effect=RuntimeError("temporary network failure")) as api,
            ):
                self.assertEqual(scanner.load_supreme_values(), expected)
                self.assertEqual(scanner.load_supreme_values(), expected)
            api.assert_called_once()
            saved = json.loads(health.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_attempt_at_epoch"], 1000)
            self.assertIsNone(saved["last_success_at_epoch"])

    def test_explicit_key_rejection_is_not_hidden_by_fresh_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "supreme.json"
            health = root / "key-health.json"
            self._fresh_cache(cache)
            with (
                patch("scanner.VALUES_FILE", cache),
                patch("scanner.VALUES_AUDIT_FILE", root / "audit.json"),
                patch("scanner.RBLXVALUE_KEY_HEALTH_FILE", health),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.api_get_json_conditional", side_effect=scanner.rblxvalue_guard.RblxValueKeyBlocked("key rejected")),
            ):
                with self.assertRaisesRegex(scanner.rblxvalue_guard.RblxValueKeyBlocked, "key rejected"):
                    scanner.load_supreme_values()


class PendingRecheckStateTests(IsolatedDataTestCase):
    def test_expired_pending_ids_are_reported_before_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pending.json"
            with patch("scanner.PENDING_FILE", path), patch("scanner.time.time", return_value=1000):
                scanner.save_pending_ids({"old-ad": 100.0})
            with (
                patch("scanner.PENDING_FILE", path),
                patch("scanner.time.time", return_value=1000 + scanner.PENDING_TTL_SECONDS + 1),
                patch("scanner.send_maintenance_alert") as alert,
            ):
                self.assertEqual(scanner.load_pending_ids(), {})
            alert.assert_called_once()
            self.assertIn("old-ad", alert.call_args.args[1])


    def test_pending_ids_round_trip_with_first_seen_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pending.json"
            pending = {"ad-one": 100.0, "ad-two": 200.0}
            with patch("scanner.PENDING_FILE", path), patch("scanner.time.time", return_value=200):
                scanner.save_pending_ids(pending)
                self.assertEqual(scanner.load_pending_ids(), pending)


class SeenAdStateTests(IsolatedDataTestCase):
    def test_seen_state_round_trips_and_corruption_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "seen_ads.json"
            with patch("scanner.SEEN_FILE", path):
                self.assertIsNone(scanner.load_seen_ads())
                scanner.save_seen_ads({"ad-one", "ad-two"})
                self.assertEqual(scanner.load_seen_ads(), {"ad-one", "ad-two"})
                path.write_text("{bad", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "refusing to replay old feed pages"):
                    scanner.load_seen_ads()


class MaintenanceAndUnmatchedNameTests(IsolatedDataTestCase):
    def test_cash_mode_ignores_expected_out_of_robase_items_but_keeps_real_identity_gaps(self):
        missing = [
            "Black (no exact ROBASE/RBLXValue weapon mapping)",
            "Bunnies (not a ROBASE weapon)",
            "Mystery Blade (RBLXValue identity mismatch)",
            "Knife C (quantity invalid)",
        ]
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=True),
            ["Mystery Blade", "Knife C"],
        )
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=False),
            ["Black", "Bunnies", "Mystery Blade", "Knife C"],
        )

    def test_unmatched_names_are_alerted_once_and_kept_for_recheck(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch("scanner.UNMATCHED_FILE", root / "unmatched.json"),
                patch("scanner.MAINTENANCE_FILE", root / "maintenance.json"),
                patch("scanner.send_telegram") as send,
            ):
                first = scanner.record_unmatched_names(["Mystery Blade", "Mystery Blade", "Odd Gun"])
                second = scanner.record_unmatched_names(["Mystery Blade", "Odd Gun"])
            self.assertEqual(set(first), {"Mystery Blade", "Odd Gun"})
            self.assertEqual(second, [])
            self.assertEqual(send.call_count, 1)
            saved = json.loads((root / "unmatched.json").read_text(encoding="utf-8"))
            self.assertEqual(set(saved), {"mystery blade", "odd gun"})

    def test_maintenance_alerts_are_throttled(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("scanner.MAINTENANCE_FILE", Path(directory) / "maintenance.json"),
                patch("scanner.send_telegram") as send,
                patch("scanner.time.time", return_value=1000),
            ):
                self.assertTrue(scanner.send_maintenance_alert("parser", "bad card", 3600))
                self.assertFalse(scanner.send_maintenance_alert("parser", "bad card", 3600))
            self.assertEqual(send.call_count, 1)


class SafeNameResolutionTests(IsolatedDataTestCase):
    def test_irregular_plural_is_not_auto_matched(self):
        values = {"knife": {"name": "Knife", "value": 100}}
        record, source, candidates = scanner.resolve_value_record("Knives", values)
        self.assertIsNone(record)
        self.assertEqual(source, "unmatched")
        self.assertEqual(candidates, [])

    def test_plural_lookalikes_are_not_auto_matched(self):
        values = {
            "knife": {"name": "Knife", "value": 100},
            "knif": {"name": "Knif", "value": 120},
        }
        record, source, candidates = scanner.resolve_value_record("Knives", values)
        self.assertIsNone(record)
        self.assertEqual(source, "unmatched")
        self.assertEqual(candidates, [])

    def test_reviewed_alias_maps_to_exact_supreme_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.json"
            path.write_text(json.dumps({"Snowcannon": "Snow Cannon"}), encoding="utf-8")
            with patch("scanner.ALIASES_FILE", path):
                aliases = scanner.load_aliases()
        values = {"snow cannon": {"name": "Snow Cannon", "value": 750}}
        record, source, _ = scanner.resolve_value_record("Snowcannon", values, aliases)
        self.assertEqual(record["value"], 750)
        self.assertEqual(source, "alias")

    def test_low_confidence_fuzzy_match_is_rejected(self):
        values = {"harvester": {"name": "Harvester", "value": 265}}
        record, source, _ = scanner.resolve_value_record("Harvaster", values)
        self.assertIsNone(record)
        self.assertEqual(source, "unmatched")


class StructuredQuantityCrossCheckTests(IsolatedDataTestCase):
    def test_rsc_quantity_two_conflicts_with_implicit_html_single(self):
        listing = {
            "receive_items": [{
                "name": "Snowcannon", "quantity": 1,
                "quantity_source": "implicit_single", "quantity_min": 1, "quantity_max": 1,
            }],
            "give_items": [{
                "name": "Spirit", "quantity": 1,
                "quantity_source": "implicit_single", "quantity_min": 1, "quantity_max": 1,
            }],
        }
        structured = {"id": "ad", "tradePostItems": [
            {"itemDetailsId": "snow", "displayName": "Snowcannon", "quantity": 2, "tradeRole": "OFFERED"},
            {"itemDetailsId": "spirit", "displayName": "Spirit", "quantity": 1, "tradeRole": "REQUESTED"},
        ]}
        scanner._apply_structured_quantities(listing, structured)
        item = listing["receive_items"][0]
        self.assertIsNone(item["quantity"])
        self.assertEqual(item["quantity_source"], "uncertain")
        self.assertEqual((item["quantity_min"], item["quantity_max"]), (1, 2))

    def test_rsc_and_explicit_html_quantity_match_as_structured(self):
        listing = {
            "receive_items": [{
                "name": "Snowcannon", "quantity": 2,
                "quantity_source": "explicit", "quantity_min": 2, "quantity_max": 2,
            }],
            "give_items": [{
                "name": "Spirit", "quantity": 1,
                "quantity_source": "implicit_single", "quantity_min": 1, "quantity_max": 1,
            }],
        }
        structured = {"id": "ad", "tradePostItems": [
            {"itemDetailsId": "snow", "displayName": "Snowcannon", "quantity": 2, "tradeRole": "OFFERED"},
            {"itemDetailsId": "spirit", "displayName": "Spirit", "quantity": 1, "tradeRole": "REQUESTED"},
        ]}
        scanner._apply_structured_quantities(listing, structured)
        self.assertEqual(listing["receive_items"][0]["quantity"], 2)
        self.assertEqual(listing["receive_items"][0]["quantity_source"], "structured")


class StructuredFirstPageRecoveryTests(IsolatedDataTestCase):
    def test_rsc_recovers_offer_when_html_card_parser_misses_it(self):
        post = {
            "id": "rsc-only-post",
            "user": {"robloxUserId": "321", "robloxUsername": "fixture", "robloxDisplayName": "Fixture"},
            "tradePostItems": [
                {"itemDetailsId": "b-id", "quantity": 2, "tradeRole": "OFFERED"},
                {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
            ],
            "requestedWildcards": [],
        }
        page = {"items": [post], "meta": {"cursor": None}}
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(set())
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["source_ad_id"], "rsc-only-post")
        self.assertEqual(listings[0]["receive_items"][0]["quantity"], 2)
        self.assertEqual(listings[0]["receive_items"][0]["quantity_source"], "structured")
        self.assertEqual(stats["html_parse_warning_count"], 1)
        self.assertTrue(listings[0]["html_card_parse_warning"])

    def test_html_rsc_quantity_disagreement_becomes_uncertain(self):
        api_listing = {
            "id": "id", "owner_url": "owner", "source_text": "api",
            "receive_items": [{
                "name": "Snowcannon", "quantity": 2, "quantity_source": "structured",
                "quantity_min": 2, "quantity_max": 2,
            }],
            "give_items": [{
                "name": "Spirit", "quantity": 1, "quantity_source": "structured",
                "quantity_min": 1, "quantity_max": 1,
            }],
        }
        html_listing = {
            "id": "html-id", "owner_url": "html-owner", "source_text": "html",
            "receive_items": [{
                "name": "Snowcannon", "quantity": 1, "quantity_source": "implicit_single",
                "listed_price": 750.0, "raw_excerpt": "Snowcannon 750.0",
            }],
            "give_items": [{
                "name": "Spirit", "quantity": 1, "quantity_source": "explicit",
                "listed_price": 540.0, "raw_excerpt": "Spirit x1",
            }],
        }
        merged = scanner._merge_html_quantity_diagnostics(api_listing, html_listing)
        self.assertEqual(merged["owner_url"], "html-owner")
        item = merged["receive_items"][0]
        self.assertIsNone(item["quantity"])
        self.assertEqual(item["quantity_source"], "uncertain")
        self.assertEqual((item["quantity_min"], item["quantity_max"]), (1, 2))
        self.assertEqual(item["listed_price"], 750.0)
        self.assertEqual(merged["id"], "html-id")


class CursorPaginationTests(IsolatedDataTestCase):
    @staticmethod
    def _first_page_html():
        page = {
            "items": [{
                "id": "first-post",
                "tradePostItems": [
                    {"itemDetailsId": "b-id", "quantity": 1, "tradeRole": "OFFERED"},
                    {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
                ],
                "requestedWildcards": [],
            }],
            "meta": {"cursor": "cursor-1"},
        }
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        return (
            '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
            '<article><div>Propose <img alt="Knife B"></div>'
            '<div>Recherche <img alt="Knife A"></div>'
            '<a href="/fr/trade-mm2?ad=first-post">Discussion</a>'
            '<a href="/fr/users/123">Owner</a></article>'
        )

    @staticmethod
    def _post(post_id):
        return {
            "id": post_id,
            "user": {
                "robloxUserId": "123",
                "robloxUsername": "fixture_user",
                "robloxDisplayName": "Fixture Owner",
            },
            "tradePostItems": [
                {"itemDetailsId": "b-id", "quantity": 2, "tradeRole": "OFFERED"},
                {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
            ],
            "requestedWildcards": [],
            "lastRefreshedAt": "2026-11-12T00:00:00Z",
        }

    def test_cursor_pages_are_scanned_until_first_seen_ad(self):
        responses = [
            {"items": [self._post("post-2"), self._post("post-3")], "meta": {"cursor": "cursor-2"}},
            {"items": [self._post("post-4")] + [self._post(f"seen-old-{i}") for i in range(25)], "meta": {"cursor": None}},
        ]
        with (
            patch("scanner.fetch_bloxswaps", return_value=self._first_page_html()),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=datetime.now(timezone.utc).timestamp() - 60),
            patch("scanner.bloxswaps_api_get_json", side_effect=responses) as api,
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all({"seen-old"} | {f"seen-old-{i}" for i in range(25)})
        self.assertEqual(api.call_count, 2)
        self.assertEqual([x["source_ad_id"] for x in listings], ["first-post", "post-2", "post-3", "post-4"])
        self.assertEqual(stats["pagination_pages"], 3)
        self.assertTrue(stats["pagination_complete"])
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertEqual(len([x for x in listings if x["source_ad_id"].startswith("seen-old-")]), 0)
        self.assertEqual(listings[1]["receive_items"][0]["quantity_source"], "structured")
        self.assertEqual(listings[1]["receive_items"][0]["quantity"], 2)
        self.assertEqual(listings[1]["owner_url"], "https://bloxswaps.com/fr/users/123")
        self.assertIn("ad=post-2", listings[1]["url"])

    def test_missing_success_checkpoint_does_not_stop_at_seen_streak(self):
        responses = [{
            "items": [self._post(f"seen-no-checkpoint-{i}") for i in range(25)]
                     + [self._post("new-after-seen-streak")],
            "meta": {"cursor": None},
        }]
        with (
            patch("scanner.fetch_bloxswaps", return_value=self._first_page_html()),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=None),
            patch("scanner.bloxswaps_api_get_json", side_effect=responses),
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(
                {"first-post"} | {f"seen-no-checkpoint-{i}" for i in range(25)}
            )
        self.assertIn("new-after-seen-streak", [item["source_ad_id"] for item in listings])
        self.assertFalse(stats["seen_boundary_reached"])
        self.assertTrue(stats["pagination_complete"])

    def test_backlog_rechecks_stop_after_bounded_lookahead_without_invalidating_new_feed(self):
        seen_posts = [self._post(f"seen-backlog-{i}") for i in range(25)]
        for post in seen_posts:
            post["lastRefreshedAt"] = "2020-01-01T00:00:00Z"
        initial_page = {"items": seen_posts, "meta": {"cursor": "cursor-1"}}
        responses = [
            {"items": [self._post("older-page-1")], "meta": {"cursor": "cursor-2"}},
            {"items": [self._post("older-page-2")], "meta": {"cursor": "cursor-3"}},
        ]
        with (
            patch("scanner.fetch_bloxswaps", return_value="<html></html>"),
            patch("scanner.parse_structured_initial_page", return_value=initial_page),
            patch("scanner.parse_page", return_value=([], {
                "addition_ids": [], "malformed_count": 0, "malformed_samples": [],
            })),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=2_000_000_000),
            patch("scanner.MAX_BACKLOG_RECHECK_PAGES", 2),
            patch("scanner.fetch_pending_posts_by_id", return_value=([], [])),
            patch("scanner.bloxswaps_api_get_json", side_effect=responses) as api,
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(
                {post["id"] for post in seen_posts}, {"pending-old"}
            )
        self.assertEqual(listings, [])
        self.assertEqual(api.call_count, 2)
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertTrue(stats["pagination_complete"])
        self.assertTrue(stats["backlog_page_limit_reached"])
        self.assertEqual(stats["backlog_pages_scanned"], 2)
        self.assertEqual(stats["pending_remaining_ids"], ["pending-old"])

    def test_pending_listing_is_found_after_an_already_seen_boundary(self):
        pending_post = self._post("pending-post")
        seen_posts = [self._post(f"seen-boundary-{i}") for i in range(25)]
        responses = [{
            "items": [pending_post] + seen_posts,
            "meta": {"cursor": None},
        }]
        with (
            patch("scanner.fetch_bloxswaps", return_value=self._first_page_html()),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=2_000_000_000),
            patch("scanner.fetch_pending_posts_by_id", return_value=([], [])),
            patch("scanner.bloxswaps_api_get_json", side_effect=responses),
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(
                {"first-post"} | {post["id"] for post in seen_posts}, {"pending-post"}
            )
        self.assertEqual([item["source_ad_id"] for item in listings], ["pending-post"])
        self.assertEqual(stats["pending_found_ids"], ["pending-post"])
        self.assertEqual(stats["pending_remaining_ids"], [])
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertTrue(stats["pagination_complete"])
        self.assertEqual(stats["pagination_pages"], 2)


    def test_missing_seen_state_seeds_current_page_without_replaying_history(self):
        with (
            patch("scanner.fetch_bloxswaps", return_value=self._first_page_html()),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"displayName": "Knife A"}, "b-id": {"displayName": "Knife B"}
            }),
            patch("scanner.bloxswaps_api_get_json", return_value={"items": [], "meta": {"cursor": None}}),
        ):
            listings, stats, seed_ids = scanner.fetch_bloxswaps_all(None)
        self.assertEqual(listings, [])
        self.assertTrue(stats["cold_start"])
        self.assertEqual(seed_ids, ["first-post"])


class CardScopedAjoutFilterTests(IsolatedDataTestCase):
    def test_ajout_marker_is_scoped_to_its_own_card_not_header_or_neighbor(self):
        html = """
        <header>Ajout guide and filters</header>
        <article>
          <div>Propose <img alt="Knife B"></div>
          <div>Recherche <img alt="Knife A"></div>
          <span>Ajouts</span>
          <a href="/fr/trade-mm2?ad=with-add">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        <article>
          <div>Propose <img alt="Knife D"></div>
          <div>Recherche <img alt="Knife C"></div>
          <a href="/fr/trade-mm2?ad=clean-card">Discussion</a>
          <a href="/fr/users/456">Owner</a>
        </article>
        """
        listings, stats = parse_page(html)
        self.assertEqual([item["source_ad_id"] for item in listings], ["clean-card"])
        self.assertEqual(stats["addition_count"], 1)
        self.assertEqual(stats["addition_ids"], ["with-add"])


class RequestedOffersExclusionTests(IsolatedDataTestCase):
    def test_structured_offer_wildcard_is_excluded_without_free_text_matching(self):
        post = {
            "id": "offers-wildcard-post",
            "tradePostItems": [
                {"displayName": "Snowcannon", "quantity": 1, "tradeRole": "OFFERED"},
                {"displayName": "Harvester", "quantity": 2, "tradeRole": "REQUESTED"},
            ],
            "requestedWildcards": ["OFFER"],
        }
        payload = json.dumps({"initialPage": {"items": [post], "meta": {"cursor": None}}}, separators=(",", ":"))
        html = (
            '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
            '<article><div>Propose <img alt="Snowcannon"></div>'
            '<div>Recherche <img alt="Harvester"></div>'
            '<a href="/fr/trade-mm2?ad=offers-wildcard-post">Discussion</a>'
            '<a href="/fr/users/123">Owner</a></article>'
        )
        listings, stats = parse_page(html)
        self.assertEqual(listings, [])
        self.assertEqual(stats["offers_excluded_count"], 1)
        self.assertEqual(stats["addition_count"], 0)

    def test_free_text_word_offres_does_not_exclude_concrete_trade(self):
        html = (
            '<article><div>Propose <img alt="Snowcannon"></div>'
            '<div>Recherche <img alt="Harvester"></div>'
            '<span>Offres are welcome in chat</span>'
            '<a href="/fr/users/123">Owner</a></article>'
        )
        listings, stats = parse_page(html)
        self.assertEqual(len(listings), 1)
        self.assertEqual(stats["offers_excluded_count"], 0)


class PreservedTradeCategoriesTests(IsolatedDataTestCase):
    def test_surclassements_and_declassements_wildcards_remain_trade_candidates(self):
        for wildcard in ("SURCLASSEMENTS", "DÉCLASSEMENTS"):
            with self.subTest(wildcard=wildcard):
                post = {
                    "id": "preserved-category-post",
                    "tradePostItems": [
                        {"displayName": "Snowcannon", "quantity": 1, "tradeRole": "OFFERED"},
                        {"displayName": "Harvester", "quantity": 2, "tradeRole": "REQUESTED"},
                    ],
                    "requestedWildcards": [wildcard],
                }
                payload = json.dumps(
                    {"initialPage": {"items": [post], "meta": {"cursor": None}}},
                    separators=(",", ":"),
                )
                html = (
                    '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
                    '<article><div>Propose <img alt="Snowcannon"></div>'
                    '<div>Recherche <img alt="Harvester"></div>'
                    '<a href="/fr/trade-mm2?ad=preserved-category-post">Discussion</a>'
                    '<a href="/fr/users/123">Owner</a></article>'
                )
                listings, stats = parse_page(html)
                self.assertEqual(len(listings), 1)
                self.assertEqual(stats["offers_excluded_count"], 0)
                self.assertEqual(stats["addition_count"], 0)

    def test_surclassements_and_declassements_card_labels_do_not_hide_trades(self):
        html = (
            '<article><div>Propose <img alt="Snowcannon"></div>'
            '<div>Recherche <img alt="Harvester"></div>'
            '<span>Surclassements</span><span>Déclassements</span>'
            '<a href="/fr/users/123">Owner</a></article>'
        )
        listings, stats = parse_page(html)
        self.assertEqual(len(listings), 1)
        self.assertEqual(stats["offers_excluded_count"], 0)
        self.assertEqual(stats["addition_count"], 0)


class LiveBloxSwapsFixtureTests(IsolatedDataTestCase):
    def test_redacted_real_bloxswaps_card_matches_rsc_quantities(self):
        fixture = Path(__file__).parent / "fixtures" / "bloxswaps-live-sample.html"
        html = fixture.read_text(encoding="utf-8")
        listings, stats = parse_page(html, {
            "136e4b17-a761-4c2e-aa17-cb5ef7153148": {"displayName": "Emberbow"},
            "cmazobvc2001enu708o9j9vtg": {"displayName": "Harvester"},
            "cmazobw1m00linu70am6x8ca3": {"displayName": "Icepiercer"},
        })
        self.assertEqual(len(listings), 1)
        self.assertEqual(stats["structured_matched_count"], 1)
        listing = listings[0]
        self.assertTrue(listing["source_ad_id"])
        self.assertEqual(listing["structured_trade_post_id"], listing["source_ad_id"])
        all_items = listing["receive_items"] + listing["give_items"]
        for item in all_items:
            self.assertEqual(item["quantity_source"], "structured")
            self.assertGreaterEqual(item["quantity"], 1)
            self.assertLessEqual(item["quantity"], 100)
        self.assertTrue(any(item["quantity"] > 1 for item in all_items))
        self.assertTrue(any(item.get("listed_price") is not None for item in all_items))
        self.assertTrue(any(re.search(r"\d+\.\d{1,2}", item.get("raw_excerpt", "")) for item in all_items))


class StructuredApiQuantitySafetyTests(IsolatedDataTestCase):
    def test_api_listing_preserves_repeated_same_weapon_rows_and_exact_quantities(self):
        post = {
            "id": "duplicate-stack-post",
            "user": {"robloxUserId": "123", "robloxUsername": "trader", "robloxDisplayName": "Trader"},
            "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
            "tradePostItems": [
                {"itemDetailsId": "harvester-id", "quantity": 2, "tradeRole": "OFFERED"},
                {"itemDetailsId": "harvester-id", "quantity": 3, "tradeRole": "OFFERED"},
                {"itemDetailsId": "spirit-id", "quantity": 1, "tradeRole": "REQUESTED"},
            ],
            "requestedWildcards": [],
        }
        item_map = {
            "harvester-id": {"displayName": "Harvester", "slug": "harvester", "rarity": "ANCIENT", "type": "Knife", "chroma": False},
            "spirit-id": {"displayName": "Spirit", "slug": "spirit", "rarity": "GODLY", "type": "Knife", "chroma": False},
        }
        listing = scanner._api_trade_post_to_listing(post, item_map)
        self.assertEqual(
            [(item["name"], item["quantity"]) for item in listing["receive_items"]],
            [("Harvester", 2), ("Harvester", 3)],
        )
        self.assertEqual(
            sum(item["quantity"] for item in listing["receive_items"]),
            5,
        )

    def test_api_listing_rejects_fractional_boolean_and_malformed_quantities(self):
        bad_values = [1.7, True, "2.5", 0, -1, 10000, None]
        for value in bad_values:
            with self.subTest(value=value):
                post = {
                    "id": "bad-quantity-post",
                    "user": {"robloxUserId": "123", "robloxUsername": "trader", "robloxDisplayName": "Trader"},
                    "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
                    "tradePostItems": [
                        {"itemDetailsId": "harvester-id", "quantity": value, "tradeRole": "OFFERED"},
                        {"itemDetailsId": "spirit-id", "quantity": 1, "tradeRole": "REQUESTED"},
                    ],
                    "requestedWildcards": [],
                }
                item_map = {
                    "harvester-id": {"displayName": "Harvester", "slug": "harvester", "rarity": "ANCIENT", "type": "Knife", "chroma": False},
                    "spirit-id": {"displayName": "Spirit", "slug": "spirit", "rarity": "GODLY", "type": "Knife", "chroma": False},
                }
                listing = scanner._api_trade_post_to_listing(post, item_map)
                item = listing["receive_items"][0]
                self.assertIsNone(item["quantity"])
                self.assertEqual(item["quantity_source"], "uncertain")
                self.assertIsNone(item["quantity_max"])


class SingleSidedApiPostTests(IsolatedDataTestCase):
    def test_single_sided_api_posts_are_excluded_without_unparsed_retry(self):
        post = {
            "id": "single-sided-post",
            "user": {"robloxUserId": "123", "robloxUsername": "trader", "robloxDisplayName": "Trader"},
            "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
            "tradePostItems": [
                {"itemDetailsId": "offered-id", "quantity": 1, "tradeRole": "OFFERED"},
            ],
            "requestedWildcards": ["OFFER"],
        }
        page = {"items": [post], "meta": {"cursor": None}}
        item_map = {
            "offered-id": {
                "displayName": "Harvester", "slug": "harvester",
                "rarity": "ANCIENT", "type": "Knife", "chroma": False,
            }
        }
        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "true"}),
            patch("scanner.bloxswaps_api_get_json", return_value=page),
            patch("scanner.fetch_bloxswaps_items_map", return_value=item_map),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(set())
        self.assertEqual(listings, [])
        self.assertEqual(discovered, ["single-sided-post"])
        self.assertEqual(stats["single_sided_count"], 1)
        self.assertEqual(stats["single_sided_ids"], ["single-sided-post"])
        self.assertEqual(stats["unparsed_ad_ids"], [])
        self.assertEqual(stats["malformed_count"], 0)


    def test_single_sided_posts_are_not_marked_unparsed_in_rsc_api_mode(self):
        post = {
            "id": "single-sided-rsc-post",
            "user": {"robloxUserId": "123", "robloxUsername": "trader", "robloxDisplayName": "Trader"},
            "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
            "tradePostItems": [
                {"itemDetailsId": "offered-id", "quantity": 1, "tradeRole": "OFFERED"},
            ],
            "requestedWildcards": ["OFFER"],
        }
        page = {"items": [post], "meta": {"cursor": None}}
        payload = json.dumps({"initialPage": page}, ensure_ascii=False, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload, ensure_ascii=False) + ']);</script>'
        item_map = {
            "offered-id": {
                "displayName": "Harvester", "slug": "harvester",
                "rarity": "ANCIENT", "type": "Knife", "chroma": False,
            }
        }
        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "false"}),
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value=item_map),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(set())
        self.assertEqual(listings, [])
        self.assertEqual(discovered, ["single-sided-rsc-post"])
        self.assertEqual(stats["single_sided_count"], 1)
        self.assertEqual(stats["single_sided_ids"], ["single-sided-rsc-post"])
        self.assertEqual(stats["unparsed_ad_ids"], [])
        self.assertEqual(stats["malformed_count"], 0)


class PendingDirectLookupTests(IsolatedDataTestCase):
    @staticmethod
    def _post(post_id, roles):
        rows = []
        for role, name in roles:
            rows.append({
                "displayName": name,
                "quantity": 1,
                "tradeRole": role,
            })
        return {
            "id": post_id,
            "user": {
                "robloxUserId": "123",
                "robloxUsername": "trader",
                "robloxDisplayName": "Trader",
            },
            "lastRefreshedAt": datetime.now(timezone.utc).isoformat(),
            "tradePostItems": rows,
            "requestedWildcards": [],
        }

    def test_direct_lookup_returns_active_posts_and_separates_authoritative_404s(self):
        active = self._post("active-post", [("OFFERED", "Harvester"), ("REQUESTED", "Cane")])

        def lookup(path, params=None):
            if path == "/trade-posts/active-post":
                return active
            if path == "/trade-posts/gone-post":
                raise RuntimeError("BloxSwaps API: HTTP 404: Not Found")
            raise AssertionError(path)

        with patch("scanner.bloxswaps_api_get_json", side_effect=lookup):
            posts, missing = scanner.fetch_pending_posts_by_id(["gone-post", "active-post"])
        self.assertEqual([post["id"] for post in posts], ["active-post"])
        self.assertEqual(missing, ["gone-post"])

    def test_direct_lookup_keeps_pending_batch_on_non_404_errors(self):
        with patch(
            "scanner.bloxswaps_api_get_json",
            side_effect=RuntimeError("BloxSwaps API: HTTP 429: rate limited"),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                scanner.fetch_pending_posts_by_id(["pending-post"])

    def test_direct_lookup_preserves_mismatched_ids_for_cursor_fallback(self):
        with patch(
            "scanner.bloxswaps_api_get_json",
            return_value={"id": "different-post"},
        ):
            posts, missing = scanner.fetch_pending_posts_by_id(["pending-post"])
        self.assertEqual(posts, [])
        self.assertEqual(missing, [])

    def test_fetch_bloxswaps_all_resolves_single_sided_and_missing_pending_posts_directly(self):
        single = self._post("single-post", [("OFFERED", "Harvester")])
        trade = self._post("trade-post", [("OFFERED", "Harvester"), ("REQUESTED", "Cane")])

        def lookup(path, params=None):
            if path == "/trade-posts":
                return {"items": [], "meta": {"cursor": None}}
            if path == "/trade-posts/gone-post":
                raise RuntimeError("BloxSwaps API: HTTP 404: Not Found")
            if path == "/trade-posts/single-post":
                return single
            if path == "/trade-posts/trade-post":
                return trade
            raise AssertionError(path)

        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "true"}),
            patch("scanner.bloxswaps_api_get_json", side_effect=lookup),
            patch("scanner.fetch_bloxswaps_items_map", return_value={}),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(
                set(), pending_ad_ids=["gone-post", "single-post", "trade-post"]
            )
        self.assertEqual([listing["source_ad_id"] for listing in listings], ["trade-post"])
        self.assertEqual(set(discovered), {"single-post", "trade-post"})
        self.assertEqual(stats["single_sided_ids"], ["single-post"])
        self.assertEqual(stats["pending_not_found_ids"], ["gone-post"])
        self.assertEqual(stats["pending_remaining_ids"], [])
        self.assertEqual(stats["unparsed_ad_ids"], [])


    def test_watched_posts_are_resolved_by_direct_id_before_one_bounded_overlap_page(self):
        seen_posts = [self._post(f"seen-watch-boundary-{i}", [("OFFERED", "Harvester"), ("REQUESTED", "Cane")]) for i in range(25)]
        initial = {"items": seen_posts, "meta": {"cursor": "cursor-after-boundary"}}
        watch_post = self._post("watch-post", [("OFFERED", "Harvester"), ("REQUESTED", "Cane")])

        def lookup(path, params=None):
            if path == "/trade-posts":
                return initial
            if path == "/trade-posts/watch-post":
                return watch_post
            raise AssertionError(f"unexpected cursor crawl or lookup: {path}")

        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "true"}),
            patch("scanner.bloxswaps_api_get_json", side_effect=lookup) as api,
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=2_000_000_000),
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(
                {post["id"] for post in seen_posts},
                watch_ad_ids=["watch-post"],
            )

        self.assertEqual([item["source_ad_id"] for item in listings], ["watch-post"])
        self.assertEqual(stats["watch_remaining_ids"], [])
        self.assertEqual(stats["watch_not_found_ids"], [])
        self.assertEqual(stats["backlog_pages_scanned"], 0)
        self.assertEqual(stats["boundary_lookahead_pages_scanned"], 1)
        self.assertEqual(api.call_count, 3)

    def test_unresolved_watch_id_is_rotated_without_historical_cursor_search(self):
        seen_posts = [self._post(f"seen-watch-unresolved-{i}", [("OFFERED", "Harvester"), ("REQUESTED", "Cane")]) for i in range(25)]
        initial = {"items": seen_posts, "meta": {"cursor": "cursor-after-boundary"}}

        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "true"}),
            patch("scanner.bloxswaps_api_get_json", return_value=initial) as api,
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner.fetch_pending_posts_by_id", return_value=([], [])),
            patch("scanner._last_successful_scan_timestamp", return_value=2_000_000_000),
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(
                {post["id"] for post in seen_posts},
                watch_ad_ids=["temporarily-unresolved"],
            )

        self.assertEqual(listings, [])
        self.assertEqual(stats["watch_remaining_ids"], ["temporarily-unresolved"])
        self.assertEqual(stats["backlog_pages_scanned"], 0)
        self.assertEqual(api.call_count, 1)


class StructuredQuantityTests(IsolatedDataTestCase):
    @staticmethod
    def _html_with_rsc(trade_items, wildcards=None, visible_badge=""):
        page = {
            "items": [{
                "id": "structured-ad-1",
                "tradePostItems": trade_items,
                "requestedWildcards": wildcards or [],
            }],
            "meta": {"cursor": None},
        }
        payload = json.dumps({"initialPage": page}, ensure_ascii=False, separators=(",", ":"))
        return (
            '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
            '<article><div>Propose <img alt="Knife B">' + visible_badge + '</div>'
            '<div>Recherche <img alt="Knife A"></div>'
            '<a href="/fr/trade-mm2?ad=structured-ad-1">Discussion</a>'
            '<a href="/fr/users/123">Owner</a></article>'
        )

    def test_rsc_quantity_disagreement_with_implicit_html_single_is_uncertain(self):
        html = self._html_with_rsc([
            {"itemDetailsId": "b-id", "quantity": 2, "tradeRole": "OFFERED"},
            {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
        ])
        listing = parse_page(html, {"b-id": {"displayName": "Knife B"}, "a-id": {"displayName": "Knife A"}})[0][0]
        self.assertIsNone(listing["receive_items"][0]["quantity"])
        self.assertEqual(listing["receive_items"][0]["quantity_source"], "uncertain")
        self.assertEqual(
            (listing["receive_items"][0]["quantity_min"], listing["receive_items"][0]["quantity_max"]),
            (1, 2),
        )
        self.assertEqual(listing["give_items"][0]["quantity"], 1)
        self.assertEqual(listing["give_items"][0]["quantity_source"], "structured")

    def test_rsc_and_explicit_html_quantity_disagreement_becomes_uncertain(self):
        html = self._html_with_rsc([
            {"itemDetailsId": "b-id", "quantity": 1, "tradeRole": "OFFERED"},
            {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
        ], visible_badge='<span>x2</span>')
        listing = parse_listings(html)[0]
        self.assertIsNone(listing["receive_items"][0]["quantity"])
        self.assertEqual(listing["receive_items"][0]["quantity_source"], "uncertain")

    def test_structured_add_wildcard_excludes_card_even_without_visible_ajout_text(self):
        html = self._html_with_rsc([
            {"itemDetailsId": "b-id", "quantity": 1, "tradeRole": "OFFERED"},
            {"itemDetailsId": "a-id", "quantity": 1, "tradeRole": "REQUESTED"},
        ], wildcards=["ADD"])
        listings, stats = parse_page(html)
        self.assertEqual(listings, [])
        self.assertEqual(stats["addition_count"], 1)


class QuantityIncidentReproductionTests(IsolatedDataTestCase):
    def test_explicit_quantity_regex_accepts_split_text_nodes(self):
        self.assertEqual(scanner._explicit_stack_quantities("Snowcannon 750.0 x 2"), [2])
        self.assertEqual(scanner._explicit_stack_quantities("Snowcannon 750.0 x" + chr(160) + "2"), [2])
        self.assertEqual(scanner._explicit_stack_quantities("Snowcannon 750.0 x٢"), [2])

    def test_split_x_and_digit_after_price_is_quantity_two(self):
        html = """
        <article>
          <div>Propose
            <div class="item-card">
              <img alt="Snowcannon">
              <span class="item-name">Snowcannon</span>
              <img alt="coin">
              <span class="price">750.0</span>
              <span class="badge-part-a">x</span><span class="badge-part-b">2</span>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
          <a href="/fr/trade-mm2?ad=split-x2">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        item = listing["receive_items"][0]
        self.assertIn("x 2", item["raw_excerpt"])
        self.assertEqual(item["quantity"], 2, repr(item))
        self.assertEqual(item["quantity_source"], "explicit")
        self.assertEqual(item["listed_price"], 750.0)

    def test_flat_shared_container_badge_never_leaks_to_opposite_side(self):
        html = """
        <article>
          <div class="flat-trade-card">
            <span>Propose</span>
            <img alt="Knife A">
            <span class="quantity-badge">x2</span>
            <span>Recherche</span>
            <img alt="Knife B">
          </div>
          <a href="/fr/trade-mm2?ad=flat-isolation">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(listing["receive_items"][0]["quantity"], 2)
        self.assertEqual(listing["give_items"][0]["quantity"], 1)
        self.assertEqual(listing["give_items"][0]["quantity_source"], "implicit_single")

    def test_unreadable_quantity_marker_is_uncertain_not_silently_one(self):
        html = """
        <article>
          <div>Propose
            <div class="item-card">
              <img alt="Harvester">
              <span class="quantity-badge">x?</span>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
        </article>
        """
        listing = parse_listings(html)[0]
        item = listing["receive_items"][0]
        self.assertIsNone(item["quantity"])
        self.assertEqual(item["quantity_source"], "uncertain")

    def test_decimal_price_is_diagnostic_only_and_single_is_explicitly_implicit(self):
        html = """
        <article>
          <div>Propose
            <div class="item-card">
              <img alt="Snowcannon">
              <span class="price">750.0</span>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
        </article>
        """
        listing = parse_listings(html)[0]
        item = listing["receive_items"][0]
        self.assertEqual(item["quantity"], 1)
        self.assertEqual(item["quantity_source"], "implicit_single")
        self.assertEqual(item["listed_price"], 750.0)

    def test_harvester_two_for_spirit_profit_is_ten_when_badge_is_split(self):
        html = """
        <article>
          <div>Propose <img alt="Spirit"></div>
          <div>Recherche
            <div class="item-card">
              <img alt="Harvester">
              <span class="quantity-prefix">x</span><span class="quantity-value">2</span>
            </div>
          </div>
        </article>
        """
        listing = parse_listings(html)[0]
        values = {
            "harvester": {"name": "Harvester", "value": 265},
            "spirit": {"name": "Spirit", "value": 540, "stability": "Stable"},
        }
        result, missing = scanner.evaluate_listing(listing, values)
        self.assertEqual(missing, [])
        self.assertEqual(result["give_total"], 530)
        self.assertEqual(result["receive_total"], 540)
        self.assertEqual(result["difference"], 10)


class StructuredHtmlConflictRegressionTests(IsolatedDataTestCase):
    def test_data_quantity_conflicting_with_visible_badge_is_uncertain_not_crash(self):
        html = """
        <article>
          <div>Propose
            <div class="item-card" data-quantity="2">
              <img alt="Snowcannon">
              <span class="quantity-badge">x3</span>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
          <a href="/fr/trade-mm2?ad=structured-html-conflict">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        item = listing["receive_items"][0]
        self.assertIsNone(item["quantity"])
        self.assertEqual(item["quantity_source"], "uncertain")
        self.assertEqual((item["quantity_min"], item["quantity_max"]), (2, 3))




class QuantityBadgeAttributeBoundaryTests(IsolatedDataTestCase):
    def _listing(self, badge):
        html = f"""
        <article>
          <div>Propose
            <div class="item-tile">
              <div class="weapon-image"><img alt="Snowcannon"></div>
              <div class="details">
                <span class="price">750.0</span>
                {badge}
              </div>
            </div>
          </div>
          <div>Recherche <img alt="Spirit"></div>
          <a href="/fr/trade-mm2?ad=badge-attribute">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        return parse_listings(html)[0]["receive_items"][0]

    def test_aria_label_on_badge_sibling_after_decimal_price_is_explicit(self):
        item = self._listing('<span class="stack-badge" aria-label="x2"></span>')
        self.assertEqual(item["quantity"], 2, repr(item))
        self.assertEqual(item["quantity_source"], "explicit")
        self.assertEqual(item["listed_price"], 750.0)

    def test_title_on_badge_sibling_after_decimal_price_is_explicit(self):
        item = self._listing('<span class="stack-badge" title="×2"></span>')
        self.assertEqual(item["quantity"], 2, repr(item))
        self.assertEqual(item["quantity_source"], "explicit")

    def test_data_quantity_on_badge_sibling_is_not_ignored(self):
        item = self._listing('<span class="stack-badge" data-quantity="2"></span>')
        self.assertEqual(item["quantity"], 2, repr(item))
        self.assertEqual(item["quantity_source"], "structured")

    def test_data_quantity_badge_does_not_leak_across_propose_recherche_boundary(self):
        html = """
        <article>
          <div class="flat-trade-card">
            <span>Propose</span><img alt="Knife A">
            <span class="stack-badge" data-quantity="2"></span>
            <span>Recherche</span><img alt="Knife B">
          </div>
          <a href="/fr/trade-mm2?ad=data-boundary">Discussion</a>
          <a href="/fr/users/123">Owner</a>
        </article>
        """
        listing = parse_listings(html)[0]
        self.assertEqual(listing["receive_items"][0]["quantity"], 2)
        self.assertEqual(listing["receive_items"][0]["quantity_source"], "structured")
        self.assertEqual(listing["give_items"][0]["quantity"], 1)
        self.assertEqual(listing["give_items"][0]["quantity_source"], "implicit_single")

    def test_nested_split_badge_after_price_with_comment_is_two_not_one(self):
        item = self._listing(
            '<span class="stack-badge"><b>x</b><!-- split --><i>2</i></span>'
        )
        self.assertEqual(item["quantity"], 2, repr(item))
        self.assertEqual(item["quantity_source"], "explicit")




class QuantityDomFuzzRegressionTests(IsolatedDataTestCase):
    def test_seeded_dom_layout_variants_keep_each_badge_with_its_own_weapon(self):
        import random
        rng = random.Random(20261112)
        wrappers = [
            ("<div class='item-wrap'>", "</div>"),
            ("<section class='tile'><div class='inner'>", "</div></section>"),
            ("<div><span class='content'>", "</span></div>"),
            ("<div class='relative'><div class='absolute'>", "</div></div>"),
        ]
        badge_variants = [
            '<span class="quantity-badge">x2</span>',
            '<span class="quantity-badge"><b>x</b><!-- split --><i>2</i></span>',
            '<span class="quantity-badge" title="×2"></span>',
            '<span class="quantity-badge" data-quantity="2"></span>',
        ]
        for case in range(80):
            open_a, close_a = rng.choice(wrappers)
            open_b, close_b = rng.choice(wrappers)
            badge_a = rng.choice(badge_variants)
            badge_b = rng.choice([
                "",
                '<span class="quantity-badge">x4</span>',
                '<span class="quantity-badge" aria-label="4x"></span>',
            ])
            before_a = rng.choice([True, False])
            before_b = rng.choice([True, False])
            tile_a = (
                (badge_a if before_a else "")
                + open_a + '<img alt="Knife A"><img alt="coin">'
                + '<span class="price">750.0</span>'
                + ("" if before_a else badge_a) + close_a
            )
            tile_b = (
                (badge_b if before_b else "")
                + open_b + '<img alt="Knife B">'
                + ("" if before_b else badge_b) + close_b
            )
            html = f"""
            <article>
              <div>Propose {tile_a}</div>
              <div>Recherche {tile_b}</div>
              <a href="/fr/trade-mm2?ad=fuzz-{case}">Discussion</a>
              <a href="/fr/users/123">Owner</a>
            </article>
            """
            with self.subTest(case=case, before_a=before_a, before_b=before_b):
                listing = parse_listings(html)[0]
                self.assertEqual(listing["receive_items"][0]["quantity"], 2)
                self.assertIn(
                    listing["receive_items"][0]["quantity_source"],
                    {"explicit", "structured"},
                )
                expected_b = 4 if badge_b else 1
                self.assertEqual(listing["give_items"][0]["quantity"], expected_b)
                self.assertEqual(
                    listing["give_items"][0]["quantity_source"],
                    "explicit" if badge_b and "data-quantity" not in badge_b else (
                        "structured" if badge_b else "implicit_single"
                    ),
                )
                self.assertEqual(listing["receive_items"][0]["listed_price"], 750.0)


class DuplicateBatchRegressionTests(IsolatedDataTestCase):
    def test_duplicate_rows_with_same_listing_id_are_collapsed(self):
        first = {"id": "stable-ad-1", "source_ad_id": "ad-1", "receive_items": [], "give_items": []}
        duplicate = dict(first)
        self.assertEqual(scanner.deduplicate_listings([first, duplicate]), [first])

    def test_ad_id_stays_stable_when_item_quantity_or_details_change(self):
        first_receive = [{"name": "Snowcannon", "quantity": 1, "quantity_source": "structured"}]
        second_receive = [{"name": "Snowcannon", "quantity": 2, "quantity_source": "structured"}]
        give = [{"name": "Spirit", "quantity": 1, "quantity_source": "structured"}]
        url = "https://bloxswaps.com/fr/trade-mm2?ad=stable-ad-123"
        owner = "https://bloxswaps.com/fr/users/123"
        first_id = scanner.stable_listing_id(owner, first_receive, give, url)
        second_id = scanner.stable_listing_id(owner, second_receive, give, url)
        self.assertEqual(first_id, second_id)


class SupremeETagCacheTests(IsolatedDataTestCase):
    def test_expired_cache_reuses_page_only_after_matching_etag_304(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            rows = [
                {"id": i, "slug": f"etag-item-{i}", "name": f"ETag Item {i}", "category": "godly", "type": "knife", "value_source_b": i + 1, "value_source_a": None, "stability": "Stable"}
                for i in range(100)
            ]
            cached_values = {
                scanner.normalize_name(row["name"]): {
                    "name": row["name"], "value": row["value_source_b"],
                    "secondary_value": None,
                    "variants": [{
                        "id": str(row["id"]), "slug": row["slug"], "name": row["name"],
                        "category": row["category"], "type": row["type"],
                        "value": row["value_source_b"], "value_min": row["value_source_b"],
                        "value_max": row["value_source_b"], "secondary_value": None, "stability": row["stability"],
                    }],
                }
                for row in rows
            }
            etag = '"supreme-page-v1"'
            path.write_text(json.dumps({
                "schema_version": 4,
                "fetched_at": 1,
                "values": cached_values,
                "pages": {"0": {"etag": etag, "total": 100, "items": rows}},
            }), encoding="utf-8")
            captured = {}

            def not_modified(request, timeout, label, **kwargs):
                captured["request"] = request
                self.assertTrue(kwargs.get("return_headers"))
                self.assertTrue(kwargs.get("allow_not_modified"))
                return None, {"ETag": etag}

            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.VALUES_TTL_SECONDS", 300),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.time.sleep"),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.request_with_retry", side_effect=not_modified),
            ):
                loaded = scanner.load_supreme_values()

            self.assertEqual(len(loaded), 100)
            self.assertEqual(
                captured["request"].get_header("If-none-match"), etag
            )

    def test_conditional_helper_reports_304_for_caller_cache_validation(self):
        with patch("scanner.RBLXVALUE_API_KEY", "test-key"), patch(
            "scanner.request_with_retry", return_value=(None, {"ETag": '"missing"'})
        ):
            payload, etag, not_modified = scanner.api_get_json_conditional(
                "/items", {"limit": 100, "offset": 0}, '"missing"'
            )
        self.assertIsNone(payload)
        self.assertEqual(etag, '"missing"')
        self.assertTrue(not_modified)


class AdditionalHardeningRegressionTests(IsolatedDataTestCase):
    def test_single_malformed_card_is_reportable(self):
        self.assertTrue(scanner.should_alert_malformed_cards(1))
        self.assertTrue(scanner.should_alert_malformed_cards(3))
        self.assertFalse(scanner.should_alert_malformed_cards(0))
        self.assertFalse(scanner.should_alert_malformed_cards(None))

    def test_initial_supreme_fetch_persists_server_etag(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "supreme.json"
            rows = [
                {"name": f"Initial ETag Item {i}", "value_source_b": i + 1, "value_source_a": None}
                for i in range(100)
            ]
            etag = '"supreme-initial-v1"'
            captured = {}

            def first_page(request, timeout, label, **kwargs):
                captured["request"] = request
                self.assertIsNone(request.get_header("If-none-match"))
                return json.dumps({"items": rows, "total": 100}).encode(), {"ETag": etag}

            with (
                patch("scanner.VALUES_FILE", path),
                patch("scanner.RBLXVALUE_API_KEY", "test-key"),
                patch("scanner.request_with_retry", side_effect=first_page),
                patch("scanner.time.sleep"),
            ):
                values = scanner.load_supreme_values()

            cache = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(values), 100)
            self.assertEqual(cache["pages"]["0"]["etag"], etag)
            self.assertEqual(len(cache["pages"]["0"]["items"]), 100)


class LegacyAlertStateMigrationTests(IsolatedDataTestCase):
    def test_old_quantity_sensitive_hash_is_recognized_as_already_alerted(self):
        receive = [{"name": "Snowcannon", "quantity": 1, "quantity_source": "structured"}]
        give = [{"name": "Spirit", "quantity": 1, "quantity_source": "structured"}]
        owner = "https://bloxswaps.com/fr/users/123"
        url = "https://bloxswaps.com/fr/trade-mm2?ad=legacy-migration-ad"
        legacy_id = scanner.legacy_stable_listing_id(owner, receive, give, url)
        stable_id = scanner.stable_listing_id(owner, receive, give, url)
        self.assertNotEqual(legacy_id, stable_id)
        listing = {"id": stable_id, "legacy_id": legacy_id}
        self.assertEqual(scanner.legacy_alert_state(listing, {legacy_id}, set()), "alerted")

    def test_old_uncertain_hash_is_quarantined_instead_of_resent(self):
        listing = {"id": "new-stable-id", "legacy_id": "old-quantity-hash"}
        self.assertEqual(
            scanner.legacy_alert_state(listing, set(), {"old-quantity-hash"}),
            "uncertain",
        )
        self.assertEqual(scanner.legacy_alert_state(listing, set(), set()), "")


if __name__ == "__main__":
    unittest.main()


class HardeningRegressionTests(IsolatedDataTestCase):
    def test_refreshed_seen_post_at_feed_head_does_not_hide_new_posts_below(self):
        refreshed = CursorPaginationTests._post("seen-refreshed")
        refreshed["lastRefreshedAt"] = datetime.now(timezone.utc).isoformat()
        refreshed["isPinned"] = True
        page = {
            "items": [refreshed],
            "meta": {"cursor": "cursor-after-refreshed"},
        }
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = (
            '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        )
        responses = [{
            "items": [
                CursorPaginationTests._post("new-below-1"),
                CursorPaginationTests._post("new-below-2"),
            ],
            "meta": {"cursor": None},
        }]
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=datetime.now(timezone.utc).timestamp() - 60),
            patch("scanner.bloxswaps_api_get_json", side_effect=responses) as api,
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all({"seen-refreshed"})
        self.assertEqual(api.call_count, 1)
        found_ids = [item["source_ad_id"] for item in listings]
        self.assertIn("seen-refreshed", found_ids)
        self.assertIn("new-below-1", found_ids)
        self.assertIn("new-below-2", found_ids)
        self.assertNotIn("seen-refreshed", stats.get("seen_ids_skipped", []))

    def test_html_rsc_merge_matches_by_item_id_not_list_position(self):
        api_listing = {
            "id": "api", "owner_url": "owner", "source_text": "api",
            "receive_items": [
                {"name": "Knife A", "structured_item_id": "a-id", "quantity": 2,
                 "quantity_source": "structured", "quantity_min": 2, "quantity_max": 2},
                {"name": "Knife B", "structured_item_id": "b-id", "quantity": 4,
                 "quantity_source": "structured", "quantity_min": 4, "quantity_max": 4},
            ],
            "give_items": [{"name": "Knife C", "structured_item_id": "c-id", "quantity": 1,
                            "quantity_source": "structured", "quantity_min": 1, "quantity_max": 1}],
        }
        html_listing = {
            "id": "html", "owner_url": "html-owner", "source_text": "html",
            "receive_items": [
                {"name": "Knife B", "structured_item_id": "b-id", "quantity": 4,
                 "quantity_source": "explicit", "listed_price": 4, "raw_excerpt": "B x4"},
                {"name": "Knife A", "structured_item_id": "a-id", "quantity": 2,
                 "quantity_source": "explicit", "listed_price": 2, "raw_excerpt": "A x2"},
            ],
            "give_items": [{"name": "Knife C", "structured_item_id": "c-id", "quantity": 1,
                            "quantity_source": "explicit", "listed_price": 1, "raw_excerpt": "C x1"}],
        }
        merged = scanner._merge_html_quantity_diagnostics(api_listing, html_listing)
        self.assertEqual(
            [(item["name"], item["quantity"], item["quantity_source"])
             for item in merged["receive_items"]],
            [("Knife A", 2, "structured"), ("Knife B", 4, "structured")],
        )

    def test_missing_rsc_data_fails_closed_without_loop_environment_flag(self):
        html = "<html><body><article>Propose <img alt='Knife B'> Recherche <img alt='Knife A'></article></body></html>"
        with patch.dict(os.environ, {}, clear=True), patch(
            "scanner.fetch_bloxswaps", return_value=html
        ):
            with self.assertRaisesRegex(RuntimeError, "RSC"):
                scanner.fetch_bloxswaps_all(set())


class WatchWindowRegressionTests(IsolatedDataTestCase):
    def test_watch_rechecks_select_oldest_entries_and_exclude_private_discord_ids(self):
        state = {
            "newer": {"updated_at": 30},
            "oldest": {"updated_at": 10},
            "middle": {"updated_at": 20},
            "discord:private-message": {"updated_at": 1},
        }
        self.assertEqual(scanner.select_watch_recheck_ids(state, 2), ["oldest", "middle"])
        self.assertEqual(scanner.select_watch_recheck_ids(state, 0), [])
    def _listing(self, receive_quantity=1):
        return {
            "source_ad_id": "watch-ad",
            "receive_items": [{"name": "Knife A", "quantity": receive_quantity,
                               "quantity_min": receive_quantity, "quantity_max": receive_quantity,
                               "quantity_source": "structured"}],
            "give_items": [{"name": "Knife B", "quantity": 1, "quantity_min": 1,
                            "quantity_max": 1, "quantity_source": "structured"}],
        }

    def test_supreme_value_change_changes_watch_fingerprint(self):
        listing = self._listing()
        values_a = {
            "knife a": {"name": "Knife A", "value": 100},
            "knife b": {"name": "Knife B", "value": 110},
        }
        values_b = {
            "knife a": {"name": "Knife A", "value": 150},
            "knife b": {"name": "Knife B", "value": 110},
        }
        first = scanner.listing_watch_fingerprints(listing, values_a)
        second = scanner.listing_watch_fingerprints(listing, values_b)
        self.assertEqual(first[0], second[0])
        self.assertNotEqual(first[1], second[1])

    def test_bloxswaps_tradability_change_changes_cash_watch_fingerprint(self):
        listing = self._listing()
        for item in listing["give_items"] + listing["receive_items"]:
            item["catalog_slug"] = item["name"].casefold().replace(" ", "-")
            item["catalog_type"] = "knife"
            item["catalog_rarity"] = "godly"
            item["catalog_chroma"] = False
        rows = {
            "knife-a": {"robase_slug": "knife-a", "price_display": "$10.00", "status": "verified"},
            "knife-b": {"robase_slug": "knife-b", "price_display": "$12.00", "status": "verified"},
        }
        mapping = {
            slug: {
                "robase_slug": slug, "bloxswaps_type": "knife",
                "bloxswaps_rarity": "godly", "bloxswaps_chroma": False,
                "bloxswaps_tradable": True,
            }
            for slug in rows
        }
        first = scanner.listing_watch_fingerprints(
            listing, {}, cash_catalog={"items_by_slug": rows, "bloxswaps_exact_map": mapping}
        )
        mapping["knife-a"]["bloxswaps_tradable"] = False
        second = scanner.listing_watch_fingerprints(
            listing, {}, cash_catalog={"items_by_slug": rows, "bloxswaps_exact_map": mapping}
        )
        self.assertNotEqual(first[1], second[1])

    def test_owner_quantity_edit_changes_watch_fingerprint(self):
        first = scanner.listing_watch_fingerprints(self._listing(1), {})
        second = scanner.listing_watch_fingerprints(self._listing(3), {})
        self.assertNotEqual(first[0], second[0])

    def test_watch_state_round_trips_and_expires_after_24_hours(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch.json"
            with patch("scanner.WATCH_FILE", path), patch("scanner.time.time", return_value=1000):
                state = {"watch-ad": {"content_hash": "c", "values_hash": "v",
                                      "created_at": 1000, "updated_at": 1000}}
                scanner.save_watch_state(state)
                self.assertEqual(scanner.load_watch_state(), state)
            with patch("scanner.WATCH_FILE", path), patch("scanner.time.time", return_value=1000 + 24 * 3600 + 1):
                self.assertEqual(scanner.load_watch_state(), {})



    def test_cash_source_migration_does_not_replay_unchanged_alerts(self):
        legacy = {"content_hash": "same", "values_hash": "old-supreme-hash"}
        self.assertFalse(scanner.watch_variant_changed(
            legacy, "same", "new-robase-only-hash", cash_filter=True
        ))
        self.assertTrue(scanner.watch_variant_changed(
            legacy, "edited-content", "new-robase-only-hash", cash_filter=True
        ))
        migrated = dict(legacy, cash_source_version=2)
        self.assertTrue(scanner.watch_variant_changed(
            migrated, "same", "changed-robase-price", cash_filter=True
        ))

class CatalogueRefreshRegressionTests(IsolatedDataTestCase):
    def test_unknown_item_catalogue_refresh_bypasses_hour_ttl_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "items.json"
            with (
                patch("scanner.BLOXSWAPS_ITEMS_FILE", path),
                patch("scanner._LAST_ITEMS_FORCE_REFRESH_AT", 0),
                patch("scanner.time.time", return_value=1000),
                patch("scanner.bloxswaps_api_get_json", return_value=[
                    {"id": "old", "displayName": "Old Item"}
                ]) as api,
            ):
                first = scanner.fetch_bloxswaps_items_map()
                with patch("scanner.time.time", return_value=1001), patch(
                    "scanner.bloxswaps_api_get_json",
                    return_value=[
                        {"id": "old", "displayName": "Old Item"},
                        {"id": "new", "displayName": "New Item"},
                    ],
                ):
                    refreshed = scanner.fetch_bloxswaps_items_map(force_refresh=True)
                self.assertIn("old", first)
                self.assertIn("new", refreshed)
                # Repeated unknown IDs during the same scan must not trigger
                # another expensive catalogue download inside the cooldown.
                api.reset_mock()
                with patch("scanner.time.time", return_value=1050):
                    cached = scanner.fetch_bloxswaps_items_map(force_refresh=True)
                self.assertEqual(cached, refreshed)
                api.assert_not_called()


    def test_shared_catalogue_refresh_replaces_stale_item_map(self):
        post = {"tradePostItems": [{"itemDetailsId": "new-id"}]}
        refreshed = {"new-id": {"id": "new-id", "displayName": "New Item"}}
        with (
            patch("scanner.fetch_bloxswaps_items_map", return_value=refreshed) as fetch,
            patch("scanner.send_maintenance_alert") as alert,
        ):
            result = scanner._refresh_item_catalogue_for_post(post, {})
        self.assertEqual(result, refreshed)
        fetch.assert_called_once_with(force_refresh=True)
        alert.assert_not_called()

    def test_shared_catalogue_refresh_reports_ids_still_missing(self):
        post = {"tradePostItems": [{"itemDetailsId": "unknown-id"}]}
        with (
            patch("scanner.fetch_bloxswaps_items_map", return_value={}),
            patch("scanner.send_maintenance_alert") as alert,
        ):
            result = scanner._refresh_item_catalogue_for_post(post, {})
        self.assertEqual(result, {})
        alert.assert_called_once()
        self.assertIn("unknown-id", alert.call_args.args[1])

    def test_shared_catalogue_refresh_reports_refresh_failure_without_guessing(self):
        post = {"tradePostItems": [{"itemDetailsId": "unknown-id"}]}
        with (
            patch("scanner.fetch_bloxswaps_items_map", side_effect=RuntimeError("offline")),
            patch("scanner.send_maintenance_alert") as alert,
        ):
            result = scanner._refresh_item_catalogue_for_post(post, {})
        self.assertEqual(result, {})
        alert.assert_called_once()
        self.assertEqual(alert.call_args.args[0], "unknown-item-id-catalogue-refresh-failed")


class ColdStartRecentOfferTests(IsolatedDataTestCase):
    def test_cold_start_falls_back_when_preferred_feed_timestamp_is_malformed(self):
        created_at = datetime.now(timezone.utc).isoformat()
        first = CursorPaginationTests._post("fallback-created-at")
        first["lastRefreshedAt"] = "not-a-timestamp"
        first["createdAt"] = created_at
        second = CursorPaginationTests._post("fallback-created_at")
        second["lastRefreshedAt"] = "not-a-timestamp"
        second["createdAt"] = "also-not-a-timestamp"
        second["created_at"] = created_at
        page = {"items": [first, second], "meta": {"cursor": None}}
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(None)
        self.assertTrue(stats["cold_start"])
        self.assertEqual(
            {item["source_ad_id"] for item in listings},
            {"fallback-created-at", "fallback-created_at"},
        )
        self.assertEqual(set(discovered), {"fallback-created-at", "fallback-created_at"})

    def test_cold_start_evaluates_recently_refreshed_post(self):
        post = CursorPaginationTests._post("recent-cold-post")
        post["lastRefreshedAt"] = datetime.now(timezone.utc).isoformat()
        page = {"items": [post], "meta": {"cursor": None}}
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"id": "a-id", "displayName": "Knife A"},
                "b-id": {"id": "b-id", "displayName": "Knife B"},
            }),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(None)
        self.assertTrue(stats["cold_start"])
        self.assertEqual([item["source_ad_id"] for item in listings], ["recent-cold-post"])
        self.assertEqual(discovered, ["recent-cold-post"])


class MaintenanceDefaultModeTests(IsolatedDataTestCase):
    def test_maintenance_paths_have_no_loop_environment_gate(self):
        import inspect
        self.assertNotIn("MM2_SCAN_LOOP", inspect.getsource(scanner.fetch_bloxswaps_all))
        self.assertNotIn("MM2_SCAN_LOOP", inspect.getsource(scanner.scan_once))

    def test_default_maintenance_alerts_send_with_cooldown(self):
        with tempfile.TemporaryDirectory() as directory:
            state_file = Path(directory) / "maintenance.json"
            with patch("scanner.MAINTENANCE_FILE", state_file), \
                 patch("scanner.BOT_TOKEN", "test-token"), \
                 patch("scanner.CHAT_ID", "123"), \
                 patch("scanner.send_telegram") as send:
                keys = [
                    "malformed-feed-cards", "pagination-incomplete",
                    "pending-ads-not-found", "unmatched:test",
                    "telegram-quarantine-expired", "rsc-data-missing",
                ]
                for key in keys:
                    self.assertTrue(scanner.send_maintenance_alert(key, "test notice", cooldown_seconds=3600))
                self.assertFalse(scanner.send_maintenance_alert(keys[0], "duplicate notice", cooldown_seconds=3600))
            self.assertEqual(send.call_count, len(keys))


class PaginationFailureSafetyTests(IsolatedDataTestCase):
    def test_api_failure_does_not_mark_unscanned_posts_seen(self):
        post = CursorPaginationTests._post("first-unseen-post")
        page = {"items": [post], "meta": {"cursor": "cursor-more"}}
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"displayName": "Knife A"}, "b-id": {"displayName": "Knife B"}
            }),
            patch("scanner.bloxswaps_api_get_json", side_effect=RuntimeError("API pagination failed")),
            patch("scanner.save_seen_ads") as save_seen,
        ):
            with self.assertRaisesRegex(RuntimeError, "API pagination failed"):
                scanner.fetch_bloxswaps_all(set())
        save_seen.assert_not_called()


class WatchValueReevaluationTests(IsolatedDataTestCase):
    def test_watched_unprofitable_offer_becomes_profitable_after_supreme_value_change(self):
        listing = {
            "id": "stable-ad-id", "source_ad_id": "same-ad",
            "give_items": [{"name": "Knife A", "catalog_slug": "knife-a", "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": False, "quantity": 1, "quantity_source": "structured", "quantity_min": 1, "quantity_max": 1}],
            "receive_items": [{"name": "Knife B", "catalog_slug": "knife-b", "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": False, "quantity": 1, "quantity_source": "structured", "quantity_min": 1, "quantity_max": 1}],
        }
        values_before = {
            "knife a": {"name": "Knife A", "slug": "knife-a", "value": 20, "value_source_b": 20, "stability": "Stable", "category": "Godly", "type": "Knife", "chroma": False},
            "knife b": {"name": "Knife B", "slug": "knife-b", "value": 10, "value_source_b": 10, "stability": "Stable", "category": "Godly", "type": "Knife", "chroma": False},
        }
        values_after = {
            "knife a": dict(values_before["knife a"]),
            "knife b": dict(values_before["knife b"], value=30, value_source_b=30),
        }
        before, _ = scanner.evaluate_listing(listing, values_before)
        self.assertFalse(scanner.qualifies(before))
        with tempfile.TemporaryDirectory() as directory, patch(
            "scanner.WATCH_FILE", Path(directory) / "watch.json"
        ):
            state = {}
            scanner.update_watch_entry(state, listing, values_before)
            after, _ = scanner.evaluate_listing(listing, values_after)
            self.assertTrue(scanner.qualifies(after))
            self.assertTrue(scanner.update_watch_entry(state, listing, values_after))


class PollingLoopTests(IsolatedDataTestCase):
    def test_loop_runs_a_scan_and_returns_before_job_timeout(self):
        with patch("scanner.scan_once") as scan:
            result = scanner.run_scan_loop(duration_seconds=1, interval_seconds=30)
        scan.assert_called_once()
        self.assertEqual(result["cycles"], 1)
        self.assertEqual(result["successful_cycles"], 1)

    def test_cycle_start_uses_adaptive_headroom_after_slow_cycles(self):
        # Long sessions use a 60–90s baseline; slow cycles expand the reserve.
        self.assertTrue(scanner.should_start_scan_cycle(90, 780))
        self.assertFalse(scanner.should_start_scan_cycle(89.9, 780))
        self.assertFalse(scanner.should_start_scan_cycle(169.9, 780, 80))
        self.assertTrue(scanner.should_start_scan_cycle(170, 780, 80))
        self.assertFalse(scanner.should_start_scan_cycle(4.7, 780, 80))
        self.assertTrue(scanner.should_start_scan_cycle(0.5, 1))


class AliasSuggestionToolTests(IsolatedDataTestCase):
    def test_suggestions_only_target_unique_numeric_supreme_records(self):
        from tools.suggest_aliases import build_suggestions
        report = build_suggestions(
            {"1": {"displayName": "Harvaster"}},
            {
                "harvester": {
                    "name": "Harvester", "value": None,
                    "variants": [{"name": "Harvester", "value": None}],
                },
                "harvest": {
                    "name": "Harvest", "value": 100,
                    "variants": [{"name": "Harvest", "value": 100}],
                },
            },
        )
        self.assertEqual(len(report), 1)
        candidates = report[0].get("candidates", [])
        candidate_names = [row["name"] for row in candidates]
        if report[0].get("candidate"):
            candidate_names.append(report[0]["candidate"])
        self.assertNotIn("Harvester", candidate_names)

    def test_alias_approval_rejects_non_numeric_supreme_targets(self):
        from tools.suggest_aliases import apply_reviewed_aliases
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "unique numeric"):
                apply_reviewed_aliases(
                    {"Snowcannon": "Snow Cannon"},
                    {"snow-id": {"displayName": "Snowcannon"}},
                    {"snow cannon": {
                        "name": "Snow Cannon", "value": None,
                        "variants": [{"name": "Snow Cannon", "value": None}],
                    }},
                    Path(directory) / "aliases.json",
                )

    def test_ambiguous_candidates_are_suggestions_only(self):
        from tools.suggest_aliases import build_suggestions
        report = build_suggestions(
            {"1": {"displayName": "Harvaster"}},
            {"harvester": {"name": "Harvester", "value": 265},
             "harvest": {"name": "Harvest", "value": 100}},
        )
        self.assertEqual(report[0]["status"], "ambiguous_manual_review")

    def test_only_explicitly_approved_exact_catalogue_alias_is_written(self):
        from tools.suggest_aliases import apply_reviewed_aliases
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.json"
            count = apply_reviewed_aliases(
                {"Snowcannon": "Snow Cannon"},
                {"snow-id": {"displayName": "Snowcannon"}},
                {"snow cannon": {"name": "Snow Cannon", "value": 750}},
                path,
            )
            self.assertEqual(count, 1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"snowcannon": "Snow Cannon"})
            with self.assertRaisesRegex(ValueError, "exact name"):
                apply_reviewed_aliases(
                    {"Snow Cannon?": "Snow Cannon"},
                    {"snow-id": {"displayName": "Snowcannon"}},
                    {"snow cannon": {"name": "Snow Cannon", "value": 750}},
                    path,
                )


class WorkflowSecurityTests(IsolatedDataTestCase):
    def test_scan_and_state_jobs_have_separate_permissions_and_no_legacy_cache(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        scheduler = (Path(__file__).resolve().parents[1] / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        scan_job, state_job = workflow.split("  persist-state:", 1)
        self.assertIn('cron: "3-59/10 * * * *"', scheduler)
        self.assertIn("uses: ./.github/workflows/scan.yml", scheduler)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn('MM2_SCAN_DURATION_SECONDS: "540"', scan_job)
        self.assertIn("timeout-minutes: 20", scan_job)
        self.assertGreater(20 * 60, 540 + 5 * 60)
        self.assertNotIn("Test parser and value calculations", scan_job)
        self.assertIn("git checkout --orphan state-new", state_job)
        self.assertIn("git push --force origin state-new:state", state_job)
        self.assertIn("git archive origin/state data | tar --exclude='data/cash_prices.csv' -x", scan_job)
        self.assertIn("rm -f state-bundle/data/discord_messages.json", scan_job)
        self.assertNotIn("DISCORD_MANUAL_MESSAGES_JSON", scan_job)
        self.assertNotIn("discord_collector.py", scan_job)
        self.assertIn('BLOXSWAPS_API_ONLY: "true"', scan_job)
        self.assertNotIn("[state-audit] supreme_cache_present=true", scan_job)
        self.assertIn("rm -f state-bundle/data/supreme_values.json", scan_job)
        self.assertIn("[state-persist-audit] absent=", state_job)
        self.assertIn("data/rblxvalue_key_health.json", state_job)
        safety_download = state_job.split("      - name: Download API safety ledger", 1)[1].split("      - name:", 1)[0]
        self.assertIn("if: needs.scan.result != 'success'", safety_download)
        self.assertIn("data/market_history.sqlite3", state_job)
        self.assertNotIn("RBLXVALUE_DAILY_REQUEST_LIMIT", scan_job)
        self.assertIn("No scanner data files found", state_job)
        self.assertIn('MM2_SCAN_INTERVAL_SECONDS: "30"', scan_job)
        self.assertIn('MAX_ALERTS_PER_RUN: "0"', scan_job)
        self.assertIn('MAX_ALERTS_PER_SESSION: "0"', scan_job)
        self.assertIn('MAX_FEED_PAGES: "1000"', scan_job)
        self.assertIn('ALERT_DELAY_SECONDS: "3.2"', scan_job)
        job_defaults = scan_job.split("    steps:", 1)[0]
        self.assertNotIn("MM2_SCAN_DURATION_SECONDS", job_defaults)
        self.assertNotIn("MM2_SCAN_INTERVAL_SECONDS", job_defaults)
        self.assertIn("contents: read", scan_job)
        self.assertNotIn("contents: write", scan_job)
        self.assertIn("contents: write", state_job)
        self.assertNotIn("actions/cache/restore", workflow)

    def test_workflows_use_node24_compatible_action_releases(self):
        workflow_dir = Path(".github/workflows")
        sources = "\n".join(path.read_text(encoding="utf-8") for path in workflow_dir.glob("*.yml"))
        self.assertNotIn("actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683", sources)
        self.assertNotIn("actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065", sources)
        self.assertNotIn("actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02", sources)
        self.assertNotIn("actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093", sources)

    def test_all_external_actions_are_pinned_to_full_commit_shas(self):
        workflow_dir = Path(".github/workflows")
        for path in workflow_dir.glob("*.yml"):
            self.assertNotIn("11d5960a", path.read_text(encoding="utf-8"))
        for path in workflow_dir.glob("*.yml"):
            source = path.read_text(encoding="utf-8")
            for line in source.splitlines():
                if "uses:" not in line:
                    continue
                reference = line.split("uses:", 1)[1].split("#", 1)[0].strip()
                if reference.startswith("./.github/workflows/"):
                    local_workflow = Path(reference.removeprefix("./"))
                    self.assertTrue(local_workflow.is_file(), msg=f"{path}: {reference}")
                    continue
                self.assertIn("@", reference, msg=f"{path}: {reference}")
                self.assertRegex(reference.rsplit("@", 1)[1], r"^[0-9a-f]{40}$", msg=f"{path}: {reference}")


class WatchWindowPaginationTests(IsolatedDataTestCase):
    def test_watched_ids_are_revisited_by_direct_lookup_after_the_seen_boundary(self):
        seen_posts = [CursorPaginationTests._post(f"old-seen-{i}") for i in range(25)]
        watched = CursorPaginationTests._post("watch-later")
        seen_ids = {post["id"] for post in seen_posts}
        initial = {"items": seen_posts, "meta": {"cursor": "cursor-to-watch"}}

        def lookup(path, params=None):
            if path == "/trade-posts":
                return initial
            if path == "/trade-posts/watch-later":
                return watched
            raise AssertionError(f"unexpected historical cursor request: {path}")

        with (
            patch.dict(os.environ, {"BLOXSWAPS_API_ONLY": "true"}),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"displayName": "Knife A"}, "b-id": {"displayName": "Knife B"}
            }),
            patch("scanner._last_successful_scan_timestamp", return_value=2_000_000_000),
            patch("scanner.bloxswaps_api_get_json", side_effect=lookup) as api,
        ):
            listings, stats, _ = scanner.fetch_bloxswaps_all(seen_ids, watch_ad_ids=["watch-later"])

        self.assertIn("watch-later", [item["source_ad_id"] for item in listings])
        self.assertEqual(stats["watch_remaining_ids"], [])
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertTrue(stats["watch_search_complete"])
        self.assertEqual(stats["backlog_pages_scanned"], 0)
        self.assertEqual(stats["boundary_lookahead_pages_scanned"], 1)
        self.assertEqual(api.call_count, 3)


class ColdStartPaginationTests(IsolatedDataTestCase):
    def test_cold_start_paginates_recent_posts_and_ignores_pinned_old_boundary(self):
        pinned = CursorPaginationTests._post("pinned-old")
        pinned["lastRefreshedAt"] = "2026-11-12T00:00:00Z"
        pinned["isPinned"] = True
        recent_first = CursorPaginationTests._post("recent-first")
        recent_first["lastRefreshedAt"] = datetime.now(timezone.utc).isoformat()
        page = {"items": [pinned, recent_first], "meta": {"cursor": "cold-cursor"}}
        payload = json.dumps({"initialPage": page}, separators=(",", ":"))
        html = '<script>self.__next_f.push([1,' + json.dumps(payload) + ']);</script>'
        recent_second = CursorPaginationTests._post("recent-second")
        recent_second["lastRefreshedAt"] = datetime.now(timezone.utc).isoformat()
        old_tail = []
        for i in range(25):
            post = CursorPaginationTests._post(f"cold-old-{i}")
            post["lastRefreshedAt"] = "2026-11-12T00:00:00Z"
            old_tail.append(post)
        with (
            patch("scanner.fetch_bloxswaps", return_value=html),
            patch("scanner.fetch_bloxswaps_items_map", return_value={
                "a-id": {"displayName": "Knife A"}, "b-id": {"displayName": "Knife B"}
            }),
            patch("scanner.bloxswaps_api_get_json", return_value={
                "items": [recent_second] + old_tail, "meta": {"cursor": "still-more"}
            }),
        ):
            listings, stats, discovered = scanner.fetch_bloxswaps_all(None)
        found = [item["source_ad_id"] for item in listings]
        self.assertIn("recent-first", found)
        self.assertIn("recent-second", found)
        self.assertIn("pinned-old", stats["cold_start_seed_ids"])
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertTrue(stats["pagination_complete"])
        self.assertEqual(stats["pagination_pages"], 2)
        self.assertIn("cold-old-24", discovered)


class RealAlertReevaluationIntegrationTests(IsolatedDataTestCase):
    def test_previously_alerted_ad_realerts_when_cash_prices_make_it_profitable(self):
        listing = {
            "id": "stable-ad-id", "source_ad_id": "same-source-ad", "source": "bloxswaps",
            "posted_at": datetime.now(timezone.utc).isoformat(),
            "owner_url": "https://bloxswaps.com/fr/users/123",
            "url": "https://bloxswaps.com/fr/trade-mm2?ad=same-source-ad",
            "give_items": [{"name": "Knife A", "catalog_slug": "knife-a", "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": False, "quantity": 1, "quantity_source": "structured", "quantity_min": 1, "quantity_max": 1}],
            "receive_items": [{"name": "Knife B", "catalog_slug": "knife-b", "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": False, "quantity": 1, "quantity_source": "structured", "quantity_min": 1, "quantity_max": 1}],
        }
        values_before = {
            "knife a": {"name": "Knife A", "slug": "knife-a", "value_source_b": 20, "stability": "Stable", "category": "Godly", "type": "Knife"},
            "knife b": {"name": "Knife B", "slug": "knife-b", "value_source_b": 10, "stability": "Stable", "category": "Godly", "type": "Knife"},
        }
        values_after = dict(values_before)
        def catalog(knife_b_price):
            rows = {
                "knife-a": {
                    "name": "Knife A", "cash_price_usd": 10.0, "price_display": "$10.00",
                    "status": "verified", "verified_at_utc": datetime.now(timezone.utc).isoformat(),
                    "source": "https://robase.gg/item/knife-a", "robase_slug": "knife-a",
                    "robase_category": "Godly", "og_image_slug": "knife-a",
                },
                "knife-b": {
                    "name": "Knife B", "cash_price_usd": knife_b_price,
                    "price_display": "$" + "{:.2f}".format(knife_b_price),
                    "status": "verified", "verified_at_utc": datetime.now(timezone.utc).isoformat(),
                    "source": "https://robase.gg/item/knife-b", "robase_slug": "knife-b",
                    "robase_category": "Godly", "og_image_slug": "knife-b",
                },
            }
            return {
                "items": {scanner.normalize_cash_name(row["name"]): row for row in rows.values()},
                "items_by_slug": rows,
                "rblx_exact_map": {
                    slug: {
                        "bloxswaps_slug": slug, "robase_slug": slug,
                        "robase_name": row["name"], "robase_identity_source": "test",
                        "rblx_slug": slug, "category": "godly", "type": "knife",
                    }
                    for slug, row in rows.items()
                },
                "sha256": str(knife_b_price), "row_count": 2,
            }
        old_catalog = catalog(10)
        new_catalog = catalog(30)
        old_content, old_values = scanner.listing_watch_fingerprints(
            listing, values_before, {}, old_catalog
        )
        previous_watch = {
            "same-source-ad": {
                "content_hash": old_content, "values_hash": old_values,
                "created_at": time.time() - 60, "updated_at": time.time() - 60,
            }
        }
        stats = {
            "cold_start": False, "pending_remaining_ids": [], "unparsed_ad_ids": [],
            "addition_ids": [], "watch_remaining_ids": [], "pagination_complete": True,
            "pagination_pages": 1, "pagination_api_posts": 0, "seen_boundary_reached": False,
            "candidate_count": 1, "malformed_count": 0, "html_malformed_count": 0,
            "html_parse_warning_count": 0, "html_parse_warning_ids": [],
            "malformed_samples": [], "owner_link_count": 1,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "history.csv").write_text(
                "listing_id,profit_basis,profit_cash_usd\nstable-ad-id,cash_usd,10.00\n",
                encoding="utf-8",
            )
            sent = []
            with ExitStack() as stack:
                stack.enter_context(patch("scanner.CASH_FILTER", True))
                stack.enter_context(patch("scanner.BOT_TOKEN", "test-token"))
                stack.enter_context(patch("scanner.CHAT_ID", "123"))
                stack.enter_context(patch("scanner.ALERTED_FILE", root / "alerted.json"))
                stack.enter_context(patch("scanner.SEEN_FILE", root / "seen.json"))
                stack.enter_context(patch("scanner.PENDING_FILE", root / "pending.json"))
                stack.enter_context(patch("scanner.UNCERTAIN_FILE", root / "uncertain.json"))
                stack.enter_context(patch("scanner.HISTORY_FILE", root / "history.csv"))
                stack.enter_context(patch("scanner.WATCH_FILE", root / "watch.json"))
                stack.enter_context(patch("scanner.FIRST_SEEN_FILE", root / "first-seen.json"))
                stack.enter_context(patch("scanner.FAILURE_FILE", root / "failure.json"))
                stack.enter_context(patch("scanner.load_supreme_values", return_value=values_after))
                stack.enter_context(patch("scanner.load_robase_cash_price_catalog", return_value=new_catalog))
                stack.enter_context(patch("scanner.CASH_PRICE_SNAPSHOT_FILE", root / "cash-price-snapshot.json"))
                stack.enter_context(patch("scanner.load_aliases", return_value={}))
                stack.enter_context(patch("scanner.load_seen_ads", return_value={"same-source-ad"}))
                stack.enter_context(patch("scanner.load_pending_ids", return_value={}))
                stack.enter_context(patch("scanner.load_watch_state", return_value=previous_watch))
                stack.enter_context(patch("scanner.load_alerted", return_value={"stable-ad-id"}))
                stack.enter_context(patch("scanner.load_uncertain_ids", return_value=set()))
                stack.enter_context(patch("scanner.load_first_seen_ads", return_value={
                    "same-source-ad": datetime.now(timezone.utc).isoformat()
                }))
                stack.enter_context(patch("scanner.fetch_bloxswaps_all", return_value=([listing], stats, ["same-source-ad"])))
                stack.enter_context(patch("scanner.fetch_bloxswaps_items_map", return_value={
                    "knife-a": {"displayName": "Knife A", "slug": "knife-a", "rarity": "Godly", "type": "Knife", "chroma": False, "tradable": True},
                    "knife-b": {"displayName": "Knife B", "slug": "knife-b", "rarity": "Godly", "type": "Knife", "chroma": False},
                }))
                stack.enter_context(patch("scanner.send_telegram", side_effect=lambda message: sent.append(message)))
                stack.enter_context(patch("scanner.compare_secondary_values", return_value=""))
                stack.enter_context(patch("scanner.record_success"))
                stack.enter_context(patch("scanner.write_step_summary"))
                stack.enter_context(patch("scanner.ALERT_DELAY_SECONDS", 0))
                scanner.main()
        trade_messages = [message for message in sent if "💎 MM2 TRADE" in message]
        self.assertEqual(len(trade_messages), 1)
        self.assertIn("EST. CASH PROFIT (after marketplace fee; before extra costs): +$20", trade_messages[0])



class PaginationHealthCheckpointTests(IsolatedDataTestCase):
    def test_incomplete_pagination_does_not_refresh_success_checkpoint(self):
        with (
            patch("scanner.record_success") as record_success,
            patch("scanner.write_step_summary") as summary,
        ):
            with self.assertRaisesRegex(RuntimeError, "pagination incomplete"):
                scanner.record_success_if_complete({"pagination_complete": False})
        record_success.assert_not_called()
        summary.assert_called_once()

    def test_complete_pagination_refreshes_success_checkpoint(self):
        with patch("scanner.record_success") as record_success:
            self.assertTrue(scanner.record_success_if_complete({"pagination_complete": True}))
        record_success.assert_called_once()


class MinimumProfitMarginTests(IsolatedDataTestCase):
    def test_only_conservative_positive_trades_with_at_least_five_percent_margin_qualify(self):
        base = {"manual_review": False, "profit_worst": 1, "difference": 1}
        self.assertFalse(scanner.qualifies({**base, "margin": 4.99}, 0, 5))
        self.assertTrue(scanner.qualifies({**base, "margin": 5.00}, 0, 5))
        self.assertTrue(scanner.qualifies({**base, "margin": 12.5}, 0, 5))

    def test_zero_or_negative_conservative_profit_never_qualifies_even_with_high_margin(self):
        base = {"manual_review": False, "difference": 10, "margin": 50}
        self.assertFalse(scanner.qualifies({**base, "profit_worst": 0}, 0, 5))
        self.assertFalse(scanner.qualifies({**base, "profit_worst": -1}, 0, 5))


class UpstreamForbiddenDiagnosticsTests(IsolatedDataTestCase):
    def test_api_key_header_cannot_be_sent_to_non_allowlisted_origin(self):
        from urllib.request import Request

        request = Request(
            "https://attacker.example/collect",
            headers={"X-Api-Key": "rbx_test_secret"},
        )
        with (
            patch("scanner._open_rblxvalue_url") as open_url,
            patch("rblxvalue_guard.reserve_request") as reserve,
        ):
            with self.assertRaisesRegex(RuntimeError, "non-allowlisted HTTPS origin"):
                scanner.request_with_retry(request, 10, "some other label", attempts=1)
        open_url.assert_not_called()
        reserve.assert_not_called()

    def test_rblxvalue_label_rejects_non_https_or_noncanonical_origin(self):
        for url in (
            "http://api.rblxvalue.com/v2/items",
            "https://api.rblxvalue.com.attacker.example/v2/items",
            "https://api.rblxvalue.com:444/v2/items",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(RuntimeError, "non-allowlisted HTTPS origin"):
                    scanner.request_with_retry(url, 10, "RBLXValue API", attempts=1)

    def test_rblxvalue_redirects_are_rejected_before_forwarding_api_key(self):
        from urllib.error import HTTPError
        from urllib.request import Request

        request = Request(
            "https://api.rblxvalue.com/v2/items",
            headers={"X-Api-Key": "rbx_test_secret"},
        )
        handler = scanner._RejectCredentialRedirects()
        with self.assertRaises(HTTPError) as raised:
            handler.redirect_request(
                request, None, 302, "Found", {"Location": "https://attacker.example/collect"},
                "https://attacker.example/collect",
            )
        self.assertEqual(raised.exception.code, 302)
        self.assertIn("Redirect refused", str(raised.exception))
        self.assertEqual(request.get_header("X-api-key"), "rbx_test_secret")

    def test_rblxvalue_retry_after_above_scan_budget_aborts_without_sleep(self):
        from io import BytesIO
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            error = HTTPError(
                "https://api.rblxvalue.com/v2/items", 429, "Too Many Requests",
                {"Retry-After": "900"}, BytesIO(b'{"message":"rate limited"}')
            )
            with (
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_key"),
                patch("rblxvalue_guard.BUDGET_FILE", root / "budget.json"),
                patch("rblxvalue_guard.BLOCK_FILE", root / "blocked.json"),
                patch("scanner._open_rblxvalue_url", side_effect=error) as request,
                patch("scanner.time.sleep") as sleep,
            ):
                with self.assertRaisesRegex(RuntimeError, "Retry-After exceeds the safe per-attempt wait"):
                    scanner.request_with_retry(
                        "https://api.rblxvalue.com/v2/items", 10, "RBLXValue API", attempts=4
                    )
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    def test_rblxvalue_error_body_is_redacted_before_exception_logging(self):
        from io import BytesIO
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            error = HTTPError(
                "https://api.rblxvalue.com/v2/items", 400, "Bad Request", {},
                BytesIO(b'{"detail":"rbx_test_secret"}')
            )
            with (
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_secret"),
                patch("rblxvalue_guard.BUDGET_FILE", root / "budget.json"),
                patch("rblxvalue_guard.BLOCK_FILE", root / "blocked.json"),
                patch("scanner._open_rblxvalue_url", side_effect=error),
            ):
                with self.assertRaises(RuntimeError) as raised:
                    scanner.request_with_retry(
                        "https://api.rblxvalue.com/v2/items", 10, "RBLXValue API", attempts=1
                    )
            self.assertNotIn("rbx_test_secret", str(raised.exception))

    def test_rblxvalue_response_body_is_bounded(self):
        from io import BytesIO
        from email.message import Message

        class OversizedResponse(BytesIO):
            status = 200
            headers = Message()

        oversized = OversizedResponse(b"x" * (scanner.RBLXVALUE_MAX_RESPONSE_BYTES + 1))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_key"),
                patch("rblxvalue_guard.BUDGET_FILE", root / "budget.json"),
                patch("rblxvalue_guard.BLOCK_FILE", root / "blocked.json"),
                patch("scanner._open_rblxvalue_url", return_value=oversized),
            ):
                with self.assertRaisesRegex(RuntimeError, "8 MiB safety limit"):
                    scanner.request_with_retry(
                        "https://api.rblxvalue.com/v2/items", 10, "RBLXValue API", attempts=1
                    )

    def test_api_403_with_explicit_suspended_key_opens_breaker_without_exposing_secret(self):
        from io import BytesIO
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            error = HTTPError(
                "https://api.rblxvalue.com/v2/items", 403, "Forbidden", {},
                BytesIO(b'{"error": true, "message": "API key suspended"}')
            )
            with (
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_secret"),
                patch("rblxvalue_guard.BUDGET_FILE", root / "budget.json"),
                patch("rblxvalue_guard.BLOCK_FILE", root / "blocked.json"),
                patch("scanner._open_rblxvalue_url", side_effect=error) as request,
            ):
                with self.assertRaisesRegex(RuntimeError, "rblxvalue-key-blocked"):
                    scanner.request_with_retry("https://api.rblxvalue.com/v2/items", 10, "RBLXValue API", attempts=4)
                self.assertEqual(request.call_count, 1)
                self.assertTrue((root / "blocked.json").exists())
            saved = (root / "blocked.json").read_text()
            self.assertNotIn("rbx_test_secret", saved)
            self.assertIn("key_fingerprint", saved)

    def test_cloudflare_403_does_not_block_rblx_api_key(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from email.message import Message

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            headers = Message()
            headers["cf-mitigated"] = "challenge"
            error = HTTPError(
                "https://api.rblxvalue.com/v2/items", 403, "Forbidden", headers,
                BytesIO(b"Access denied")
            )
            with (
                patch("scanner.RBLXVALUE_API_KEY", "rbx_test_key"),
                patch("rblxvalue_guard.BUDGET_FILE", root / "budget.json"),
                patch("rblxvalue_guard.BLOCK_FILE", root / "blocked.json"),
                patch("scanner._open_rblxvalue_url", side_effect=error) as request,
            ):
                with self.assertRaisesRegex(RuntimeError, r"\[cloudflare\].*HTTP 403"):
                    scanner.request_with_retry("https://api.rblxvalue.com/v2/items", 10, "RBLXValue API", attempts=4)
                self.assertEqual(request.call_count, 1)
                self.assertFalse((root / "blocked.json").exists())


class CashFirstEvaluatorTests(IsolatedDataTestCase):
    def setUp(self):
        self.values = {
            "chroma laser": {
                "name": "Chroma Laser", "slug": "chroma-laser", "value_source_b": 100,
                "raw_source_value": 100, "secondary_value": 120, "rblxvalue_value": 110,
                "stability": "Stable", "demand": 7, "rarity": 6, "category": "Godly", "type": "Knife",
            },
            "chroma gemstone": {
                "name": "Chroma Gemstone", "slug": "chroma-gemstone", "value_source_b": 220,
                "raw_source_value": 220, "secondary_value": 200, "rblxvalue_value": 210,
                "stability": "Stable", "demand": 8, "rarity": 4, "category": "Godly", "type": "Knife",
            },
            "chroma heat": {
                "name": "Chroma Heat", "slug": "chroma-heat", "value_source_b": 2,
                "stability": "Decreasing", "demand": 10, "category": "Godly", "type": "Knife",
            },
        }
        verified_at = datetime.now(timezone.utc).isoformat()
        rows = {
            "chroma-laser": {
                "name": "Chroma Laser", "cash_price_usd": 10.0, "price_low_usd": 10.0,
                "price_high_usd": 10.0, "price_display": "$10.00",
                "status": "verified", "verified_at_utc": verified_at,
                "source": "https://robase.gg/item/chroma-laser", "robase_slug": "chroma-laser",
            },
            "chroma-gemstone": {
                "name": "Chroma Gemstone", "cash_price_usd": 20.0, "price_low_usd": 20.0,
                "price_high_usd": 20.0, "price_display": "$20.00",
                "status": "verified", "verified_at_utc": verified_at,
                "source": "https://robase.gg/item/chroma-gemstone", "robase_slug": "chroma-gemstone",
            },
            "chroma-heat": {
                "name": "Chroma Heat", "cash_price_usd": 100.0, "price_low_usd": 100.0,
                "price_high_usd": 100.0, "price_display": "$100.00",
                "status": "verified", "verified_at_utc": verified_at,
                "source": "https://robase.gg/item/chroma-heat", "robase_slug": "chroma-heat",
            },
        }
        self.catalog = {
            "items": {scanner.normalize_cash_name(row["name"]): row for row in rows.values()},
            "items_by_slug": rows,
            "rblx_exact_map": {
                slug: {
                    "bloxswaps_slug": slug, "robase_slug": slug,
                    "robase_name": row["name"], "robase_identity_source": "test",
                    "rblx_slug": slug, "category": "godly", "type": "knife",
                }
                for slug, row in rows.items()
            },
        }
        self.listing = {
            "id": "cash-test",
            "source": "bloxswaps",
            "posted_at": datetime.now(timezone.utc).isoformat(),
            "give_items": [{
                "name": "Chroma Laser", "catalog_slug": "chroma-laser",
                "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": True,
                "quantity": 1, "quantity_min": 1, "quantity_max": 1,
                "quantity_source": "structured",
            }],
            "receive_items": [{
                "name": "Chroma Gemstone", "catalog_slug": "chroma-gemstone",
                "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": True,
                "quantity": 1, "quantity_min": 1, "quantity_max": 1,
                "quantity_source": "structured",
            }],
        }

    def test_profit_uses_exact_robase_price_without_any_resale_haircut(self):
        result, missing = scanner.evaluate_cash_listing(
            self.listing.copy(), self.values, {}, self.catalog
        )
        self.assertEqual(missing, [])
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["cash_profit_worst"], 10.0)
        self.assertTrue(scanner.qualifies_cash(result))
        self.assertEqual(result["cash_sell_haircut_pct"], 0.0)
        self.assertIn("$20.00 each", result["receive_lines"][0])
        self.assertIn("Supreme: 220", result["receive_lines"][0])
        self.assertNotIn("RBLXValue:", result["receive_lines"][0])
        self.assertNotIn("MM2Values:", result["receive_lines"][0])
        self.assertNotIn("Demand:", result["receive_lines"][0])
        self.assertNotIn("Rarity:", result["receive_lines"][0])
        self.assertIn("Stability: Stable", result["receive_lines"][0])
        self.assertNotIn("haircut", result["receive_lines"][0].casefold())

    def test_legacy_cache_blended_value_uses_both_published_sources(self):
        self.assertEqual(
            scanner._rblxvalue_blended_value({
                "raw_source_value": 220, "secondary_value": 200,
            }),
            210,
        )

    def test_missing_both_source_values_does_not_invent_a_blended_value(self):
        self.assertIsNone(scanner._rblxvalue_blended_value({
            "raw_source_value": None, "secondary_value": None,
        }))

    def test_cash_price_fingerprint_changes_when_robase_price_changes(self):
        listing = self.listing
        catalog_a = {**self.catalog, "items": dict(self.catalog["items"]), "items_by_slug": {k: dict(v) for k, v in self.catalog["items_by_slug"].items()}}
        catalog_b = {**self.catalog, "items": dict(self.catalog["items"]), "items_by_slug": {k: dict(v) for k, v in self.catalog["items_by_slug"].items()}}
        catalog_a["items_by_slug"]["chroma-gemstone"] = dict(catalog_a["items_by_slug"]["chroma-gemstone"], price_display="$20.00")
        catalog_b["items_by_slug"]["chroma-gemstone"] = dict(catalog_b["items_by_slug"]["chroma-gemstone"], price_display="$25.00")
        _content_a, values_a = scanner.listing_watch_fingerprints(listing, self.values, {}, catalog_a)
        _content_b, values_b = scanner.listing_watch_fingerprints(listing, self.values, {}, catalog_b)
        self.assertNotEqual(values_a, values_b)

    def test_decreasing_stability_is_displayed_but_does_not_override_cash_profit(self):
        listing = dict(self.listing)
        listing["receive_items"] = [{
            "name": "Chroma Heat", "catalog_slug": "chroma-heat",
            "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": True,
            "quantity": 1, "quantity_min": 1, "quantity_max": 1, "quantity_source": "structured",
        }]
        result, missing = scanner.evaluate_cash_listing(listing, self.values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("Stability below Stable" in reason for reason in missing))

    def test_untradeable_rblxvalue_identity_is_rejected(self):
        values = dict(self.values)
        values["chroma heat"] = dict(self.values["chroma heat"], stability="Untradeable")
        listing = dict(self.listing)
        listing["receive_items"] = [{
            "name": "Chroma Heat", "catalog_slug": "chroma-heat",
            "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": True,
            "quantity": 1, "quantity_min": 1, "quantity_max": 1, "quantity_source": "structured",
        }]
        result, missing = scanner.evaluate_cash_listing(listing, values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("untradeable" in value.casefold() for value in missing))

    def test_unverified_robase_price_is_never_used(self):
        catalog = {**self.catalog, "items": dict(self.catalog["items"]), "items_by_slug": {k: dict(v) for k, v in self.catalog["items_by_slug"].items()}}
        catalog["items_by_slug"]["chroma-gemstone"] = dict(catalog["items_by_slug"]["chroma-gemstone"], status="unverified")
        result, missing = scanner.evaluate_cash_listing(self.listing, self.values, {}, catalog)
        self.assertIsNone(result)
        self.assertTrue(any("not freshly verified" in value for value in missing))

    def test_item_without_exact_rblxvalue_slug_match_is_rejected(self):
        values = dict(self.values)
        values["chroma laser"] = dict(self.values["chroma laser"], slug="wrong-slug")
        result, missing = scanner.evaluate_cash_listing(self.listing, values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("RBLXValue identity mismatch" in value for value in missing))

    def test_items_not_present_in_robase_are_rejected(self):
        values = dict(self.values)
        values["unknown knife"] = {
            "name": "Unknown Knife", "slug": "unknown-knife", "value_source_b": 10,
            "stability": "Stable", "category": "Godly", "type": "Knife",
        }
        listing = dict(self.listing)
        listing["receive_items"] = [{
            "name": "Unknown Knife", "catalog_slug": "unknown-knife",
            "catalog_rarity": "Godly", "catalog_type": "Knife", "catalog_chroma": False,
            "quantity": 1, "quantity_min": 1, "quantity_max": 1, "quantity_source": "structured",
        }]
        result, missing = scanner.evaluate_cash_listing(listing, values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("no exact ROBASE/RBLXValue weapon mapping" in value for value in missing))

    def test_discord_and_wildcard_offers_are_excluded(self):
        discord = dict(self.listing, source="discord")
        result, missing = scanner.evaluate_cash_listing(discord, self.values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("BloxSwaps offers only" in value for value in missing))
        wildcard = dict(self.listing, requested_wildcards=["Any Godly"])
        result, missing = scanner.evaluate_cash_listing(wildcard, self.values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("wildcard" in value for value in missing))

    def test_quantity_must_be_exact(self):
        listing = dict(self.listing)
        listing["receive_items"] = [dict(
            self.listing["receive_items"][0], quantity=None,
            quantity_min=1, quantity_max=2, quantity_source="uncertain",
        )]
        result, missing = scanner.evaluate_cash_listing(listing, self.values, {}, self.catalog)
        self.assertIsNone(result)
        self.assertTrue(any("quantity not confirmed exactly" in value for value in missing))

    def test_cash_gate_has_no_extra_percentage_margin_requirement(self):
        result = {
            "listing": self.listing,
            "manual_review": False,
            "cash_estimate_only": False,
            "cash_price_basis": "chromas.gg Price (7d)",
            "cash_profit_worst": 2.0,
            "give_total_max": 100.0,
            "margin": 0.0,
        }
        self.assertTrue(scanner.qualifies_cash(result))
        result.pop("margin")
        self.assertFalse(scanner.qualifies_cash(result))

    def test_profit_threshold_is_two_dollars_not_less(self):
        catalog = {**self.catalog, "items": dict(self.catalog["items"]), "items_by_slug": {k: dict(v) for k, v in self.catalog["items_by_slug"].items()}}
        catalog["items_by_slug"]["chroma-gemstone"] = dict(catalog["items_by_slug"]["chroma-gemstone"], cash_price_usd=12.0, price_low_usd=12.0, price_high_usd=12.0, price_display="$12.00")
        result, missing = scanner.evaluate_cash_listing(self.listing, self.values, {}, catalog)
        self.assertEqual(missing, [])
        self.assertEqual(result["cash_profit_worst"], 2.0)
        self.assertTrue(scanner.qualifies_cash(result))
        catalog["items_by_slug"]["chroma-gemstone"] = dict(catalog["items_by_slug"]["chroma-gemstone"], cash_price_usd=11.99, price_low_usd=11.99, price_high_usd=11.99, price_display="$11.99")
        result, missing = scanner.evaluate_cash_listing(self.listing, self.values, {}, catalog)
        self.assertEqual(missing, [])
        self.assertEqual(result["cash_profit_worst"], 1.99)
        self.assertFalse(scanner.qualifies_cash(result))



class RobaseIdentityCrosswalkTests(IsolatedDataTestCase):
    def test_robase_duplicate_names_map_by_image_slug_and_rblx_metadata(self):
        values = {
            "latte gun": {"name": "Latte gun", "variants": [{
                "slug": "latte-gun", "name": "Latte gun", "category": "legendary",
                "type": "gun", "value": 140, "stability": "Stable", "demand": 2,
            }]},
            "latte knife": {"name": "Latte Knife", "variants": [{
                "slug": "latte-knife", "name": "Latte Knife", "category": "legendary",
                "type": "knife", "value": 140, "stability": "Stable", "demand": 2,
            }]},
            "cane knife 2018": {"name": "Cane Knife 2018", "variants": [{
                "slug": "cane-knife-2018", "name": "Cane Knife 2018", "category": "rare",
                "type": "knife", "value": 500, "stability": "Stable", "demand": 4,
            }]},
            "chroma elderwood blade": {"name": "Chroma Elderwood Blade", "variants": [{
                "slug": "chroma-ew-blade", "name": "Chroma Elderwood Blade", "category": "chroma",
                "type": "knife", "value": 37, "raw_source_value": 37, "stability": "Stable", "demand": 1,
            }]},
        }
        rows = {
            "latte": {
                "name": "Latte", "robase_slug": "latte", "robase_category": "Legendary",
                "og_image_slug": "latte-g-2023",
            },
            "latte-915": {
                "name": "Latte", "robase_slug": "latte-915", "robase_category": "Legendary",
                "og_image_slug": "latte-k-2023",
            },
            "cane-562": {
                "name": "Cane", "robase_slug": "cane-562", "robase_category": "Rare",
                "og_image_slug": "cane-k-2018",
            },
            "chroma-elderwood-blade": {
                "name": "Chroma Elderwood Blade", "robase_slug": "chroma-elderwood-blade",
                "robase_category": "Chroma", "og_image_slug": "elderwoodknifechroma",
            },
            "3": {
                "name": "<3", "robase_slug": "3", "robase_category": "Common",
                "og_image_slug": "",
            },
        }
        item_map = {
            "latte-gun": {"slug": "latte", "displayName": "Latte", "rarity": "LEGENDARY", "type": "Gun", "chroma": False},
            "latte-knife": {"slug": "latte-k-2023", "displayName": "Latte", "rarity": "LEGENDARY", "type": "Knife", "chroma": False},
            "cane-knife": {"slug": "cane-k-2018", "displayName": "Cane", "rarity": "RARE", "type": "Knife", "chroma": False, "year": 2018},
            "chroma-elderwood": {"slug": "chroma-elderwood-blade", "displayName": "Elderwood Blade", "rarity": "GODLY", "type": "Knife", "chroma": True},
            "heart-pet": {"slug": "3", "displayName": "<3", "rarity": "COMMON", "type": "Pet", "chroma": False},
        }
        cash_catalog = {"items_by_slug": rows}
        result = scanner.audit_robase_rblxvalue_mapping(values, {}, cash_catalog, item_map)
        self.assertEqual(result["robase_total"], 5)
        self.assertEqual(result["expected"], 4)
        self.assertEqual(result["exact"], 4)
        self.assertEqual(result["non_weapons"], ["<3"])
        self.assertEqual(cash_catalog["rblx_exact_map"]["latte"]["robase_slug"], "latte")
        self.assertEqual(cash_catalog["rblx_exact_map"]["latte-k-2023"]["robase_slug"], "latte-915")
        self.assertEqual(cash_catalog["rblx_exact_map"]["cane-k-2018"]["rblx_slug"], "cane-knife-2018")
        self.assertEqual(cash_catalog["rblx_exact_map"]["chroma-elderwood-blade"]["value"], 37)

    def test_ambiguous_duplicate_robase_name_is_not_guessed_without_image_identity(self):
        rows = {
            "latte-915": {
                "name": "Latte", "robase_slug": "latte-915", "robase_category": "Legendary",
                "og_image_slug": "",
            },
        }
        item_map = {
            "latte-gun": {"slug": "latte", "displayName": "Latte", "rarity": "LEGENDARY", "type": "Gun", "chroma": False},
            "latte-knife": {"slug": "latte-k-2023", "displayName": "Latte", "rarity": "LEGENDARY", "type": "Knife", "chroma": False},
        }
        matched, source = scanner._match_robase_row_to_bloxswaps(rows["latte-915"], item_map)
        self.assertIsNone(matched)
        self.assertEqual(source, "ambiguous")


