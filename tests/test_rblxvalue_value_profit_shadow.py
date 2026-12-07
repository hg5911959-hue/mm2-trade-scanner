import json
from datetime import datetime
import tempfile
import unittest
from test_support import IsolatedDataTestCase
from pathlib import Path

from tools.rblxvalue_value_profit_shadow import load_values_from_snapshot
import scanner


def sample_row(index, **overrides):
    row = {
        "snapshot_date": "2026-11-25",
        "robase_slug": f"weapon-{index}",
        "robase_name": f"Weapon {index}",
        "bloxswaps_slug": f"weapon-{index}",
        "item_type": "knife",
        "item_rarity": "godly",
        "is_chroma": False,
        "rblxvalue_slug": f"rblx-weapon-{index}",
        "rblxvalue_name": f"Weapon {index}",
        "category": "godly",
        "api_type": "knife",
        "value": 999,
        "value_source_a": 888,
        "value_source_b": 123,
        "stability": "Stable",
        "demand": 5,
        "rarity": 4,
        "range": None,
        "status": "matched",
        "item_last_updated": "2026-11-25 12:02:35",
    }
    row.update(overrides)
    return row


def snapshot(rows):
    return {
        "schema_version": 1,
        "source": "RBLXValue official API v2",
        "source_fields": {
            "value": "RBLXValue blended estimate (not used for trade pricing)",
            "value_source_a": "MM2Values (not used for trade pricing)",
            "value_source_b": "Supreme Values (exclusive item-value source; used only for the non-loss eligibility gate, never for USD cash pricing or profit)",
            "stability": "RBLXValue",
            "demand": "RBLXValue",
            "rarity": "RBLXValue",
            "range": "RBLXValue metadata; not used for trade-price bounds",
        },
        "third_party_authorization": {
            "source": "Supreme Values",
            "authorization_date": "2026-11-26",
            "authorized_scope": "Extract, process, and display authorized MM2 data with attribution",
            "attribution": "Supreme Values (supremevalues.com)",
        },
        "policy": {
            "production": (
                "value_source_b (Supreme) is used only for the item-value non-loss "
                "eligibility gate alongside Chroma 7d cash profit; it is never used "
                "to calculate cash prices or cash profit"
            ),
        },
        "snapshot_date": "2026-11-25",
        "dataset_last_updated": "2026-11-25 12:02:35",
        "expected_weapons": 214,
        "items": rows,
    }


