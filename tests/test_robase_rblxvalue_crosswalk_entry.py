from __future__ import annotations

import unittest
from unittest.mock import patch

import scanner
from test_support import IsolatedDataTestCase


class RobaseRblxvalueCrosswalkEntryTests(IsolatedDataTestCase):
    def setUp(self):
        super().setUp()
        self.row = {
            "name": "Bat",
            "robase_slug": "bat",
            "robase_category": "legendary",
        }
        self.details = {
            "displayName": "Bat",
            "slug": "bat",
            "rarity": "legendary",
            "type": "knife",
            "chroma": False,
        }
        self.selected = {
            "name": "Bat",
            "slug": "bat",
            "type": "knife",
            "category": scanner.ROBASE_CATEGORY_TO_RBLX.get("legendary", "legendary"),
            "value_source_b": 100,
            "raw_source_value": 100,
            "secondary_value": 80,
            "stability": "Rising",
            "demand": 6,
        }

    def test_valid_crosswalk_entry_preserves_exact_identity_and_source_fields(self):
        with (
            patch.object(
                scanner,
                "resolve_value_record",
                return_value=({"variants": [self.selected]}, "slug", []),
            ),
            patch.object(scanner, "_supreme_numeric_value", return_value=(100.0, "numeric")),
            patch.object(scanner, "_rblxvalue_blended_value", return_value=90.0),
        ):
            slug, entry, failure, label = scanner._build_robase_rblxvalue_mapping_entry(
                self.row, self.details, "exact_slug", {}, {}
            )

        self.assertEqual(slug, "bat")
        self.assertIsNone(failure)
        self.assertIsNone(label)
        self.assertEqual(entry["robase_identity_source"], "exact_slug")
        self.assertEqual(entry["rblx_slug"], "bat")
        self.assertEqual(entry["value"], 100.0)
        self.assertEqual(entry["rblxvalue_value"], 90.0)
        self.assertEqual(entry["supreme_value"], 100.0)
        self.assertEqual(entry["mm2values_value"], 80.0)
        self.assertEqual(entry["stability"], "Rising")

    def test_ambiguous_value_identity_is_reported_as_ambiguous(self):
        with patch.object(
            scanner,
            "resolve_value_record",
            return_value=(None, "ambiguous", ["bat-one", "bat-two"]),
        ):
            slug, entry, failure, label = scanner._build_robase_rblxvalue_mapping_entry(
                self.row, self.details, "exact_slug", {}, {}
            )

        self.assertEqual(slug, "bat")
        self.assertIsNone(entry)
        self.assertEqual(failure, "ambiguous")
        self.assertEqual(label, "Bat [bat]")

    def test_metadata_mismatch_is_not_accepted_as_an_exact_crosswalk(self):
        wrong = {**self.selected, "type": "gun"}
        with patch.object(
            scanner,
            "resolve_value_record",
            return_value=({"variants": [wrong]}, "slug", []),
        ):
            slug, entry, failure, label = scanner._build_robase_rblxvalue_mapping_entry(
                self.row, self.details, "exact_slug", {}, {}
            )

        self.assertEqual(slug, "bat")
        self.assertIsNone(entry)
        self.assertEqual(failure, "missing")
        self.assertEqual(label, "Bat [bat: metadata mismatch]")


    def test_direct_slug_collision_skips_pet_and_selects_weapon(self):
        pet = {
            "displayName": "Bat",
            "slug": "bat",
            "rarity": "legendary",
            "type": "pet",
            "chroma": False,
        }
        weapon = {**self.details, "type": "knife"}
        matched, source = scanner._match_robase_row_to_bloxswaps(
            self.row, {"pet": pet, "weapon": weapon}
        )
        self.assertIs(matched, weapon)
        self.assertEqual(source, "robase_item_slug")

    def test_direct_pet_identity_is_not_replaced_by_fuzzy_weapon_name_match(self):
        pet = {
            "displayName": "Bat",
            "slug": "bat",
            "rarity": "legendary",
            "type": "pet",
            "chroma": False,
        }
        similarly_named_weapon = {
            **self.details,
            "slug": "bat-weapon",
            "type": "knife",
        }
        matched, source = scanner._match_robase_row_to_bloxswaps(
            self.row, {"pet": pet, "weapon": similarly_named_weapon}
        )
        self.assertIs(matched, pet)
        self.assertEqual(source, "non_weapon")

    def test_exact_rblx_slug_fallback_rejects_authoritative_pet_collision(self):
        pet = {
            "displayName": "Bat",
            "slug": "bat",
            "rarity": "legendary",
            "type": "pet",
            "chroma": False,
        }
        values = {"bat": {"variants": [self.selected]}}
        result = scanner.audit_robase_rblxvalue_mapping(
            values,
            {},
            {"items_by_slug": {"bat": self.row}},
            {"pet": pet},
        )
        self.assertEqual(result["exact"], 0)
        self.assertEqual(result["numeric"], 0)
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["non_weapons"], ["Bat"])

    def test_exact_rblx_slug_fallback_requires_matching_authoritative_weapon_type(self):
        wrong_type = {**self.selected, "type": "gun"}
        values = {"bat": {"variants": [wrong_type]}}
        with patch.object(scanner, "resolve_value_record", return_value=(None, "missing", [])):
            result = scanner.audit_robase_rblxvalue_mapping(
                values,
                {},
                {"items_by_slug": {"bat": self.row}},
                {"weapon": self.details},
            )
        self.assertEqual(result["exact"], 0)
        self.assertIn("Bat [bat]", result["missing"])

    def test_exact_rblx_slug_fallback_keeps_verified_matching_weapon(self):
        values = {"bat": {"variants": [self.selected]}}
        with patch.object(scanner, "resolve_value_record", return_value=(None, "missing", [])):
            result = scanner.audit_robase_rblxvalue_mapping(
                values,
                {},
                {"items_by_slug": {"bat": self.row}},
                {"weapon": self.details},
            )
        self.assertEqual(result["exact"], 1)
        self.assertEqual(result["numeric"], 1)
        self.assertEqual(
            result["missing"],
            [],
        )


if __name__ == "__main__":
    unittest.main()
