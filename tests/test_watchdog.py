import json
import os
import unittest
from pathlib import Path
from test_support import IsolatedDataTestCase
from datetime import datetime, timezone
from unittest.mock import patch

import watchdog


TEST_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class WatchdogRepositoryTests(IsolatedDataTestCase):
    def test_active_run_lookup_checks_running_and_queued_scans(self):
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        running = {"workflow_runs": [{"id": 123, "status": "in_progress", "created_at": now, "head_branch": "main", "event": "schedule"}]}
        queued = {"workflow_runs": [{"id": 124, "status": "queued", "created_at": now, "head_branch": "main", "event": "schedule"}]}
        responses = [
            json.dumps(running).encode("utf-8"),
            json.dumps(running).encode("utf-8"),
            json.dumps(queued).encode("utf-8"),
            json.dumps(queued).encode("utf-8"),
        ]
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry", side_effect=responses,
        ) as request:
            age, run = watchdog.latest_active_scan_age_minutes("test-token")
        self.assertIsNotNone(age)
        self.assertIn(run["id"], {123, 124})
        self.assertEqual(request.call_count, 4)
        urls = [call.args[0].full_url for call in request.call_args_list]
        self.assertTrue(any("status=in_progress" in url for url in urls))
        self.assertTrue(any("status=queued" in url for url in urls))
        self.assertTrue(any("scan-scheduler.yml" in url for url in urls))
        self.assertTrue(any("scan.yml" in url for url in urls))
        self.assertTrue(all("example/mm2-test" in url for url in urls))

    def test_oldest_active_scan_is_used_to_detect_a_stuck_queue(self):
        old = "2026-11-13T00:00:00Z"
        recent = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        running = {"workflow_runs": [{"id": 123, "status": "in_progress", "created_at": old, "head_branch": "main", "event": "schedule"}]}
        queued = {"workflow_runs": [{"id": 124, "status": "queued", "created_at": recent, "head_branch": "main", "event": "schedule"}]}
        responses = [
            json.dumps(running).encode("utf-8"),
            json.dumps(running).encode("utf-8"),
            json.dumps(queued).encode("utf-8"),
            json.dumps(queued).encode("utf-8"),
        ]
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry", side_effect=responses,
        ):
            age, run = watchdog.latest_active_scan_age_minutes("test-token")
        self.assertGreater(age, 27)
        self.assertEqual(run["id"], 123)

    def test_missing_repository_environment_fails_clearly(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "GITHUB_REPOSITORY"):
                watchdog.latest_active_scan_age_minutes("test-token")

    def test_success_lookup_uses_completed_status_and_filters_conclusion(self):
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        payload = {"workflow_runs": [
            {"id": 1, "conclusion": "failure", "completed_at": now, "head_branch": "main", "event": "schedule"},
            {"id": 3, "conclusion": "success", "completed_at": now, "head_branch": "feature/pr", "event": "pull_request"},
            {"id": 2, "conclusion": "success", "completed_at": now, "head_branch": "main", "event": "schedule", "html_url": "https://github.com/example/run/2"},
        ]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry",
            side_effect=[
                json.dumps({"workflow_runs": []}).encode("utf-8"),
                json.dumps(payload).encode("utf-8"),
            ],
        ) as request:
            age, run = watchdog.latest_success_age_minutes("test-token")
        self.assertGreaterEqual(age, 0)
        self.assertEqual(run["id"], 2)
        self.assertEqual(request.call_count, 2)
        urls = [call.args[0].full_url for call in request.call_args_list]
        self.assertTrue(all("status=completed" in url for url in urls))
        self.assertTrue(any("scan-scheduler.yml" in url for url in urls))
        self.assertTrue(any("scan.yml" in url for url in urls))
        self.assertTrue(all("status=success" not in url for url in urls))

    def test_success_lookup_falls_back_to_updated_at_when_completed_at_is_omitted(self):
        old = "2026-11-13T22:00:00Z"
        new = "2026-11-13T23:59:00Z"
        payload = {"workflow_runs": [
            {"id": 1, "conclusion": "success", "updated_at": old, "head_branch": "main", "event": "schedule"},
            {"id": 2, "conclusion": "success", "updated_at": new, "head_branch": "main", "event": "workflow_dispatch", "html_url": "https://github.com/example/run/2"},
        ]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry",
            side_effect=[
                json.dumps(payload).encode("utf-8"),
                json.dumps({"workflow_runs": []}).encode("utf-8"),
            ],
        ):
            _, run = watchdog.latest_success_age_minutes("test-token")
        self.assertEqual(run["id"], 2)

    def test_success_lookup_uses_latest_completed_success(self):
        old = "2026-11-10T00:00:00Z"
        new = "2026-11-13T00:00:00Z"
        payload = {"workflow_runs": [
            {"id": 1, "conclusion": "success", "completed_at": old, "head_branch": "main", "event": "schedule"},
            {"id": 2, "conclusion": "success", "completed_at": new, "head_branch": "main", "event": "push"},
        ]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry",
            side_effect=[
                json.dumps(payload).encode("utf-8"),
                json.dumps({"workflow_runs": []}).encode("utf-8"),
            ],
        ):
            _, run = watchdog.latest_success_age_minutes("test-token")
        self.assertEqual(run["id"], 2)

    def test_no_successful_completed_run_fails_clearly(self):
        payload = {"workflow_runs": [{"id": 1, "conclusion": "cancelled", "completed_at": "2026-11-13T00:00:00Z", "head_branch": "main", "event": "schedule"}]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry",
            side_effect=[
                json.dumps(payload).encode("utf-8"),
                json.dumps(payload).encode("utf-8"),
            ],
        ):
            with self.assertRaisesRegex(RuntimeError, "no successful completed"):
                watchdog.latest_success_age_minutes("test-token")

    def test_success_lookup_ignores_pull_request_successes(self):
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        payload = {"workflow_runs": [
            {"id": 99, "conclusion": "success", "completed_at": now,
             "head_branch": "feature/pr", "event": "pull_request"},
        ]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/mm2-test"}), patch(
            "watchdog.scanner.request_with_retry",
            side_effect=[
                json.dumps(payload).encode("utf-8"),
                json.dumps({"workflow_runs": []}).encode("utf-8"),
            ],
        ):
            with self.assertRaisesRegex(RuntimeError, "no successful completed"):
                watchdog.latest_success_age_minutes("test-token")


