import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_support import IsolatedDataTestCase
import scanner


class WatchStateCapacityTests(IsolatedDataTestCase):
    def test_load_watch_state_rejects_missing_created_timestamp_without_pruning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            original = {"ad-missing-time": {"updated_at": 1_000.0}}
            path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner.time, "time", return_value=1_000.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid timestamp"):
                    scanner.load_watch_state()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["ads"], original)

    def test_load_watch_state_rejects_non_finite_and_future_timestamps(self):
        invalid_entries = (
            {"created_at": float("nan"), "updated_at": 1_000.0},
            {"created_at": 1_001.0, "updated_at": 1_001.0},
            {"created_at": 999.0, "updated_at": 1_001.0},
            {"created_at": 999.0, "updated_at": 998.0},
            {"created_at": True, "updated_at": 999.0},
            {"created_at": 999.0, "updated_at": False},
        )
        for entry in invalid_entries:
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "watch_ads.json"
                original = {"ad-invalid-time": entry}
                path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
                original_text = path.read_text(encoding="utf-8")
                with (
                    patch.object(scanner, "WATCH_FILE", path),
                    patch.object(scanner.time, "time", return_value=1_000.0),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "boolean timestamp|future timestamp|non-finite|reversed"
                    ):
                        scanner.load_watch_state()
                self.assertEqual(path.read_text(encoding="utf-8"), original_text)

    def test_load_watch_state_rejects_whitespace_listing_ids_without_pruning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            original = {
                "ad-1": {"created_at": 900.0, "updated_at": 950.0},
                " ad-1 ": {"created_at": 900.0, "updated_at": 950.0},
            }
            path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
            original_text = path.read_text(encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner.time, "time", return_value=1_000.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid listing ID"):
                    scanner.load_watch_state()
            self.assertEqual(path.read_text(encoding="utf-8"), original_text)

    def test_save_watch_state_rejects_non_string_listing_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            original = {"ad-safe": {"created_at": 900.0, "updated_at": 950.0}}
            path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner.time, "time", return_value=1_000.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid listing ID"):
                    scanner.save_watch_state({
                        123: {"created_at": 900.0, "updated_at": 950.0}
                    })
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["ads"], original)

    def test_save_watch_state_rejects_corrupt_entry_without_overwriting_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            original = {"ad-safe": {"created_at": 900.0, "updated_at": 950.0}}
            path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner.time, "time", return_value=1_000.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid timestamp"):
                    scanner.save_watch_state({
                        "ad-safe": {"created_at": 900.0, "updated_at": 950.0},
                        "ad-corrupt": {"updated_at": 950.0},
                    })
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["ads"], original)

    def test_load_and_save_reject_invalid_system_clock_without_mutating_state(self):
        for invalid_now in (float("nan"), float("inf"), 0.0, -1.0):
            with self.subTest(now=invalid_now), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "watch_ads.json"
                original = {
                    "ad-safe": {"created_at": 900.0, "updated_at": 950.0}
                }
                path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
                original_text = path.read_text(encoding="utf-8")
                with (
                    patch.object(scanner, "WATCH_FILE", path),
                    patch.object(scanner.time, "time", return_value=invalid_now),
                ):
                    with self.assertRaisesRegex(RuntimeError, "System clock is invalid"):
                        scanner.load_watch_state()
                    with self.assertRaisesRegex(RuntimeError, "System clock is invalid"):
                        scanner.save_watch_state(original)
                self.assertEqual(path.read_text(encoding="utf-8"), original_text)

    def test_load_watch_state_prunes_only_valid_expired_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            now = 1_000_000.0
            entries = {
                "ad-expired": {
                    "created_at": now - scanner.WATCH_TTL_SECONDS - 1,
                    "updated_at": now - 1,
                },
                "ad-active": {"created_at": now - 10, "updated_at": now - 5},
            }
            path.write_text(json.dumps({"version": 1, "ads": entries}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner.time, "time", return_value=now),
            ):
                self.assertEqual(set(scanner.load_watch_state()), {"ad-active"})
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(stored["ads"]), {"ad-active"})

    def test_watch_capacity_is_aligned_with_seen_listing_capacity(self):
        self.assertEqual(scanner.MAX_WATCHED_ADS, scanner.MAX_SEEN_ADS)

    def test_save_watch_state_fails_closed_instead_of_evicting_old_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            original = {"old-a": {"created_at": 100.0, "updated_at": 100.0}}
            path.write_text(json.dumps({"version": 1, "ads": original}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner, "MAX_WATCHED_ADS", 2),
                patch.object(scanner.time, "time", return_value=1_000.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "refusing to evict unresolved listings"):
                    scanner.save_watch_state({
                        "old-a": {"created_at": 100.0, "updated_at": 100.0},
                        "old-b": {"created_at": 100.0, "updated_at": 101.0},
                        "new-c": {"created_at": 100.0, "updated_at": 102.0},
                    })
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(stored["ads"], original)

    def test_load_watch_state_fails_closed_instead_of_trimming_existing_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch_ads.json"
            entries = {
                f"ad-{index}": {"created_at": 1_000_000_000.0, "updated_at": 1_000_000_000.0 + index}
                for index in range(3)
            }
            path.write_text(json.dumps({"version": 1, "ads": entries}), encoding="utf-8")
            with (
                patch.object(scanner, "WATCH_FILE", path),
                patch.object(scanner, "MAX_WATCHED_ADS", 2),
                patch.object(scanner.time, "time", return_value=1_000_000_100.0),
            ):
                with self.assertRaisesRegex(RuntimeError, "refusing to evict unresolved listings"):
                    scanner.load_watch_state()
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(stored["ads"]), set(entries))


if __name__ == "__main__":
    unittest.main()
