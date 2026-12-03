from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "watchdog-scheduler.yml"


class RBLXValueReferenceWatchdogTests(IsolatedDataTestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.job = cls.workflow.split("  recover-stale-rblxvalue-history:", 1)[1]

    def test_watchdog_runs_are_serialized_to_prevent_duplicate_recovery_dispatch(self):
        self.assertIn("group: mm2-watchdog-scheduler", self.workflow)
        self.assertIn("cancel-in-progress: false", self.workflow)

    def test_reference_recovery_is_least_privilege_and_has_no_api_secret(self):
        self.assertIn("needs: enable-schedules", self.workflow)
        self.assertIn("recover-stale-rblxvalue-history:", self.workflow)
        self.assertIn("actions: write", self.job)
        self.assertIn("contents: read", self.job)
        self.assertNotIn("RBLXVALUE_API_KEY", self.job)
        self.assertNotIn("secrets.", self.job)

    def test_active_or_manually_disabled_workflows_are_never_dispatched(self):
        self.assertIn("disabled_manually)", self.job)
        self.assertIn("respecting manual disable", self.job)
        self.assertIn("status != \"completed\"", self.job)
        self.assertIn("already queued or active; no duplicate dispatch", self.job)
        self.assertLess(self.job.index("active_count="), self.job.index("gh api --method POST"))

    def test_recovery_requires_stale_success_and_twelve_hour_dispatch_cooldown(self):
        self.assertIn("success_age_minutes\" -lt 900", self.job)
        self.assertIn("dispatch_age_minutes\" -lt 720", self.job)
        self.assertIn("15-hour refresh window", self.job)
        self.assertIn("12-hour cooldown", self.job)

    def test_budget_is_loaded_from_archive_and_fails_closed_below_thirty_requests(self):
        self.assertIn("ref=robase-daily-history", self.job)
        self.assertIn("rblxvalue_request_budget.json", self.job)
        self.assertIn("rolling", self.job)
        self.assertIn("limit - len(active)", self.job)
        self.assertIn("remaining_budget\" -lt 30", self.job)
        self.assertIn("refusing recovery dispatch", self.job)

    def test_manual_dispatch_uses_the_main_branch_workflow_endpoint(self):
        self.assertIn('gh api --method POST "/repos/$GITHUB_REPOSITORY/actions/workflows/$workflow_id/dispatches" -f ref=main', self.job)

    def test_watchdog_shell_script_has_valid_bash_syntax(self):
        import subprocess
        import textwrap

        script = self.job.split("        run: |", 1)[1].lstrip()
        result = subprocess.run(
            ["bash", "-n"],
            input=textwrap.dedent(script),
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
