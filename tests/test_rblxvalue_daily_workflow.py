"""Regression guards for the RBLXValue daily collector's shared request budget."""

from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "rblxvalue-daily-history.yml"
COLLECTOR = ROOT / "tools" / "rblxvalue_daily.py"


class RBLXValueDailyWorkflowBudgetTests(IsolatedDataTestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.collector = COLLECTOR.read_text(encoding="utf-8")

    def test_schedule_polls_metadata_every_six_hours_and_only_paginates_new_source_versions(self):
        schedule = self.workflow.split("on:", 1)[1].split("permissions:", 1)[0]
        self.assertIn('- cron: "15 */6 * * *"', schedule)
        self.assertNotIn('cron: "15 12 * * *"', schedule)
        self.assertNotIn('cron: "15 0 * * *"', schedule)
        self.assertIn('"scheduled_runs_per_day":4', self.workflow)
        self.assertIn('"scheduled_utc_times":["00:15","06:15","12:15","18:15"]', self.workflow)
        self.assertIn('"scheduled_algeria_times":["01:15","07:15","13:15","19:15"]', self.workflow)
        self.assertIn("source unchanged", self.collector)
        self.assertIn("skipping item pagination", self.collector)

    def test_budget_is_restored_and_validated_before_any_api_request(self):
        restore = self.workflow.index("- name: Restore and validate rolling RBLXValue request budget")
        fetch = self.workflow.index("- name: Fetch RBLXValue API dataset")
        self.assertLess(restore, fetch)
        self.assertIn("data/rblxvalue_request_budget.json", self.workflow[restore:fetch])
        self.assertIn("data/api_key_blocked.json", self.workflow[restore:fetch])
        self.assertIn("restored persistent credential circuit breaker", self.workflow[restore:fetch])
        self.assertIn("--api-safety-only", self.workflow[restore:fetch])
        self.assertIn("request_timestamps_epoch", self.workflow[restore:fetch])
        self.assertIn("request_workflows", self.workflow[restore:fetch])
        self.assertIn('"limit": 60', self.workflow[restore:fetch])
        self.assertIn('RBLXVALUE_DAILY_REQUEST_LIMIT: "60"', self.workflow)
        self.assertNotIn('RBLXVALUE_DAILY_REQUEST_LIMIT: "30"', self.workflow)

    def test_every_http_attempt_is_reserved_before_network_io(self):
        reserve = self.collector.index("rblxvalue_guard.reserve_request(")
        request = self.collector.index("with API_OPENER.open(Request(url, headers=headers)")
        self.assertLess(reserve, request)
        self.assertIn('workflow="RBLXValue Daily Weapon History"', self.collector)
        self.assertIn("raise_for_key_error(", self.collector)
        self.assertIn("mark_key_success(", self.collector)
        self.assertIn("API_OPENER.open(", self.collector)
        self.assertIn("RBLXVALUE_DAILY_REQUEST_LIMIT: \"60\"", self.workflow)

    def test_workflow_only_budget_policy_edits_do_not_trigger_an_immediate_collection(self):
        self.assertIn('paths:\n      - "tools/rblxvalue_daily.py"', self.workflow)
        self.assertNotIn('.github/workflows/rblxvalue-daily-history.yml"\n      - "tools/rblxvalue_daily.py"', self.workflow)
        self.assertIn("workflow-only budget edits", self.workflow)

    def test_request_budget_artifact_is_uploaded_even_after_collection_failure(self):
        step = self.workflow.index("- name: Upload API safety ledger even if collection fails")
        end = self.workflow.index("- name: Upload validated snapshot", step)
        block = self.workflow[step:end]
        self.assertIn("if: always()", block)
        self.assertIn("name: rblxvalue-request-budget", block)
        self.assertIn("data/rblxvalue_request_budget.json", block)
        self.assertIn("data/api_key_blocked.json", block)

    def test_separate_no_secret_job_persists_and_validates_the_budget(self):
        start = self.workflow.index("  persist-budget:")
        end = self.workflow.index("  archive:", start)
        block = self.workflow[start:end]
        self.assertIn("needs: collect", block)
        self.assertIn("if: always()", block)
        self.assertIn("contents: write", block)
        self.assertIn("actions/download-artifact", block)
        self.assertIn("--api-safety-only", block)
        self.assertIn('if [ -f "$breaker" ]; then', block)
        self.assertIn('cp "$breaker" /tmp/rblxvalue-budget-check/', block)
        self.assertNotIn("RBLXVALUE_API_KEY", block)
        self.assertIn("git push origin HEAD:robase-daily-history", block)
        self.assertIn("api_key_blocked.json", block)
        self.assertIn("git rm -f --ignore-unmatch data/api_key_blocked.json", block)
        self.assertIn("for attempt in 1 2 3", block)
        self.assertIn("git reset --hard refs/remotes/origin/robase-daily-history", block)

    def test_snapshot_archive_waits_for_successful_budget_persistence(self):
        start = self.workflow.index("  archive:")
        block = self.workflow[start:]
        self.assertIn("needs: [collect, persist-budget]", block)
        self.assertIn("needs.persist-budget.result == 'success'", block)

    def test_archive_job_rejects_obsolete_supreme_production_policy(self):
        archive = self.workflow.split("  archive:", 1)[1]
        self.assertIn('policy = latest.get("policy") or {}', archive)
        self.assertIn("expected_production_policy = (", archive)
        self.assertIn(
            '"value_source_b (Supreme) is used only for the item-value non-loss "',
            archive,
        )
        self.assertIn(
            '"eligibility gate alongside Chroma 7d cash profit; it is never used "',
            archive,
        )
        self.assertIn('"to calculate cash prices or cash profit"', archive)
        self.assertIn("policy.get(\"production\") != expected_production_policy", archive)
        self.assertIn("Refusing snapshot without the Supreme non-loss gate policy", archive)

    def test_persisted_http_403_reemits_manual_reminder_until_owner_confirms_ad_view(self):
        reminder = self.workflow.split(
            "- name: Re-emit manual renewal reminder for a persisted HTTP 403 breaker", 1
        )[1].split("- name:", 1)[0]
        clear = self.workflow.index("- name: Clear HTTP 403 breaker after confirmed manual ad renewal")
        reemit = self.workflow.index("- name: Re-emit manual renewal reminder for a persisted HTTP 403 breaker")
        fetch = self.workflow.index("- name: Fetch RBLXValue API dataset")
        self.assertLess(clear, reemit)
        self.assertLess(reemit, fetch)
        self.assertIn("inputs.confirm_ad_renewal", reminder)
        self.assertIn('state.get("reason") != "HTTP 403"', reminder)
        self.assertIn("write_ad_renewal_marker()", reminder)
        self.assertIn("data/api_key_blocked.json", self.workflow)
        self.assertIn("data/rblxvalue_ad_renewal_required.json", self.workflow)

    def test_manual_ad_confirmation_clears_only_http_403_breaker_before_collection(self):
        dispatch = self.workflow.split("  workflow_dispatch:", 1)[1].split("  # Run once", 1)[0]
        self.assertIn("confirm_ad_renewal:", dispatch)
        self.assertIn("default: false", dispatch)
        step = self.workflow.split(
            "- name: Clear HTTP 403 breaker after confirmed manual ad renewal", 1
        )[1].split("- name:", 1)[0]
        fetch = self.workflow.index("- name: Fetch RBLXValue API dataset")
        clear = self.workflow.index("- name: Clear HTTP 403 breaker after confirmed manual ad renewal")
        self.assertLess(clear, fetch)
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.confirm_ad_renewal", step)
        self.assertIn('state.get("reason") != "HTTP 403"', step)
        self.assertIn('path.unlink()', step)
        self.assertIn("Rolling request budget is preserved", step)
        self.assertIn("confirm_ad_renewal=true", self.workflow)
        self.assertIn("No ad clicks are automated", self.workflow)

    def test_ad_renewal_gate_sends_manual_telegram_notice_without_automating_ads(self):
        upload = self.workflow.index("- name: Upload ad-renewal marker for manual-action notification")
        self.assertIn("if: always()", self.workflow[upload:upload + 500])
        self.assertIn("data/rblxvalue_ad_renewal_required.json", self.workflow[upload:upload + 700])

        notify = self.workflow.index("  notify-ad-renewal:")
        archive = self.workflow.index("  archive:", notify)
        block = self.workflow[notify:archive]
        self.assertIn("needs: collect", block)
        self.assertIn("needs.collect.result == 'failure'", block)
        self.assertIn("TELEGRAM_BOT_TOKEN", block)
        self.assertIn("TELEGRAM_CHAT_ID", block)
        self.assertIn("human ad view every 12 hours", block)
        self.assertIn("No ad clicks are automated", block)
        self.assertNotIn("RBLXVALUE_API_KEY", block)

    def test_budget_warning_delivery_runs_after_archive_without_api_secret(self):
        notify = self.workflow.split("  notify-budget-warning:", 1)[1]
        self.assertIn("needs: [collect, persist-budget, archive]", notify)
        self.assertIn("needs.persist-budget.result == 'success'", notify)
        self.assertIn("TELEGRAM_BOT_TOKEN", notify)
        self.assertIn("TELEGRAM_CHAT_ID", notify)
        self.assertNotIn("RBLXVALUE_API_KEY", notify)
        self.assertIn("data/rblxvalue_budget_warning.json", notify)
        self.assertIn("PYTHONPATH=main python main/tools/rblxvalue_budget_notify.py", notify)
        self.assertIn("persist-credentials: true", notify)

    def test_public_manifest_matches_the_supreme_non_loss_gate_policy(self):
        expected = (
            "Supreme via RBLXValue: value_source_b is used only for the item-value "
            "non-loss eligibility gate alongside Chroma.gg 7D cash profit; it never "
            "determines USD cash prices or profit; source attribution required"
        )
        self.assertIn(expected, self.workflow)
        self.assertIn(
            '"Supreme Values (exclusive item-value source; used only for the non-loss "',
            self.workflow,
        )
        self.assertIn(
            '"eligibility gate, never for USD cash pricing or profit)"',
            self.workflow,
        )
        self.assertIn(
            '"production":"value_source_b (Supreme) is used only for the item-value '
            'non-loss eligibility gate alongside Chroma 7d cash profit; it is never '
            'used to calculate cash prices or cash profit"',
            self.collector,
        )
        self.assertNotIn(
            "optional Telegram reference display only; no cash valuation or alert decisions",
            self.workflow,
        )