class RblxValueValueProfitShadowTests(IsolatedDataTestCase):
    def write_snapshot(self, data):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "snapshot.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_uses_supreme_source_b_only_and_exact_bloxswaps_slug(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["items"][0]["identity_method"] = "explicit_verified_alias"
        values, summary = load_values_from_snapshot(self.write_snapshot(data), today="2026-11-25")
        variant = values["weapon 0"]["variants"][0]
        self.assertEqual(variant["value"], 123)
        self.assertEqual(variant["raw_source_value"], 123)
        self.assertEqual(variant["secondary_value"], 888)
        self.assertEqual(variant["rblxvalue_value"], 999)
        self.assertEqual(variant["slug"], "weapon-0")
        self.assertEqual(summary["supreme_numeric"], 214)
        self.assertEqual(summary["api_requests"], 0)
        self.assertEqual(summary["explicit_verified_aliases"], 1)

    def test_legacy_trade_price_source_label_is_rejected(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["source_fields"]["value_source_b"] = "Supreme Values (exclusive trade-price source)"
        with self.assertRaisesRegex(ValueError, "Supreme non-loss-only item-value source"):
            load_values_from_snapshot(self.write_snapshot(data), today="2026-11-25")

    def test_missing_supreme_value_never_falls_back_to_other_sources(self):
        rows = [sample_row(i) for i in range(214)]
        rows[0].update({"value_source_b": None, "value": 500, "value_source_a": 400})
        values, summary = load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")
        self.assertIsNone(values["weapon 0"]["variants"][0]["value"])
        self.assertEqual(summary["supreme_numeric"], 213)

    def test_supreme_price_ignores_provider_range_and_uses_scalar_value_only(self):
        rows = [sample_row(i) for i in range(214)]
        rows[0]["range"] = "100-200"
        values, _ = load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")
        variant = values["weapon 0"]["variants"][0]
        self.assertEqual(variant["value"], 123)
        self.assertEqual(variant["value_min"], 123)
        self.assertEqual(variant["value_max"], 123)
        self.assertEqual(variant["value_source"], "Supreme Values")
        self.assertEqual(variant["stability_source"], "RBLXValue")
        self.assertEqual(variant["demand_source"], "RBLXValue")
        self.assertEqual(variant["rarity_source"], "RBLXValue")

    def test_generic_blended_value_is_never_accepted_as_supreme_price(self):
        value, status = scanner._supreme_numeric_value({
            "value": 999,
            "rblxvalue_value": 999,
            "secondary_value": 888,
        })
        self.assertIsNone(value)
        self.assertEqual(status, "not_numeric")

    def test_explicit_supreme_source_value_wins_over_generic_value(self):
        value, status = scanner._supreme_numeric_value({
            "value": 999,
            "raw_source_value": 123,
        })
        self.assertEqual(value, 123)
        self.assertEqual(status, "numeric")

    def test_missing_stability_is_preserved_as_missing(self):
        rows = [sample_row(i) for i in range(214)]
        rows[0]["stability"] = None
        values, summary = load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")
        self.assertIsNone(values["weapon 0"]["variants"][0]["stability"])
        self.assertEqual(summary["stability_available"], 213)

    def test_duplicate_names_keep_separate_exact_variants(self):
        rows = [sample_row(i) for i in range(214)]
        rows[1].update({"robase_name": "Weapon 0", "rblxvalue_name": "Weapon 0", "bloxswaps_slug": "other-weapon"})
        values, _ = load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")
        self.assertEqual(len(values["weapon 0"]["variants"]), 2)
        self.assertIsNone(values["weapon 0"]["value"])

    def test_missing_authorization_metadata_fails_closed(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data.pop("third_party_authorization")
        with self.assertRaisesRegex(ValueError, "authorization and attribution metadata"):
            load_values_from_snapshot(self.write_snapshot(data), today="2026-11-25")

    def test_wrong_attribution_fails_closed(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["third_party_authorization"]["attribution"] = "Unknown source"
        with self.assertRaisesRegex(ValueError, "authorization and attribution metadata"):
            load_values_from_snapshot(self.write_snapshot(data), today="2026-11-25")

    def test_recent_previous_day_snapshot_is_allowed_only_with_fresh_fetch_time(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["fetched_at_utc"] = "2026-11-26T00:10:00Z"
        values, summary = load_values_from_snapshot(
            self.write_snapshot(data),
            today="2026-11-27",
            allow_recent_snapshot=True,
            now=datetime.fromisoformat("2026-11-27T00:15:00+00:00"),
        )
        self.assertEqual(summary["snapshot_date"], "2026-11-25")
        self.assertEqual(summary["fetched_at_utc"], "2026-11-26T00:10:00Z")
        self.assertEqual(summary["supreme_numeric"], 214)

    def test_recent_snapshot_mode_rejects_archive_older_than_36_hours(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["fetched_at_utc"] = "2026-11-24T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "stale or future-dated"):
            load_values_from_snapshot(
                self.write_snapshot(data),
                today="2026-11-26",
                allow_recent_snapshot=True,
                now=datetime.fromisoformat("2026-11-26T13:00:00+00:00"),
            )

    def test_recent_snapshot_mode_rejects_snapshot_date_over_two_days_old(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["snapshot_date"] = "2026-11-23"
        data["fetched_at_utc"] = "2026-11-26T00:10:00Z"
        with self.assertRaisesRegex(ValueError, "stale or future-dated"):
            load_values_from_snapshot(
                self.write_snapshot(data),
                today="2026-11-26",
                allow_recent_snapshot=True,
                now=datetime.fromisoformat("2026-11-26T00:15:00+00:00"),
            )

    def test_recent_snapshot_mode_rejects_future_fetch_time(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["fetched_at_utc"] = "2026-11-26T01:00:00Z"
        with self.assertRaisesRegex(ValueError, "stale or future-dated"):
            load_values_from_snapshot(
                self.write_snapshot(data),
                today="2026-11-26",
                allow_recent_snapshot=True,
                now=datetime.fromisoformat("2026-11-26T00:00:00+00:00"),
            )

    def test_wrong_snapshot_date_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not today's"):
            load_values_from_snapshot(self.write_snapshot(snapshot([sample_row(i) for i in range(214)])), today="2026-11-26")

    def test_duplicate_identity_fails_closed(self):
        rows = [sample_row(i) for i in range(214)]
        rows[1]["robase_slug"] = rows[0]["robase_slug"]
        with self.assertRaisesRegex(ValueError, "duplicate ROBASE"):
            load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")

    def test_type_mismatch_fails_closed(self):
        rows = [sample_row(i) for i in range(214)]
        rows[0]["api_type"] = "gun"
        with self.assertRaisesRegex(ValueError, "type/category mismatch"):
            load_values_from_snapshot(self.write_snapshot(snapshot(rows)), today="2026-11-25")

    def test_incomplete_snapshot_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "exactly 214"):
            load_values_from_snapshot(self.write_snapshot(snapshot([sample_row(i) for i in range(213)])), today="2026-11-25")

    def test_obsolete_cash_only_policy_fails_closed(self):
        data = snapshot([sample_row(i) for i in range(214)])
        data["policy"]["production"] = (
            "optional Telegram reference display only; never used for cash valuation"
        )
        with self.assertRaisesRegex(ValueError, "does not authorize the Supreme non-loss gate"):
            load_values_from_snapshot(self.write_snapshot(data), today="2026-11-25")


if __name__ == "__main__":
    unittest.main()

