from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import scanner
from test_support import IsolatedDataTestCase
from tools.supreme_telegram_info import load_telegram_market_info


def make_snapshot():
    rows = []
    for index in range(214):
        rows.append({
            "bloxswaps_slug": f"weapon-{index}",
            "robase_name": f"Weapon {index}",
            "value": 9999 + index,
            "value_source_a": 8888 + index,
            "value_source_b": 160 + index,
            "stability": "Stable" if index != 1 else None,
            "status": "matched" if index < 158 else "matched_missing_blended_value",
        })
    return {
        "schema_version": 1,
        "source": "RBLXValue official API v2",
        "source_fields": {
            "value_source_b": "Supreme Values (exclusive item-value source; used only for the non-loss eligibility gate, never for USD cash pricing or profit)",
            "stability": "RBLXValue",
        },
        "snapshot_date": "2026-11-27",
        "fetched_at_utc": "2026-11-27T05:12:48+00:00",
        "expected_weapons": 214,
        "items": rows,
    }


class SupremeTelegramInfoTests(IsolatedDataTestCase):
    def write_snapshot(self, snapshot):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "rblxvalue_latest.json"
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        return path

    def test_rejects_legacy_trade_price_source_label(self):
        data = make_snapshot()
        data["source_fields"]["value_source_b"] = "Supreme Values (exclusive trade-price source)"
        with self.assertRaisesRegex(ValueError, "Supreme non-loss-only item-value source"):
            load_telegram_market_info(
                self.write_snapshot(data),
                now=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
            )

    def test_loads_supreme_value_and_rblxvalue_stability_by_exact_slug(self):
        snapshot = make_snapshot()
        mapping, summary = load_telegram_market_info(
            self.write_snapshot(snapshot),
            now=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(mapping["weapon0"]["supreme_value"], 160)
        self.assertEqual(mapping["weapon1"]["supreme_value"], 161)
        self.assertEqual(mapping["weapon0"]["value_source"], "Supreme Values via RBLXValue")
        self.assertEqual(mapping["weapon0"]["stability_source"], "RBLXValue")
        self.assertIsNone(mapping["weapon1"]["stability"])
        self.assertEqual(mapping["weapon0"]["stability"], "Stable")
        self.assertEqual(summary["with_supreme_value"], 214)
        self.assertEqual(summary["with_stability"], 213)

    def test_stale_or_future_snapshot_is_rejected(self):
        snapshot = make_snapshot()
        for fetched in ("2026-11-25T00:00:00+00:00", "2026-11-28T00:00:00+00:00"):
            snapshot["fetched_at_utc"] = fetched
            with self.subTest(fetched=fetched), self.assertRaisesRegex(ValueError, "stale or future-dated"):
                load_telegram_market_info(
                    self.write_snapshot(snapshot),
                    now=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
                )

    def test_wrong_source_attribution_is_rejected(self):
        snapshot = make_snapshot()
        snapshot["source_fields"]["stability"] = "Supreme Values"
        with self.assertRaisesRegex(ValueError, "Stability field source"):
            load_telegram_market_info(
                self.write_snapshot(snapshot),
                now=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
            )

    def test_duplicate_slug_is_rejected(self):
        snapshot = make_snapshot()
        snapshot["items"][1]["bloxswaps_slug"] = snapshot["items"][0]["bloxswaps_slug"]
        with self.assertRaisesRegex(ValueError, "duplicate BloxSwaps slug"):
            load_telegram_market_info(
                self.write_snapshot(snapshot),
                now=datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc),
            )

    def test_telegram_market_info_displays_supreme_and_stability_by_exact_slug(self):
        listing = {
            "source": "bloxswaps",
            "valuation_mode": "cash",
            "give_items": [{"name": "Weapon 0", "catalog_slug": "weapon-0", "quantity": 1}],
            "receive_items": [{"name": "Weapon 1", "catalog_slug": "weapon-1", "quantity": 1}],
        }
        market_info = {
            "weapon0": {"name": "Weapon 0", "supreme_value": 160, "stability": "Stable"},
            "weapon1": {"name": "Weapon 1", "supreme_value": 161, "stability": None},
        }
        message = scanner.format_trade_message(
            listing, 2.5, ["Weapon 0 x1 — $2.50 each = $2.50 | Supreme: 160 · Stability: Stable"],
            5.0, ["Weapon 1 x1 — $5.00 each = $5.00 | Supreme: 161 · Stability: N/A"], 2.5,
            market_info=market_info,
        )
        self.assertIn("\n\n┌─ 💎 <b>SUPREME VALUE / REFERENCE INFO</b>", message)
        self.assertNotIn("\n\n\n┌─ 📊", message)
        self.assertIn("└ <i>RBLXValue reference info · Supreme value is used for the non-loss gate · received-item Stability gate is enforced</i>", message)
        self.assertIn("RBLXValue reference info", message)
        self.assertIn("Supreme <code>160</code>", message)
        self.assertIn("Stability <code>Stable</code>", message)
        self.assertIn("Stability <code>N/A</code>", message)
        self.assertEqual(message.count("Supreme <code>160</code>"), 1)
        self.assertEqual(message.count("Stability <code>Stable</code>"), 1)
        self.assertNotIn("Supreme: 160", message)
        self.assertNotIn("Stability: Stable", message)
        self.assertIn("EST. CASH PROFIT (after marketplace fee; before extra costs): +$2.5", message)
        self.assertNotIn("weapon-2", message)
        self.assertNotIn("RBLXValue/Supreme", message)

    def test_digest_keeps_reference_values_out_of_item_lines(self):
        listing = {
            "source": "bloxswaps",
            "valuation_mode": "cash",
            "give_items": [{"name": "Weapon 0", "catalog_slug": "weapon-0", "quantity": 1}],
            "receive_items": [{"name": "Weapon 1", "catalog_slug": "weapon-1", "quantity": 1}],
            "url": "https://bloxswaps.com/trade/test",
        }
        market_info = {
            "weapon0": {"name": "Weapon 0", "supreme_value": 160, "stability": "Stable"},
            "weapon1": {"name": "Weapon 1", "supreme_value": 161, "stability": None},
        }
        opportunity = {
            "listing": listing,
            "give_lines": ["Weapon 0 x1 — $2.50 each = $2.50 | Supreme: 160 · Stability: Stable"],
            "receive_lines": ["Weapon 1 x1 — $5.00 each = $5.00 | Supreme: 161 · Stability: N/A"],
            "give_total": 2.5,
            "receive_total": 5.0,
            "cash_profit_worst": 2.5,
            "difference": 2.5,
            "margin": 100.0,
        }
        message = scanner.format_opportunity_digest([opportunity], market_info=market_info)
        self.assertEqual(message.count("Supreme <code>160</code>"), 1)
        self.assertEqual(message.count("Stability <code>Stable</code>"), 1)
        self.assertNotIn("Supreme: 160", message)
        self.assertNotIn("Stability: Stable", message)
        self.assertIn("Supreme non-loss gate uses RBLXValue value_source_b only.", message)
        self.assertIn("SUPREME VALUE / REFERENCE INFO", message)
        self.assertIn("Supreme value is used for the non-loss gate", message)

    def test_missing_optional_market_info_does_not_change_cash_message(self):
        listing = {"source": "bloxswaps", "valuation_mode": "cash"}
        message = scanner.format_trade_message(
            listing, 2.5, ["Weapon 0 x1 — $2.50 each = $2.50"],
            5.0, ["Weapon 1 x1 — $5.00 each = $5.00"], 2.5,
        )
        self.assertNotIn("REFERENCE INFO ONLY", message)
        self.assertIn("EST. CASH PROFIT (after marketplace fee; before extra costs): +$2.5", message)


if __name__ == "__main__":
    unittest.main()
