import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_support import IsolatedDataTestCase
import scanner
from tools.unmatched_registry import prune_stale_unmatched_names


class UnmatchedNameRegistryTests(IsolatedDataTestCase):
    def test_rejection_reasons_are_not_recorded_as_item_names(self):
        missing = [
            "wildcard requests are not exact ROBASE-only offers",
            "wildcards or incomplete trade sides are not eligible",
            "Ajouts/Offres wildcards or incomplete trade sides are not eligible",
            "one side has no items",
            "quantity uncertain",
            "received-side value-weighted Demand is low",
            "Drool has no numeric Supreme value",
            "Brew has no numeric Supreme value",
            "Emberknife",
            "Candy",
        ]
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=True),
            ["Emberknife", "Candy"],
        )

    def test_transient_robase_freshness_failures_are_not_identity_gaps(self):
        missing = [
            "Laser (ROBASE price not freshly verified)",
            "Cane (cash price missing)",
            "Ghost (cash price expired)",
            "Chroma Sweet (cash price low sample: 2; minimum 3 completed sales)",
            "Shadow (cash price unavailable: no eligible chromas.gg sales in the last 7 days)",
            "Phaser (cash price unverified)",
            "Unknown Knife",
        ]
        self.assertEqual(
            scanner.unmatched_names_from_missing(missing, cash_mode=True),
            ["Cane", "Ghost", "Chroma Sweet", "Shadow", "Phaser", "Unknown Knife"],
        )
        # The ROBASE freshness suppression is specific to the cash path.
        self.assertIn(
            "Laser",
            scanner.unmatched_names_from_missing(
                ["Laser (ROBASE price not freshly verified)"],
                cash_mode=False,
            ),
        )


    def test_wildcard_rejection_reasons_are_filtered_in_legacy_mode_too(self):
        self.assertEqual(
            scanner.unmatched_names_from_missing(
                [
                    "wildcard requests are not exact ROBASE-only offers",
                    "received-side value-weighted Demand is low",
                    "Drool has no numeric Supreme value",
                    "Embergun",
                ],
                cash_mode=False,
            ),
            ["Embergun"],
        )

    def test_stale_registry_entries_are_pruned_without_touching_active_or_invalid_rows(self):
        now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
        state = {
            "old": {"name": "Old item", "last_seen_at": (now - timedelta(days=15)).isoformat()},
            "active": {"name": "Active item", "last_seen_at": (now - timedelta(days=2)).isoformat()},
            "boundary": {"name": "Boundary item", "last_seen_at": (now - timedelta(days=14)).isoformat()},
            "invalid": {"name": "Invalid timestamp", "last_seen_at": "not-a-date"},
            "missing": {"name": "Missing timestamp"},
            "naive": {"name": "Naive timestamp", "last_seen_at": "2026-11-01T00:00:00"},
        }

        retained, removed = prune_stale_unmatched_names(state, now=now, retention_days=14)

        self.assertEqual(removed, ["old"])
        self.assertNotIn("old", retained)
        self.assertEqual(retained["active"], state["active"])
        self.assertEqual(retained["boundary"], state["boundary"])
        self.assertEqual(retained["invalid"], state["invalid"])
        self.assertEqual(retained["missing"], state["missing"])
        self.assertEqual(retained["naive"], state["naive"])

    def test_scan_maintenance_prunes_stale_registry_without_new_unmatched_names(self):
        now = datetime.now(timezone.utc)
        data_dir = Path("data")
        data_dir.mkdir(parents=True, exist_ok=True)
        registry = {
            "stale": {
                "name": "Old diagnostic item",
                "first_seen_at": (now - timedelta(days=20)).isoformat(),
                "last_seen_at": (now - timedelta(days=15)).isoformat(),
                "occurrences": 2,
            },
            "active": {
                "name": "Active diagnostic item",
                "first_seen_at": (now - timedelta(days=2)).isoformat(),
                "last_seen_at": (now - timedelta(days=1)).isoformat(),
                "occurrences": 1,
            },
        }
        scanner.atomic_write_text(
            scanner.UNMATCHED_FILE,
            json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        )

        removed = scanner.prune_unmatched_name_registry()

        persisted = json.loads(Path(scanner.UNMATCHED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(removed, 1)
        self.assertEqual(set(persisted), {"active"})

    def test_scan_maintenance_clears_names_now_resolved_by_exact_tradable_weapon_mapping(self):
        data_dir = Path("data")
        data_dir.mkdir(parents=True, exist_ok=True)
        recent_seen_at = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        registry = {
            "gingerscope": {"name": "Gingerscope", "last_seen_at": recent_seen_at},
            "orange-seer": {"name": "Orange Seer", "last_seen_at": recent_seen_at},
            "pet-name": {"name": "Pet Name", "last_seen_at": recent_seen_at},
            "not-tradable": {"name": "Not Tradable", "last_seen_at": recent_seen_at},
            "still-unknown": {"name": "Still Unknown", "last_seen_at": recent_seen_at},
        }
        scanner.atomic_write_text(
            scanner.UNMATCHED_FILE,
            json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        )
        cash_catalog = {
            "items_by_slug": {
                "gingerscope": {"name": "Gingerscope"},
                "orange-seer": {"name": "Orange Seer"},
                "pet-name": {"name": "Pet Name"},
                "not-tradable": {"name": "Not Tradable"},
            },
            "bloxswaps_exact_map": {
                "gingerscope": {
                    "robase_slug": "gingerscope",
                    "bloxswaps_type": "gun",
                    "bloxswaps_tradable": True,
                },
                "orange-seer": {
                    "robase_slug": "orange-seer",
                    "bloxswaps_type": "knife",
                    "bloxswaps_tradable": True,
                },
                "pet-name": {
                    "robase_slug": "pet-name",
                    "bloxswaps_type": "pet",
                    "bloxswaps_tradable": True,
                },
                "not-tradable": {
                    "robase_slug": "not-tradable",
                    "bloxswaps_type": "knife",
                    "bloxswaps_tradable": False,
                },
            },
        }

        removed = scanner.prune_unmatched_name_registry(cash_catalog)

        persisted = json.loads(Path(scanner.UNMATCHED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(removed, 2)
        self.assertEqual(set(persisted), {"pet-name", "not-tradable", "still-unknown"})

    def test_corrupt_diagnostic_registry_does_not_block_scan_maintenance(self):
        data_dir = Path("data")
        data_dir.mkdir(parents=True, exist_ok=True)
        path = Path(scanner.UNMATCHED_FILE)
        path.write_text("{not valid json", encoding="utf-8")

        self.assertEqual(scanner.prune_unmatched_name_registry(), 0)
        self.assertEqual(path.read_text(encoding="utf-8"), "{not valid json")

    def test_corrupt_diagnostic_registry_does_not_block_offer_evaluation(self):
        data_dir = Path("data")
        data_dir.mkdir(parents=True, exist_ok=True)
        path = Path(scanner.UNMATCHED_FILE)
        path.write_text("{not valid json", encoding="utf-8")

        self.assertEqual(scanner.record_unmatched_names(["New Knife"]), [])
        self.assertEqual(path.read_text(encoding="utf-8"), "{not valid json")

    def test_unmatched_registry_retention_requires_safe_configuration(self):
        now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            prune_stale_unmatched_names({}, now=now, retention_days=0)
        with self.assertRaises(ValueError):
            prune_stale_unmatched_names({}, now=datetime(2026, 11, 28, 12), retention_days=14)
