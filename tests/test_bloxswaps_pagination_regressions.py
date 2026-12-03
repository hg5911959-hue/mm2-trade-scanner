from __future__ import annotations

from unittest.mock import patch

import scanner
from test_support import IsolatedDataTestCase


def incremental_state(*, seen=(), pending=(), watch=(), last_success=1_000.0):
    initial = scanner.InitialBloxSwapsFeed(
        html=None,
        initial_page={"meta": {"cursor": "cursor-1"}},
        initial_item_map={},
        raw_first_items=[],
        single_sided_ids=[],
        single_sided_count=0,
        first_listings=[],
        stats={},
    )
    with patch.object(
        scanner, "_last_successful_scan_timestamp", return_value=last_success
    ):
        state = scanner._new_incremental_feed_state(
            initial, True, set(seen), set(pending), set(watch)
        )
    return state, initial.initial_page


class BloxSwapsPaginationRegressionTests(IsolatedDataTestCase):
    def test_repeated_cursor_fails_closed_instead_of_looping_or_claiming_complete(self):
        state, initial_page = incremental_state()
        with (
            patch.object(
                scanner,
                "bloxswaps_api_get_json",
                return_value={"items": [], "meta": {"cursor": "cursor-1"}},
            ) as fetch,
        ):
            with self.assertRaisesRegex(RuntimeError, "Cursor repeated"):
                scanner._scan_incremental_cursor_pages(state, initial_page)

        fetch.assert_called_once_with(
            "/trade-posts",
            {"cursor": "cursor-1", "pageSize": scanner.BLOXSWAPS_PAGE_SIZE},
        )

    def test_page_limit_with_cursor_remaining_is_reported_incomplete(self):
        state, initial_page = incremental_state()
        with (
            patch.object(scanner, "MAX_FEED_PAGES", 2),
            patch.object(
                scanner,
                "bloxswaps_api_get_json",
                return_value={"items": [], "meta": {"cursor": "cursor-2"}},
            ) as fetch,
        ):
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(cursor, "cursor-2")
        self.assertEqual(state.pages_scanned, 2)
        self.assertEqual(fetch.call_count, 1)
        _, stats, _ = scanner._finalize_incremental_feed(
            state, {}, True, cursor
        )
        self.assertFalse(stats["pagination_complete"])
        self.assertEqual(stats["pagination_pages"], 2)

    def test_twenty_five_seen_posts_establish_boundary_and_stop_cursor_lookahead(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen)
        page = {
            "items": [{"id": item_id} for item_id in sorted(seen)],
            "meta": {"cursor": "cursor-2"},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", return_value=page
        ) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 1)
        self.assertTrue(state.boundary_reached)
        self.assertEqual(state.seen_streak, 25)
        self.assertEqual(cursor, "cursor-1")
        _, stats, _ = scanner._finalize_incremental_feed(
            state, {}, True, cursor
        )
        self.assertTrue(stats["pagination_complete"])
        self.assertTrue(stats["seen_boundary_reached"])

    def test_recently_refreshed_seen_post_resets_boundary_streak(self):
        seen = {f"seen-{index}" for index in range(24)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {"id": "recently-updated", "lastRefreshedAt": "1970-01-01T00:16:40Z"},
            ],
            "meta": {"cursor": None},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", return_value=page
        ):
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertIsNone(cursor)
        self.assertFalse(state.boundary_reached)
        self.assertEqual(state.seen_streak, 0)
        self.assertIn("recently-updated", state.discovered_ids)

    def test_pending_listing_is_not_skipped_after_seen_boundary(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, pending={"pending-1"})
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {"id": "pending-1"},
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", return_value=page
        ):
            scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertTrue(state.boundary_reached)
        self.assertIn("pending-1", state.pending_found_ids)
        self.assertNotIn("pending-1", state.pending_remaining)


if __name__ == "__main__":
    import unittest

    unittest.main()
