import json
import unittest
import tempfile
from test_support import IsolatedDataTestCase
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tools.weapon_cash_eligibility import (
    build_weapon_cash_eligibility_summary,
    format_weapon_cash_eligibility_summary,
    load_weapon_cash_eligibility_summary,
    validate_weapon_cash_eligibility_summary,
    write_weapon_cash_eligibility_summary,
)


class WeaponCashEligibilitySummaryTests(IsolatedDataTestCase):
    def _catalogue(self):
        rows = {}
        exact_map = {}
        for index in range(222):
            slug = f"item-{index}"
            rows[slug] = {
                "name": f"Item {index}",
                "cash_price_usd": 10.0,
                "selected_marketplace": "chromas.gg",
                "price_sample_count": 3,
                "status": "verified",
            }
            if index < 214:
                exact_map[f"weapon-{index}"] = {
                    "bloxswaps_slug": f"weapon-{index}",
                    "robase_slug": slug,
                    "robase_name": f"Weapon {index}",
                }
        rows["item-0"].update(
            cash_price_usd=None,
            selected_marketplace=None,
            price_sample_count=0,
        )
        rows["item-1"]["price_sample_count"] = 2
        rows["item-2"]["status"] = "unverified"
        return (
            {
                "catalog_complete": True,
                "expected_count": 222,
                "row_count": 222,
                "items_by_slug": rows,
                "snapshot_sha256": "a" * 64,
            },
            {
                "expected": 214,
                "exact": 214,
                "bloxswaps_exact_map": exact_map,
                "missing": [],
                "ambiguous": [],
                "non_weapons": [f"NonWeapon {index}" for index in range(8)],
            },
        )

    def test_builds_price_free_exact_summary_and_fingerprint(self):
        catalogue, audit = self._catalogue()
        now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
        summary = build_weapon_cash_eligibility_summary(
            catalogue, audit, now=now
        )
        self.assertEqual(summary["eligible_count"], 211)
        self.assertEqual(summary["ineligible_count"], 3)
        self.assertEqual(summary["reason_counts"]["no_7d_price"], 1)
        self.assertEqual(summary["reason_counts"]["under_3_sales"], 2)
        self.assertEqual(summary["reason_counts"]["price_not_verified"], 1)
        serialized = json.dumps(summary)
        self.assertNotIn("cash_price_usd", serialized)
        self.assertNotIn("selected_marketplace", serialized)
        self.assertNotIn("supreme", serialized.casefold())
        self.assertNotIn("10.0", serialized)
        self.assertTrue(validate_weapon_cash_eligibility_summary(summary, now=now))
        report = format_weapon_cash_eligibility_summary(summary)
        self.assertIn("211/214 eligible", report)
        self.assertIn("Weapon 0", report)
        self.assertIn("Weapon 1", report)
        self.assertIn("Weapon 2", report)
        self.assertIn("8 non-weapons excluded", report)

    def test_duplicate_weapon_names_remain_distinguishable_by_exact_slug(self):
        catalogue, audit = self._catalogue()
        audit["bloxswaps_exact_map"]["weapon-1"]["robase_name"] = "Weapon 0"
        summary = build_weapon_cash_eligibility_summary(catalogue, audit)
        names = {item["name"] for item in summary["items"]}
        self.assertIn("Weapon 0 [weapon-0]", names)
        self.assertIn("Weapon 0 [weapon-1]", names)
        self.assertTrue(validate_weapon_cash_eligibility_summary(summary))

    def test_rejects_incomplete_or_ambiguous_mapping(self):
        catalogue, audit = self._catalogue()
        audit["missing"] = ["Unmapped weapon"]
        with self.assertRaisesRegex(ValueError, "exact 214-weapon"):
            build_weapon_cash_eligibility_summary(catalogue, audit)

    def test_rejects_duplicate_robase_mapping(self):
        catalogue, audit = self._catalogue()
        audit["bloxswaps_exact_map"]["weapon-1"]["robase_slug"] = "item-0"
        with self.assertRaisesRegex(ValueError, "duplicated"):
            build_weapon_cash_eligibility_summary(catalogue, audit)

    def test_loader_rejects_stale_or_tampered_summary(self):
        catalogue, audit = self._catalogue()
        generated = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
        summary = build_weapon_cash_eligibility_summary(
            catalogue, audit, now=generated
        )
        self.assertFalse(
            validate_weapon_cash_eligibility_summary(
                summary, now=generated + timedelta(hours=37)
            )
        )
        summary["eligible_count"] -= 1
        self.assertFalse(
            validate_weapon_cash_eligibility_summary(summary, now=generated)
        )
        self.assertEqual(
            format_weapon_cash_eligibility_summary(None),
            "Weapon cash eligibility: unavailable (missing, stale, or invalid summary)",
        )

    def test_atomic_writer_skips_unchanged_fingerprint(self):
        catalogue, audit = self._catalogue()
        now = datetime.now(UTC)
        summary = build_weapon_cash_eligibility_summary(
            catalogue, audit, now=now
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "weapon_cash_eligibility.json"
            self.assertTrue(write_weapon_cash_eligibility_summary(path, summary))
            original = path.read_text(encoding="utf-8")
            self.assertFalse(write_weapon_cash_eligibility_summary(path, summary))
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            loaded = load_weapon_cash_eligibility_summary(path, now=now)
            self.assertEqual(loaded, summary)


if __name__ == "__main__":
    unittest.main()
