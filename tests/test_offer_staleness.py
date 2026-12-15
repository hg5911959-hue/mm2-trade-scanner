import unittest

from test_support import IsolatedDataTestCase
from tools.offer_staleness import (
    OLDER_OFFER_THRESHOLD_SECONDS,
    format_offer_staleness_note,
)


class OfferStalenessTests(IsolatedDataTestCase):
    def test_offer_just_below_threshold_has_no_warning(self):
        now = 2_000_000_000
        note = format_offer_staleness_note(
            {"posted_at": "2033-05-17T15:34:21Z"},
            now=now,
        )
        self.assertIsNone(note)

    def test_offer_at_threshold_gets_informational_warning(self):
        now = 2_000_000_000
        note = format_offer_staleness_note(
            {"posted_at": "2033-05-17T15:33:20Z"},
            now=now,
        )
        self.assertEqual(
            note,
            "⚠️ OLDER OFFER · feed timestamp is 12h 00m old — "
            "confirm availability before trading.",
        )
        self.assertEqual(
            now - 1_999_956_800,
            OLDER_OFFER_THRESHOLD_SECONDS,
        )

    def test_missing_malformed_and_future_timestamps_are_not_guessed(self):
        now = 2_000_000_000
        for listing in (
            {},
            {"posted_at": ""},
            {"posted_at": "not-a-date"},
            {"posted_at": "2033-05-18T03:38:21Z"},
        ):
            with self.subTest(listing=listing):
                self.assertIsNone(format_offer_staleness_note(listing, now=now))

    def test_scanner_first_seen_is_never_used_as_posted_time_fallback(self):
        now = 2_000_000_000
        listing = {
            "first_seen_at_utc": "2020-01-01T00:00:00Z",
            "scanner_first_seen_at_utc": "2020-01-01T00:00:00Z",
        }
        self.assertIsNone(format_offer_staleness_note(listing, now=now))

    def test_invalid_clock_and_threshold_fail_closed(self):
        listing = {"posted_at": "2020-01-01T00:00:00Z"}
        for invalid_now in (True, float("nan"), float("inf"), "bad"):
            with self.subTest(now=invalid_now):
                self.assertIsNone(format_offer_staleness_note(listing, now=invalid_now))
        for invalid_threshold in (True, 0, -1, 366 * 24 * 60 * 60, 12.0):
            with self.subTest(threshold=invalid_threshold):
                self.assertIsNone(
                    format_offer_staleness_note(
                        listing,
                        now=2_000_000_000,
                        threshold_seconds=invalid_threshold,
                    )
                )


if __name__ == "__main__":
    unittest.main()
