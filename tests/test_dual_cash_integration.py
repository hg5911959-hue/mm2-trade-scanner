from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from unittest.mock import patch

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
            "stability": "Stable",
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
        self.assertEqual(receive[0]["stability"], "Stable")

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

    def _cash_result(self, profit=2.0):
        return {
            "listing": {"posted_at": "2026-12-06T07:00:00Z"},
            "cash_profit_worst": profit,
            "cash_profit_best": profit,
            "cash_price_basis": "chromas.gg Price (7d)",
            "cash_estimate_only": False,
            "manual_review": False,
            "give_total_max": 10.0,
        }

    def _cash_prices(self):
        verified_at = datetime.now(timezone.utc).isoformat()
        return {
            slug: {
                "tier": "robase",
                "status": "verified",
                "selected_marketplace": "chromas.gg",
                "price_sample_count": 3,
                "price_window_days": 7,
                "verified_at_utc": verified_at,
            }
            for slug in ("bat", "laser")
        }

    def test_live_wrapper_requires_supreme_and_cash_gates_together(self):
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
            },
            "items_by_slug": self._cash_prices(),
        }
        with patch.object(scanner, "evaluate_cash_listing_robase_only", return_value=(self._cash_result(2.0), [])):
            result, missing = scanner.evaluate_dual_cash_listing(
                listing, values, cash_catalog, datetime.now(ZoneInfo("Africa/Algiers")).date().isoformat()
            )
        self.assertEqual(missing, [])
        self.assertTrue(result["dual_gate_eligible"])
        self.assertEqual(result["supreme_given"], 10)
        self.assertEqual(result["supreme_received"], 12)

    def test_live_wrapper_rejects_received_stability_below_stable(self):
        listing = {"give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}], "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}]}
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", 10)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        values["laser"]["variants"][0]["stability"] = "Fluctuating"
        cash_catalog = {"bloxswaps_exact_map": {"bat": self._mapping("bat", "bat"), "laser": self._mapping("laser", "laser")}, "items_by_slug": self._cash_prices()}
        with patch.object(scanner, "evaluate_cash_listing_robase_only", return_value=(self._cash_result(2.0), [])):
            result, missing = scanner.evaluate_dual_cash_listing(listing, values, cash_catalog, datetime.now(ZoneInfo("Africa/Algiers")).date().isoformat())
        self.assertEqual(missing, [])
        self.assertFalse(result["dual_gate_eligible"])
        self.assertIn("Stability below Stable", result["dual_gate_reason"])

    def test_live_wrapper_ignores_given_side_stability(self):
        listing = {"give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}], "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}]}
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", 10)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 12)]},
        }
        values["bat"]["variants"][0]["stability"] = "Unstable"
        cash_catalog = {"bloxswaps_exact_map": {"bat": self._mapping("bat", "bat"), "laser": self._mapping("laser", "laser")}, "items_by_slug": self._cash_prices()}
        with patch.object(scanner, "evaluate_cash_listing_robase_only", return_value=(self._cash_result(2.0), [])):
            result, missing = scanner.evaluate_dual_cash_listing(listing, values, cash_catalog, datetime.now(ZoneInfo("Africa/Algiers")).date().isoformat())
        self.assertEqual(missing, [])
        self.assertTrue(result["dual_gate_eligible"])

    def test_live_wrapper_rejects_supreme_loss_even_when_cash_profit_passes(self):
        listing = {
            "give_items": [{"name": "Bat", "catalog_slug": "bat", "quantity": 1}],
            "receive_items": [{"name": "Laser", "catalog_slug": "laser", "quantity": 1}],
        }
        values = {
            "bat": {"variants": [self._variant("bat", "bat", "rblx-bat", 12)]},
            "laser": {"variants": [self._variant("laser", "laser", "rblx-laser", 10)]},
        }
        cash_catalog = {
            "bloxswaps_exact_map": {
                "bat": self._mapping("bat", "bat"),
                "laser": self._mapping("laser", "laser"),
            },
            "items_by_slug": self._cash_prices(),
        }
        with patch.object(scanner, "evaluate_cash_listing_robase_only", return_value=(self._cash_result(5.0), [])):
            result, missing = scanner.evaluate_dual_cash_listing(
                listing, values, cash_catalog, datetime.now(ZoneInfo("Africa/Algiers")).date().isoformat()
            )
        self.assertEqual(missing, [])
        self.assertFalse(result["dual_gate_eligible"])
        self.assertEqual(result["dual_gate_reason"], "Supreme value loss")

    def test_telegram_cash_alert_displays_supreme_totals_after_gate_passes(self):
        listing = {"source": "bloxswaps", "valuation_mode": "cash"}
        message = scanner.format_trade_message(
            listing,
            10.0,
            ["Bat x1 — $10.00"],
            12.0,
            ["Laser x1 — $12.00"],
            2.0,
            dual_gate={
                "dual_gate_eligible": True,
                "supreme_given": 10,
                "supreme_received": 12,
            },
        )
        self.assertIn("SUPREME VALUE (RBLXValue): 10 → 12", message)

    def test_dual_qualification_cannot_pass_without_supreme_gate(self):
        with patch.object(scanner, "qualifies_cash", return_value=True):
            self.assertFalse(scanner.qualifies_dual_cash({"dual_gate_eligible": False}))
            self.assertFalse(scanner.qualifies_dual_cash({}))
            self.assertTrue(scanner.qualifies_dual_cash({"dual_gate_eligible": True}))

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