class WatchdogPollingWindowTests(IsolatedDataTestCase):
    def test_workflow_run_checks_out_current_mainline_watchdog_code(self):
        workflow = (TEST_REPOSITORY_ROOT / ".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        self.assertRegex(
            workflow,
            r"(?ms)- name: Check out current mainline watchdog code\n"
            r"\s+uses: actions/checkout@[^\n]+\n"
            r"\s+with:\n\s+ref: main(?:\n|$)",
        )

    def test_stale_threshold_matches_faster_scan_schedule(self):
        self.assertFalse(watchdog.should_alert(19.9))
        self.assertFalse(watchdog.should_alert(20))
        self.assertFalse(watchdog.should_alert(24.9))
        self.assertFalse(watchdog.should_alert(29.9))
        self.assertTrue(watchdog.should_alert(30))
        self.assertTrue(watchdog.should_alert(34.9))
        self.assertFalse(watchdog.should_alert(35))

    def test_stale_alert_retries_after_active_run_suppression(self):
        self.assertTrue(watchdog.should_alert(60))
        self.assertTrue(watchdog.should_alert(64.9))
        self.assertFalse(watchdog.should_alert(65))


class WatchdogActiveRunGraceTests(IsolatedDataTestCase):
    def test_rechecks_active_scan_before_sending_stale_alert(self):
        active = {"id": 456, "created_at": datetime.now(timezone.utc).isoformat()}
        with patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}), patch(
            "watchdog.latest_active_scan_age_minutes",
            side_effect=[(None, None), (0.5, active)],
        ) as active_lookup, patch(
            "watchdog.latest_success_age_minutes",
            return_value=(30.3, {
                "id": 123,
                "event": "schedule",
                "head_branch": "main",
                "completed_at": "2026-12-23T00:00:00Z",
                "html_url": "https://github.com/example/run/123",
            }),
        ), patch("watchdog.scanner.send_telegram") as send:
            watchdog.main()
        self.assertEqual(active_lookup.call_count, 2)
        send.assert_not_called()

    def test_suppresses_alert_for_the_full_refresh_scan_and_persistence_window(self):
        self.assertTrue(watchdog.should_suppress_stale_success(44.9, {"id": 1}))
        self.assertFalse(watchdog.should_suppress_stale_success(45, {"id": 1}))

    def test_does_not_suppress_when_no_active_scan_exists(self):
        self.assertFalse(watchdog.should_suppress_stale_success(None, None))


if __name__ == "__main__":
    unittest.main()
