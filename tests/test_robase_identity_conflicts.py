from tools.robase_identity import build_robase_bloxswaps_map, match_robase_row
from test_support import IsolatedDataTestCase


class AuthoritativePetIdentityConflictTests(IsolatedDataTestCase):
    def row(self, **overrides):
        return {
            "name": "Snowflake",
            "robase_slug": "snowflake",
            "robase_category": "godly",
            **overrides,
        }

    def weapon(self, **overrides):
        return {
            "displayName": "Snowflake",
            "slug": "snowflake",
            "rarity": "godly",
            "type": "knife",
            "chroma": False,
            **overrides,
        }

    def pet(self, **overrides):
        return {
            "displayName": "Snowflake",
            "slug": "snowflake",
            "rarity": "godly",
            "type": "pet",
            "chroma": False,
            **overrides,
        }

    def test_pet_and_knife_slug_collision_is_rejected_in_either_order(self):
        for item_map in (
            {"weapon": self.weapon(), "pet": self.pet()},
            {"pet": self.pet(), "weapon": self.weapon()},
        ):
            with self.subTest(item_order=list(item_map)):
                matched, source = match_robase_row(self.row(), item_map)
                self.assertIsNone(matched)
                self.assertEqual(source, "ambiguous")

    def test_pet_only_exact_match_is_excluded_from_weapon_catalogue(self):
        result = build_robase_bloxswaps_map(
            {"items_by_slug": {"snowflake": self.row()}},
            {"pet": self.pet()},
        )
        self.assertEqual(result["bloxswaps_exact_map"], {})
        self.assertEqual(result["non_weapons"], ["Snowflake"])

    def test_missing_type_collision_cannot_override_a_valid_knife(self):
        untyped = self.pet(type=None)
        result = match_robase_row(
            self.row(),
            {"untyped": untyped, "weapon": self.weapon()},
        )
        self.assertEqual(result, (None, "ambiguous"))

    def test_conflicting_exact_category_is_rejected_without_name_fallback(self):
        conflicting = self.weapon(rarity="legendary")
        matched, source = match_robase_row(
            self.row(),
            {"conflicting": conflicting},
        )
        self.assertIsNone(matched)
        self.assertEqual(source, "missing")

    def test_same_name_pet_with_different_slug_blocks_weapon_name_fallback(self):
        matched, source = match_robase_row(
            self.row(robase_slug="snowflake-page"),
            {
                "pet": self.pet(slug="snowflake-pet"),
                "weapon": self.weapon(slug="snowflake-knife"),
            },
        )
        self.assertIsNone(matched)
        self.assertEqual(source, "ambiguous")

    def test_image_slug_variant_takes_precedence_over_robase_slug_variant(self):
        gun = self.weapon(slug="snowflake-g", type="gun")
        knife = self.weapon(slug="snowflake-knife", type="knife")
        matched, source = match_robase_row(
            self.row(robase_slug="snowflake-knife", og_image_slug="snowflake-g"),
            {"knife": knife, "gun": gun},
        )
        self.assertEqual(matched, gun)
        self.assertEqual(source, "robase_image_slug")

    def test_pet_image_slug_blocks_robase_weapon_fallback(self):
        result = build_robase_bloxswaps_map(
            {
                "items_by_slug": {
                    "snowflake": self.row(
                        robase_slug="snowflake-knife",
                        og_image_slug="snowflake-pet",
                    )
                }
            },
            {
                "pet": self.pet(slug="snowflake-pet"),
                "weapon": self.weapon(slug="snowflake-knife"),
            },
        )
        self.assertEqual(result["bloxswaps_exact_map"], {})
        self.assertEqual(result["non_weapons"], ["Snowflake"])

    def test_valid_exact_weapon_mapping_is_preserved(self):
        weapon = self.weapon()
        matched, source = match_robase_row(self.row(), {"weapon": weapon})
        self.assertEqual(matched, weapon)
        self.assertEqual(source, "robase_item_slug")
