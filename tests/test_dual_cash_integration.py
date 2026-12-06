from __future__ import annotations

from test_support import IsolatedDataTestCase

import scanner


class DualCashIntegrationTests(IsolatedDataTestCase):
    @staticmethod
    def _variant(blox_slug, robase_slug, rblx_slug, supreme):
        return {
            "slug": blox_slug,
            "robase_slug": robase_slug,
            "rblxvalue_slug": rblx_slug,
            "type": "knife",
            "category": "godly",
            "value_source": "Supreme Values",
            "raw_source_value": supreme,
            "value_status": "numeric" if supreme is not None else "not_listed",
            # Deliberately conflicting non-Supreme fields prove they are ignored.
            "value": 9999,
            "secondary_value": 8888,
        }

    @staticmethod
    def _mapping(blox_slug, robase_slug):
        return {
            "bloxswaps_slug": blox_slug,
            "robase_slug": robase_slug,
            "bloxswaps_type": "knife",
            "bloxswaps_rarity": "godly",
            "bloxswaps_chroma": False,
            "bloxswaps_tradable": True,
        }

    def test_builder_uses_only_value_source_b_and_exact_crosswalk(self):
        listing = {
            "give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}],
            "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}],
        }
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", 10)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        cash_catalog = {
            "bloxswaps_exact_map": {
                "bat": self._mapping("bat", "bat"),
                "laser": self._mapping("laser", "laser"),
            }
        }

        give, receive, errors = scanner._build_dual_gate_items(listing, values, cash_catalog)

        self.assertEqual(errors, [])
        self.assertEqual(give[0]["rblx_slug"], "rblx-bat")
        self.assertEqual(give[0]["supreme_value"], 10)
        self.assertEqual(receive[0]["supreme_value"], 12)

    def test_duplicate_stack_quantity_is_preserved_for_supreme_total(self):
        listing = {
            "give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 3}],
            "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}],
        }
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", 4)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        cash_catalog = {
            "bloxswaps_exact_map": {
                "bat": self._mapping("bat", "bat"),
                "laser": self._mapping("laser", "laser"),
            }
        }

        give, receive, errors = scanner._build_dual_gate_items(listing, values, cash_catalog)

        self.assertEqual(errors, [])
        self.assertEqual(give[0]["quantity_min"], 3)
        self.assertEqual(give[0]["quantity_max"], 3)

    def test_missing_supreme_value_is_not_replaced_by_blended_or_secondary_value(self):
        listing = {
            "give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}],
            "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}],
        }
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", None)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        cash_catalog = {
            "bloxswaps_exact_map": {
                "bat": self._mapping("bat", "bat"),
                "laser": self._mapping("laser", "laser"),
            }
        }

        give, receive, errors = scanner._build_dual_gate_items(listing, values, cash_catalog)

        self.assertEqual(errors, [])
        self.assertIsNone(give[0]["supreme_value"])
        self.assertEqual(give[0]["rblx_value_status"], "not_listed")

    def test_crosswalk_mismatch_fails_closed(self):
        listing = {
            "give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}],
            "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}],
        }
        values = {
            "bat": {"variants": [self._variant("bat", "wrong-robase", "rblx-bat", 10)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        cash_catalog = {
            "bloxswaps_exact_map": {
                "bat": self._mapping("bat", "bat"),
                "laser": self._mapping("laser", "laser"),
            }
        }

        give, receive, errors = scanner._build_dual_gate_items(listing, values, cash_catalog)

        self.assertIsNone(give)
        self.assertIsNone(receive)
        self.assertIn("identity mismatch", errors[0])


if __name__ == "__main__":
    import unittest
    unittest.main()
