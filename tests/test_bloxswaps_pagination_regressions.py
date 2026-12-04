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

    def test_boundary_unverified_posts_enter_priority_pending_queue(self):
        seen_ads = set()
        pending_ids = {}
        pending_schedule = {}
        with (
            patch.object(scanner, "save_pending_ids") as save_pending,
            patch.object(scanner, "save_pending_recheck_schedule") as save_schedule,
            patch.object(scanner, "save_seen_ads") as save_seen,
        ):
            scanner._reconcile_feed_pending_state(
                {"boundary_unverified_ids": ["unknown-timestamp-post"]},
                seen_ads,
                pending_ids,
                pending_schedule,
            )

        self.assertIn("unknown-timestamp-post", pending_ids)
        self.assertEqual(
            pending_schedule["unknown-timestamp-post"]["reason"],
            "feed_timestamp_missing",
        )
        save_pending.assert_called_once()
        save_schedule.assert_called_once()
        save_seen.assert_not_called()
        self.assertIn(
            "feed_timestamp_missing",
            scanner.PRIORITY_PENDING_REASONS,
        )

    def test_existing_pending_schedule_reason_is_persisted_when_reclassified(self):
        pending_ids = {"unknown-timestamp-post": 900.0}
        pending_schedule = {
            "unknown-timestamp-post": {
                "attempts": 2,
                "next_check_at": 1_100.0,
                "reason": "legacy_unclassified",
            }
        }
        with (
            patch.object(scanner, "save_pending_ids") as save_pending,
            patch.object(scanner, "save_pending_recheck_schedule") as save_schedule,
        ):
            scanner._reconcile_feed_pending_state(
                {"boundary_unverified_ids": ["unknown-timestamp-post"]},
                set(),
                pending_ids,
                pending_schedule,
            )

        self.assertEqual(
            pending_schedule["unknown-timestamp-post"]["reason"],
            "feed_timestamp_missing",
        )
        self.assertEqual(pending_schedule["unknown-timestamp-post"]["attempts"], 2)
        save_pending.assert_not_called()
        save_schedule.assert_called_once()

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

    def test_twenty_five_seen_posts_scan_exactly_one_lookahead_page(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen)
        pages = [
            {
                "items": [{"id": item_id} for item_id in sorted(seen)],
                "meta": {"cursor": "cursor-2"},
            },
            {"items": [], "meta": {"cursor": "cursor-3"}},
        ]
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=pages
        ) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(state.boundary_reached)
        self.assertEqual(state.seen_streak, 25)
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)
        self.assertEqual(state.pages_scanned, 3)
        self.assertEqual(cursor, "cursor-2")
        _, stats, _ = scanner._finalize_incremental_feed(
            state, {}, True, cursor
        )
        self.assertTrue(stats["pagination_complete"])
        self.assertTrue(stats["seen_boundary_reached"])
        self.assertEqual(stats["boundary_lookahead_pages_scanned"], 1)

    def test_boundary_lookahead_is_bounded_and_collects_new_recent_posts(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        first_page = {
            "items": [{"id": item_id} for item_id in sorted(seen)],
            "meta": {"cursor": "cursor-2"},
        }
        lookahead_page = {
            "items": [{"id": "new-in-lookahead", "createdAt": "1970-01-01T00:16:40Z"}],
            "meta": {"cursor": "cursor-3"},
        }
        with (
            patch.object(
                scanner, "bloxswaps_api_get_json",
                side_effect=[first_page, lookahead_page],
            ) as fetch,
            patch.object(scanner, "_api_post_is_single_sided", return_value=True),
        ):
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(cursor, "cursor-2")
        self.assertIn("new-in-lookahead", state.discovered_ids)
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)

    def test_new_post_after_seen_boundary_with_recent_timestamp_is_discovered(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {"id": "new-after-boundary", "lastRefreshedAt": "1970-01-01T00:16:40Z"},
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with (
            patch.object(scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch,
            patch.object(scanner, "_api_post_is_single_sided", return_value=True),
        ):
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(cursor, "cursor-2")
        self.assertTrue(state.boundary_reached)
        self.assertIn("new-after-boundary", state.discovered_ids)
        self.assertEqual(state.boundary_unverified_ids, set())
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)

    def test_recent_created_at_overrides_stale_last_refreshed_at_after_boundary(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {
                    "id": "created-recently-refreshed-stale",
                    "lastRefreshedAt": "1970-01-01T00:15:00Z",
                    "createdAt": "1970-01-01T00:16:40Z",
                },
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with (
            patch.object(scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch,
            patch.object(scanner, "_api_post_is_single_sided", return_value=True),
        ):
            scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertIn("created-recently-refreshed-stale", state.discovered_ids)
        self.assertEqual(state.boundary_unverified_ids, set())
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)

    def test_new_post_without_timestamp_after_seen_boundary_is_deferred(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {"id": "unknown-timestamp-post"},
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(cursor, "cursor-2")
        self.assertTrue(state.boundary_reached)
        self.assertNotIn("unknown-timestamp-post", state.discovered_ids)
        self.assertEqual(state.boundary_unverified_ids, {"unknown-timestamp-post"})
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)
        _, stats, _ = scanner._finalize_incremental_feed(state, {}, True, cursor)
        self.assertEqual(stats["boundary_unverified_ids"], ["unknown-timestamp-post"])

    def test_pending_direct_lookup_rechecks_timestamp_missing_boundary_post(self):
        state, _ = incremental_state(pending={"unknown-timestamp-post"})
        with patch.object(scanner, "_api_post_is_single_sided", return_value=True):
            scanner._consume_incremental_post(
                state, {"id": "unknown-timestamp-post"}, compare_html=False
            )

        self.assertIn("unknown-timestamp-post", state.discovered_ids)
        self.assertIn("unknown-timestamp-post", state.pending_found_ids)
        self.assertNotIn("unknown-timestamp-post", state.pending_remaining)
        self.assertEqual(state.boundary_unverified_ids, set())

    def test_stale_timestamp_after_seen_boundary_is_not_requeued(self):
        seen = {f"seen-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen, last_success=1_000.0)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen)),
                {"id": "old-post", "lastRefreshedAt": "1970-01-01T00:15:00Z"},
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch:
            scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertNotIn("old-post", state.discovered_ids)
        self.assertEqual(state.boundary_unverified_ids, set())
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)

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
            scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch:
            scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(state.boundary_reached)
        self.assertIn("pending-1", state.pending_found_ids)
        self.assertNotIn("pending-1", state.pending_remaining)
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)


    def test_duplicate_ids_across_cursor_pages_are_counted_once(self):
        state, initial_page = incremental_state()
        pages = [
            {"items": [{"id": "duplicate-1"}], "meta": {"cursor": "cursor-2"}},
            {
                "items": [{"id": "duplicate-1"}, {"id": "new-2"}],
                "meta": {"cursor": None},
            },
        ]
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=pages
        ) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertIsNone(cursor)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(state.api_posts_scanned, 3)
        self.assertEqual(state.discovered_ids, ["duplicate-1", "new-2"])
        self.assertEqual(state.candidate_count, 2)
        self.assertEqual(state.duplicate_raw_feed_records, 1)

    def test_empty_intermediate_page_does_not_terminate_cursor_walk(self):
        state, initial_page = incremental_state()
        pages = [
            {"items": [], "meta": {"cursor": "cursor-2"}},
            {"items": [{"id": "arrived-after-empty-page"}], "meta": {"cursor": None}},
        ]
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=pages
        ) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertIsNone(cursor)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(state.pages_scanned, 3)  # Includes the initial RSC page.
        self.assertIn("arrived-after-empty-page", state.discovered_ids)

    def test_feed_reorder_resets_seen_streak_before_accepting_boundary(self):
        seen_before = {f"before-{index}" for index in range(24)}
        seen_after = {f"after-{index}" for index in range(25)}
        state, initial_page = incremental_state(seen=seen_before | seen_after)
        page = {
            "items": [
                *({"id": item_id} for item_id in sorted(seen_before)),
                {"id": "new-post-interleaved-by-feed-reorder"},
                *({"id": item_id} for item_id in sorted(seen_after)),
            ],
            "meta": {"cursor": "cursor-2"},
        }
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=[
                page, {"items": [], "meta": {"cursor": "cursor-3"}}
            ]) as fetch:
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(state.boundary_reached)
        self.assertEqual(state.seen_streak, 25)
        self.assertIn("new-post-interleaved-by-feed-reorder", state.discovered_ids)
        self.assertEqual(cursor, "cursor-2")
        self.assertEqual(state.boundary_lookahead_pages_scanned, 1)

    def test_new_listing_returned_on_later_cursor_page_is_not_missed(self):
        state, initial_page = incremental_state()
        pages = [
            {"items": [{"id": "first-page-new"}], "meta": {"cursor": "cursor-2"}},
            {"items": [{"id": "posted-during-pagination"}], "meta": {"cursor": None}},
        ]
        with patch.object(
            scanner, "bloxswaps_api_get_json", side_effect=pages
        ):
            cursor = scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertIsNone(cursor)
        self.assertEqual(
            state.discovered_ids, ["first-page-new", "posted-during-pagination"]
        )

    def test_expired_cursor_response_fails_closed(self):
        state, initial_page = incremental_state()
        with patch.object(
            scanner,
            "bloxswaps_api_get_json",
            return_value={"error": "Cursor expired"},
        ):
            with self.assertRaisesRegex(RuntimeError, "invalid page structure"):
                scanner._scan_incremental_cursor_pages(state, initial_page)

    def test_interrupted_cursor_request_propagates_without_claiming_completion(self):
        state, initial_page = incremental_state()
        with patch.object(
            scanner,
            "bloxswaps_api_get_json",
            side_effect=TimeoutError("upstream request interrupted"),
        ):
            with self.assertRaisesRegex(TimeoutError, "interrupted"):
                scanner._scan_incremental_cursor_pages(state, initial_page)

        self.assertEqual(state.pages_scanned, 1)  # The initial RSC page is already counted.
        self.assertFalse(state.boundary_reached)


if __name__ == "__main__":
    import unittest

    unittest.main()
