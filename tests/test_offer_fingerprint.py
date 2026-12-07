"""Regression tests for issue #332.

A timestamp-only ``posted_at`` refresh must not resend an unchanged Cash
alert; only a material offer change may re-qualify and re-alert. The module
under test is pure, so these tests write nothing and touch no data files.
"""
import unittest

from tools.offer_fingerprint import (
    MATERIAL_CHANGE,
    NEW,
    UNKNOWN,
    UNCHANGED,
    offer_fingerprint,
    realert_decision,
)


def listing(trade_id="1", give=None, receive=None, posted_at=None):
    return {
        "id": trade_id,
        "posted_at": posted_at,
        "give": give if give is not None else [{"name": "Bat", "quantity": 1}],
        "receive": (
            receive
            if receive is not None
            else [{"name": "Chroma Seer", "quantity": 1}]
        ),
    }


class OfferFingerprintTests(unittest.TestCase):
    def test_timestamp_only_refresh_yields_identical_fingerprint(self):
        before = listing(posted_at="2026-12-06T00:00:00Z")
        after = listing(posted_at="2026-12-07T12:00:00Z")
        self.assertEqual(offer_fingerprint(before), offer_fingerprint(after))
        self.assertEqual(
            realert_decision(
                offer_fingerprint(before), offer_fingerprint(after)
            ),
            UNCHANGED,
        )

    def test_quantity_change_is_material(self):
        before = offer_fingerprint(listing())
        after = offer_fingerprint(
            listing(give=[{"name": "Bat", "quantity": 2}])
        )
        self.assertIsNotNone(before)
        self.assertIsNotNone(after)
        self.assertNotEqual(before, after)
        self.assertEqual(
            realert_decision(before, after), MATERIAL_CHANGE
        )

    def test_item_reorder_is_not_material(self):
        base = listing(
            give=[
                {"name": "Bat", "quantity": 1},
                {"name": "Flame", "quantity": 2},
            ]
        )
        reordered = listing(
            give=[
                {"name": "Flame", "quantity": 2},
                {"name": "Bat", "quantity": 1},
            ]
        )
        self.assertEqual(
            offer_fingerprint(base), offer_fingerprint(reordered)
        )

    def test_name_case_and_whitespace_do_not_change_substance(self):
        base = listing(give=[{"name": "Bat", "quantity": 1}])
        variant = listing(give=[{"name": "  bat  ", "quantity": 1}])
        self.assertEqual(offer_fingerprint(base), offer_fingerprint(variant))

    def test_uncertain_quantity_fails_closed(self):
        self.assertIsNone(
            offer_fingerprint(
                listing(give=[{"name": "Bat", "quantity": None}])
            )
        )
        self.assertIsNone(offer_fingerprint(listing(give=[{"name": "Bat"}])))
        self.assertIsNone(offer_fingerprint(listing(trade_id="")))
        self.assertIsNone(offer_fingerprint(None))

    def test_decision_matrix_is_fail_closed(self):
        fingerprint = offer_fingerprint(listing())
        # Genuinely new listing (no prior record): normal first-alert path.
        self.assertEqual(realert_decision(None, fingerprint), NEW)
        # Both sides un-fingerprintable: never guess, never resend.
        self.assertEqual(realert_decision(None, None), UNKNOWN)
        # Prior existed but current cannot be fingerprinted: fail closed.
        self.assertEqual(realert_decision(fingerprint, None), UNKNOWN)
        # Non-string garbage is unknown, never an exception.
        self.assertEqual(realert_decision(123, fingerprint), UNKNOWN)

    def test_duplicate_quantities_are_respected(self):
        doubled = listing(
            give=[{"name": "Bat", "quantity": 1}, {"name": "Bat", "quantity": 1}]
        )
        single = listing(give=[{"name": "Bat", "quantity": 1}])
        self.assertNotEqual(
            offer_fingerprint(doubled), offer_fingerprint(single)
        )

    def test_different_trade_ids_do_not_collide(self):
        self.assertNotEqual(
            offer_fingerprint(listing(trade_id="1")),
            offer_fingerprint(listing(trade_id="2")),
        )


if __name__ == "__main__":
    unittest.main()