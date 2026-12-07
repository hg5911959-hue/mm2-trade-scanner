"""Regression tests for issue #329 (authoritative-source identity invariant).

Pet records whose slug/name collide with Knife/Gun records must never be
coerced into weapons; missing/conflicting types fail closed. The module under
test is pure: no I/O, no data writes.
"""
import unittest

from tools.identity_invariant import (
    ACCEPTED,
    REJECTED,
    classify_authoritative_type,
    filter_crosswalk,
    guard_cross_source_mapping,
)


def weapon(kind="knife", category="godly"):
    return {"type": kind, "category": category, "name": "Laser"}


def pet():
    return {"type": "pet", "name": "Laser"}


class ClassifyTests(unittest.TestCase):
    def test_weapon_and_non_weapon_classification(self):
        self.assertEqual(classify_authoritative_type(weapon()), "weapon")
        self.assertEqual(classify_authoritative_type(weapon(kind="gun")), "weapon")
        self.assertEqual(classify_authoritative_type(pet()), "non_weapon")
        self.assertEqual(classify_authoritative_type({"type": ""}), "unknown")
        self.assertEqual(classify_authoritative_type({}), "unknown")
        self.assertEqual(classify_authoritative_type(None), "unknown")


class GuardTests(unittest.TestCase):
    def test_pet_slug_collision_never_becomes_weapon(self):
        # Pet named/slugged identically to a knife in the secondary source.
        decision = guard_cross_source_mapping(
            pet(), {"type": "knife", "category": "godly"}
        )
        self.assertEqual(decision["decision"], REJECTED)
        self.assertIn("non-weapon", decision["reason"])

    def test_pet_is_not_tricked_by_secondary_weapon_name_match(self):
        decision = guard_cross_source_mapping(
            {"type": "pet", "name": "Bat"}, {"type": "gun", "name": "Bat"}
        )
        self.assertEqual(decision["decision"], REJECTED)

    def test_missing_authoritative_type_fails_closed(self):
        decision = guard_cross_source_mapping(
            {"name": "Mystery"}, {"type": "knife"}
        )
        self.assertEqual(decision["decision"], REJECTED)
        self.assertIn("no type", decision["reason"])

    def test_missing_proposed_type_fails_closed(self):
        decision = guard_cross_source_mapping(weapon(), {"name": "Laser"})
        self.assertEqual(decision["decision"], REJECTED)

    def test_weapon_type_conflict_is_rejected_not_coerced(self):
        decision = guard_cross_source_mapping(
            weapon(kind="knife"), {"type": "gun", "category": "godly"}
        )
        self.assertEqual(decision["decision"], REJECTED)
        self.assertIn("type conflict", decision["reason"])

    def test_compatible_weapon_mapping_is_accepted(self):
        decision = guard_cross_source_mapping(
            weapon(kind="knife", category="godly"),
            {"type": "knife", "category": "godly"},
        )
        self.assertEqual(decision["decision"], ACCEPTED)

    def test_classic_to_vintage_alias_is_accepted(self):
        decision = guard_cross_source_mapping(
            weapon(kind="knife", category="classic"),
            {"type": "knife", "category": "vintage"},
        )
        self.assertEqual(decision["decision"], ACCEPTED)

    def test_category_conflict_is_rejected(self):
        decision = guard_cross_source_mapping(
            weapon(kind="knife", category="godly"),
            {"type": "knife", "category": "rare"},
        )
        self.assertEqual(decision["decision"], REJECTED)
        self.assertIn("category conflict", decision["reason"])

    def test_secondary_non_weapon_cannot_downgrade_a_weapon(self):
        decision = guard_cross_source_mapping(
            weapon(kind="gun"), {"type": "pet", "category": "godly"}
        )
        self.assertEqual(decision["decision"], REJECTED)

    def test_malformed_inputs_fail_closed(self):
        self.assertEqual(
            guard_cross_source_mapping(weapon(), None)["decision"], REJECTED
        )
        self.assertEqual(
            guard_cross_source_mapping(weapon(), "knife")["decision"], REJECTED
        )


class FilterCrosswalkTests(unittest.TestCase):
    def test_valid_and_pet_rows_are_separated_with_reasons(self):
        rows = [
            {"authoritative": weapon(), "proposed": {"type": "knife", "category": "godly"}},
            {"authoritative": pet(), "proposed": {"type": "knife", "category": "godly"}},
            {"authoritative": weapon(kind="gun"), "proposed": {"type": "knife", "category": "godly"}},
        ]
        accepted, rejected = filter_crosswalk(rows)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 2)
        reasons = " ".join(entry["reason"] for entry in rejected)
        self.assertIn("non-weapon", reasons)
        self.assertIn("type conflict", reasons)

    def test_malformed_row_is_rejected(self):
        accepted, rejected = filter_crosswalk(["not-a-dict", None])
        self.assertEqual(accepted, [])
        self.assertEqual(len(rejected), 2)


if __name__ == "__main__":
    unittest.main()