import unittest
from test_support import IsolatedDataTestCase
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WorkflowReliabilityTests(IsolatedDataTestCase):

    def test_telegram_connection_test_uses_real_newlines_in_html_message(self):
        workflow = (ROOT / ".github/workflows/telegram-test.yml").read_text(encoding="utf-8")
        self.assertIn('ALERT — TEST ONLY</b>\\n"', workflow)
        self.assertIn('DELIVERY CHECK</b>\\n\\n"', workflow)
        self.assertNotIn(r"\\n", workflow)

    def test_ci_linter_version_is_pinned(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        self.assertIn("ruff==0.17.5", workflow)

    def test_ci_runs_repository_wide_correctness_lint(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        self.assertIn("ruff check --select F .", workflow)

    def test_production_scanner_does_not_send_routine_scan_summaries_to_telegram(self):
        for name in ("scan.yml", "scan-core.yml"):
            workflow = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertNotIn('MM2_TELEGRAM_SCAN_SUMMARY: "true"', workflow)
            self.assertNotIn("MM2_TELEGRAM_SCAN_SUMMARY: 'true'", workflow)

    def test_ci_cancels_superseded_runs_for_the_same_pull_request(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        self.assertIn("group: mm2-tests-${{ github.event.pull_request.number || github.ref }}", workflow)
        self.assertIn("cancel-in-progress: true", workflow)
    def test_ci_hashes_every_data_file_around_both_suite_runs(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        self.assertIn("find data -type f -print0", workflow)
        self.assertIn('before_hash="$(data_hash)"', workflow)
        self.assertIn('after_hash="$(data_hash)"', workflow)
        self.assertIn('git status --porcelain data', workflow)

    def test_report_records_verified_baseline_and_unresolved_tag_operation(self):
        report = (ROOT / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("Historical pre-v13 baseline: **387 tests**", report)
        self.assertIn("1,181 tests passed twice", report)
        self.assertIn("MM2PROJECT_STATUS.md", report)
        self.assertIn("pre-v13", report)
        historical_report = (ROOT / "docs/archive/REPORT.md").read_text(encoding="utf-8")
        self.assertIn("Current integration has no tag creation operation", historical_report)
        status_pointer = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
        self.assertIn("MM2PROJECT_STATUS.md", status_pointer)
        self.assertNotIn("Release checkpoint", status_pointer)
        canonical = (ROOT / "MM2PROJECT_STATUS.md").read_text(encoding="utf-8")
        self.assertIn("canonical resume checkpoint", canonical)
        self.assertTrue((ROOT / "docs/archive/PROJECT_STATUS_HISTORY.md").is_file())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("[MM2PROJECT_STATUS.md](MM2PROJECT_STATUS.md)", readme)

    def test_operations_docs_only_reference_dispatch_events_with_workflow_listeners(self):
        operations = (ROOT / "docs/OPERATIONS.md").read_text(encoding="utf-8")
        workflow_dir = ROOT / ".github/workflows"
        workflows = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(workflow_dir.glob("*.yml"))
        )

        # If operational docs ever recommend repository_dispatch again, at
        # least one workflow must explicitly subscribe to that event.
        if "repository_dispatch" in operations:
            self.assertRegex(workflows, r"(?m)^  repository_dispatch:\s*(?:#.*)?$")

        self.assertIn(
            "/actions/workflows/scan-scheduler.yml/dispatches",
            operations,
        )
        self.assertIn('"ref":"main","inputs":{"dry_run":"false"}', operations)
        self.assertIn("Actions: Read and write only", operations)
        self.assertNotIn("Contents: read and write", operations)
        self.assertIn("mm2-trade-scanner-v2", operations)
        self.assertIn("independently verified", operations)
        self.assertNotIn("cron-job.org's secret configuration only", operations)

    def test_watchdog_reenables_all_scheduled_workflows_but_respects_manual_disable(self):
        watchdog = (ROOT / ".github/workflows/watchdog-scheduler.yml").read_text(encoding="utf-8")
        enable_job = watchdog.split("  enable-schedules:\n", 1)[1].split("  watchdog:\n", 1)[0]
        expected = (
            "scan-scheduler.yml",
            "watchdog-scheduler.yml",
            "rblxvalue-daily-history.yml",
            "robase-chromas-7d-refresh.yml",
            "robase-daily-history.yml",
            "weekly-report.yml",
            "keepalive.yml",
        )
        workflow_files = ROOT / ".github/workflows"
        scheduled = {
            path.name
            for path in workflow_files.glob("*.yml")
            if "  schedule:" in path.read_text(encoding="utf-8")
        }
        self.assertEqual(scheduled, set(expected))
        for name in expected:
            self.assertIn(name, enable_job)
        self.assertIn("disabled_inactivity)", enable_job)
        self.assertIn('gh api --method PUT "/repos/$GITHUB_REPOSITORY/actions/workflows/$workflow_id/enable"', enable_job)
        self.assertIn("disabled_manually)", enable_job)
        manual_branch = enable_job.split("disabled_manually)", 1)[1].split(";;", 1)[0]
        self.assertNotIn("/enable", manual_branch)
        self.assertIn("actions: write", watchdog.split("  enable-schedules:\n", 1)[1].split("  watchdog:\n", 1)[0])

    def test_scanner_is_reusable_and_scheduler_owns_the_cron(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_call:", workflow)
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertNotIn("  schedule:", workflow)
        self.assertNotIn("repository_dispatch:", workflow)
        self.assertIn("group: mm2-trade-scanner-v2", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn('          BLOXSWAPS_URL: "https://bloxswaps.com/trade-mm2?trade-type=P2P"\n', workflow)
        self.assertIn('          BLOXSWAPS_API_ONLY: "true"\n', workflow)
        self.assertIn('          MAX_PENDING_RECHECK_PER_SCAN: "50"\n', workflow)
        self.assertIn('          MAX_BACKLOG_RECHECK_PAGES: "25"\n', workflow)
        self.assertIn('          CASH_MIN_PROFIT_USD: "2.00"\n', workflow)
        self.assertIn('      CASH_FILTER: "true" # only fully priced, fresh ROBASE-verified offers are eligible\n', workflow)
        weekly = (ROOT / ".github/workflows/weekly-report.yml").read_text(encoding="utf-8")
        self.assertIn('      CASH_FILTER: "false" # weekly report is separate from the cash-first production scanner\n', weekly)
        self.assertIn("env.CASH_FILTER == '1' || env.CASH_FILTER == 'true'", workflow)
        self.assertNotIn("env.CASH_FILTER", weekly)
        self.assertNotIn("RBLXVALUE_META_POLL_ENABLED", workflow)
        self.assertIn('          MM2_SCAN_DURATION_SECONDS: "540"\n', workflow)
        self.assertIn('          MM2_SCAN_INTERVAL_SECONDS: "30"\n', workflow)
        self.assertIn('          MAX_ALERTS_PER_SCAN: "0" # 0 = send every qualified offer individually; throttle via ALERT_DELAY_SECONDS\n', workflow)
        scanner_source = (ROOT / "scanner.py").read_text(encoding="utf-8")
        cash_delivery = scanner_source.index("deliver_opportunity(result)")
        ranking = scanner_source.index("selected, digest_items = rank_and_split(opportunities, max_per_scan)")
        self.assertLess(cash_delivery, ranking)
        self.assertIn("listing_evaluation_and_immediate_delivery", scanner_source)
        self.assertIn('          MAX_BACKLOG_RECHECK_PAGES: "25"\n', workflow)
        self.assertIn('          BACKLOG_RECHECK_EVERY_CYCLES: "4"\n', workflow)
        self.assertNotIn('\n      MAX_PENDING_RECHECK_PER_SCAN:', workflow)
        self.assertIn("python tools/validate_state.py --directory state-artifact/data", workflow)
        restore = workflow.split("      - name: Restore durable state branch", 1)[1].split("      - name:", 1)[0]
        self.assertIn("set -euo pipefail", restore)
        self.assertIn("tar --exclude='data/cash_prices.csv' -x", restore)
        self.assertNotIn("git checkout -- data/cash_prices.csv", restore)
        weekly = (ROOT / ".github/workflows/weekly-report.yml").read_text(encoding="utf-8")
        self.assertIn("tar --exclude='data/cash_prices.csv' -x", weekly)
        artifact = workflow.split("      - name: Prepare state artifact", 1)[1].split("      - name:", 1)[0]
        self.assertIn("rm -f state-bundle/data/cash_prices.csv", artifact)
        self.assertIn('cron: "3-59/10 * * * *"', scheduler)
        self.assertIn('      - "scanner.py"\n', scheduler)
        self.assertIn('      - "tools/**"\n', scheduler)
        self.assertIn("workflow_dispatch:", scheduler)
        self.assertIn("uses: ./.github/workflows/scan.yml", scheduler)
        self.assertNotIn("secrets: inherit", scheduler)
        for secret in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "HEALTHCHECKS_PING_URL"):
            self.assertIn(f"{secret}: ${{{{ secrets.{secret} }}}}", scheduler)
        self.assertIn("contents: write", scheduler)
        self.assertIn("actions: read", scheduler)
        self.assertNotIn("workflow_run:", scheduler)
        self.assertNotIn("enable-schedules:", scheduler)



    def test_live_scan_scheduler_requires_fresh_offline_supreme_snapshot(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        gate = scheduler.split(
            "Require a fresh offline RBLXValue Supreme snapshot before live scan", 1
        )[1].split(
            "Ensure a fresh published chromas.gg 7D snapshot is available", 1
        )[0]
        self.assertIn("robase-daily-history", gate)
        self.assertIn("data/rblxvalue_latest.json", gate)
        self.assertIn("36 * 60 * 60", gate)
        self.assertIn("expected_weapons", gate)
        self.assertIn("214 weapon rows", gate)
        self.assertIn("Supreme non-loss-only", gate)
        self.assertIn("RBLXValue", gate)
        self.assertNotIn("RBLXVALUE_API_KEY", gate)
        self.assertNotIn("actions/workflows/", gate)
        price_gate = scheduler.split(
            "Ensure a fresh published chromas.gg 7D snapshot is available", 1
        )[1].split("  continue-scan-loop:", 1)[0]
        self.assertIn("if check_snapshot 1500; then", price_gate)
        self.assertIn("snapshot is older than 25 minutes", price_gate)
        self.assertIn("if check_snapshot 900; then", price_gate)
        self.assertIn("needs.refresh-robase-prices.result == 'failure'", scheduler)
        self.assertIn("needs.refresh-robase-prices.outputs.rblx_snapshot_fresh == 'true'", scheduler)
        self.assertIn("id: rblx-snapshot-gate", scheduler)
        self.assertIn('echo "fresh=true" >> "$GITHUB_OUTPUT"', scheduler)
        self.assertIn("needs.scan.result == 'skipped'", scheduler)

    def test_public_dashboard_history_is_persisted_and_exported_separately(self):
        scan = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        dashboard = (ROOT / ".github/workflows/dashboard-pages.yml").read_text(encoding="utf-8")
        scanner = (ROOT / "scanner.py").read_text(encoding="utf-8")
        for workflow in (scan, core):
            artifact = workflow.split("      - name: Prepare state artifact", 1)[1].split("      - name:", 1)[0]
            self.assertIn("rm -f state-bundle/data/market_history.sqlite3", artifact)
            self.assertNotIn("rm -f state-bundle/data/public_dashboard_history.sqlite3", artifact)
        self.assertIn("--database data/public_dashboard_history.sqlite3", dashboard)
        self.assertIn("verified=public_dashboard_history.sqlite3", scan)
        self.assertIn("PublicDashboardHistory", scanner)
        self.assertIn("public_history_store.record_listings(listings)", scanner)
        self.assertIn("public_history_store.record_opportunity(result)", scanner)

    def test_reusable_workflows_declare_explicit_optional_secrets(self):
        scan = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        watchdog = (ROOT / ".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        scan_call = scan.split("  workflow_call:", 1)[1].split("  workflow_dispatch:", 1)[0]
        watchdog_call = watchdog.split("  workflow_call:", 1)[1].split("  workflow_dispatch:", 1)[0]
        scan_secrets = (
            "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
            "HEALTHCHECKS_PING_URL",
        )
        for secret in scan_secrets:
            self.assertIn(f"{secret}:\n        required: false", scan_call)
        for secret in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            self.assertIn(f"{secret}:\n        required: false", watchdog_call)


    def test_rblxvalue_connection_test_uses_shared_budget_and_never_runs_on_push(self):
        workflow = (ROOT / ".github/workflows/rblxvalue-connection-test.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertNotIn("  push:", workflow)
        self.assertIn("if: false", workflow)
        self.assertIn("group: mm2-trade-scanner", workflow)
        self.assertIn("rblxvalue_guard.reserve_request(key=key)", workflow)
        self.assertIn("rblxvalue_guard.mark_key_success(key=key)", workflow)
        self.assertIn("if [ ! -f data/rblxvalue_request_budget.json ]; then", workflow)
        self.assertIn("python tools/validate_state.py --directory api-safety-check --api-safety-only", workflow)
        self.assertIn("Persist shared API safety ledger", workflow)
        self.assertIn("git push origin HEAD:state", workflow)
        self.assertNotIn("urllib.request.urlopen(request", workflow)


    def test_read_only_shadow_core_stays_identical_to_live_scan_job(self):
        live = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        live_job = live.split("  scan:\n", 1)[1].split("  persist-state:\n", 1)[0]
        core_job = core.split("  scan:\n", 1)[1]
        # The reusable core may add only explicit, read-only shadow inputs and
        # their restore step. Normalize those additions before checking that
        # the shared live scan implementation remains byte-for-byte equivalent.
        core_job = core_job.replace(
            "      CASH_FILTER: ${{ inputs.rblxvalue_value_profit_shadow && 'false' || 'true' }} # value-profit shadow is isolated from the production cash filter\n",
            '      CASH_FILTER: "true" # only fully priced, fresh ROBASE-verified offers are eligible\n',
        )
        core_job = core_job.replace(
            "      RBLXVALUE_VALUE_PROFIT_SHADOW_ENABLED: ${{ inputs.rblxvalue_value_profit_shadow && 'true' || 'false' }}\n"
            "      RBLXVALUE_DAILY_ARCHIVE_FILE: rblxvalue-archive/data/rblxvalue_latest.json\n",
            "",
        )
        core_job = core_job.replace(
            "        if: env.RBLXVALUE_VALUE_PROFIT_SHADOW_ENABLED != 'true'\n",
            "",
        )
        for extra_step, next_step in (
            ("      - name: Initialize isolated state for RBLXValue shadow\n", "      - name: Restore dedicated chromas.gg 7d price snapshot"),
            ("      - name: Restore RBLXValue daily snapshot for offline Value-profit shadow\n", "      - name: Run scanner preflight checks"),
        ):
            if extra_step in core_job:
                before, after = core_job.split(extra_step, 1)
                after = after.split(next_step, 1)[1]
                core_job = before + next_step + after
        core_job = core_job.replace(
            """          MIN_VALUE_DIFFERENCE: ${{ inputs.rblxvalue_value_profit_shadow && '2' || '0' }}
          MIN_PROFIT_PERCENT: ${{ inputs.rblxvalue_value_profit_shadow && '8' || '5' }}
          MIN_RECEIVE_DEMAND_SCORE: ${{ inputs.rblxvalue_value_profit_shadow && '5.0' || '4.0' }}
          MIN_RECEIVE_STABILITY_SCORE: ${{ inputs.rblxvalue_value_profit_shadow && '5.5' || '3.0' }}""",
            '          MIN_VALUE_DIFFERENCE: "0"\n          MIN_PROFIT_PERCENT: "5"',
        )
        core_job = core_job.replace(
            "PREFLIGHT_SEND_NOTICES: ${{ (inputs.dry_run || inputs.robase_daily_chart_shadow || inputs.rblxvalue_value_profit_shadow) && 'false' || 'true' }}",
            "PREFLIGHT_SEND_NOTICES: ${{ (inputs.dry_run || inputs.robase_daily_chart_shadow) && 'false' || 'true' }}",
        )
        core_job = core_job.replace(
            "DRY_RUN: ${{ (inputs.dry_run || inputs.robase_daily_chart_shadow || inputs.rblxvalue_value_profit_shadow) && 'true' || 'false' }}",
            "DRY_RUN: ${{ (inputs.dry_run || inputs.robase_daily_chart_shadow) && 'true' || 'false' }}",
        )
        self.assertEqual(live_job.strip(), core_job.strip())
        self.assertNotIn("persist-state:", core)

    def test_existing_supreme_shadow_is_manual_only_offline_and_secret_isolated(self):
        workflow = (ROOT / ".github/workflows/rblxvalue-value-profit-shadow.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertNotIn("workflow_run:", workflow)
        self.assertIn("Manual-only research", workflow)
        self.assertIn("dry_run: true", workflow)
        self.assertIn("rblxvalue_value_profit_shadow: true", workflow)
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        self.assertIn("cancel-in-progress: ${{ inputs.rblxvalue_value_profit_shadow }}", core)
        self.assertNotIn("  push:", workflow)
        self.assertIn("github.event_name == 'workflow_dispatch'", workflow)
        self.assertNotIn("github.event.workflow_run.conclusion", workflow)
        self.assertNotIn("secrets:", workflow)
        self.assertNotIn("TELEGRAM_", workflow)
        self.assertNotIn("HEALTHCHECKS_PING_URL", workflow)

    def test_rblxvalue_archive_rejects_mixed_or_unattributed_price_sources(self):
        workflow = (ROOT / ".github/workflows/rblxvalue-daily-history.yml").read_text(encoding="utf-8")
        self.assertIn('source_fields = latest.get("source_fields") or {}', workflow)
        self.assertIn('source_fields.get("value_source_b") != (', workflow)
        self.assertIn('"Supreme Values (exclusive item-value source; used only for the non-loss "', workflow)
        self.assertIn('"eligibility gate, never for USD cash pricing or profit)"', workflow)
        self.assertIn('for field in ("stability", "demand", "rarity"):', workflow)
        self.assertIn('if source_fields.get(field) != "RBLXValue":', workflow)
        self.assertIn('source_fields.get("range") != "RBLXValue metadata; not used for trade-price bounds"', workflow)

    def test_supreme_shadow_never_loads_or_mutates_production_dedupe_state(self):
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        restore = core.split("      - name: Restore durable state branch", 1)[1].split("      - name:", 1)[0]
        self.assertIn("if: env.RBLXVALUE_VALUE_PROFIT_SHADOW_ENABLED != 'true'", restore)
        isolated = core.split("      - name: Initialize isolated state for RBLXValue shadow", 1)[1].split("      - name:", 1)[0]
        self.assertIn("if: env.RBLXVALUE_VALUE_PROFIT_SHADOW_ENABLED == 'true'", isolated)
        self.assertIn("rm -rf data", isolated)
        self.assertIn("mkdir -p data", isolated)
        self.assertIn("python tools/validate_state.py --directory data", isolated)
        self.assertIn("production dedupe/watch state is not loaded or modified", isolated)

    def test_supreme_shadow_uses_conservative_value_and_market_quality_thresholds(self):
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        self.assertIn("MIN_VALUE_DIFFERENCE: ${{ inputs.rblxvalue_value_profit_shadow && '2' || '0' }}", core)
        self.assertIn("MIN_PROFIT_PERCENT: ${{ inputs.rblxvalue_value_profit_shadow && '8' || '5' }}", core)
        self.assertIn("MIN_RECEIVE_DEMAND_SCORE: ${{ inputs.rblxvalue_value_profit_shadow && '5.0' || '4.0' }}", core)
        self.assertIn("MIN_RECEIVE_STABILITY_SCORE: ${{ inputs.rblxvalue_value_profit_shadow && '5.5' || '3.0' }}", core)
        self.assertIn("inputs.rblxvalue_value_profit_shadow && 'mm2-supreme-value-shadow'", core)
        live = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn('CASH_MIN_PROFIT_USD: "2.00"', live)
        self.assertIn('CASH_MIN_MARGIN_PERCENT: "0.0"', live)
        self.assertIn('CASH_MIN_MARGIN_PERCENT: "0.0"', core)

    def test_existing_state_branch_is_validated_before_scanning(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        restore = workflow.split("      - name: Restore durable state branch", 1)[1].split("      - name:", 1)[0]
        self.assertIn("python tools/validate_state.py --directory data", restore)
        self.assertIn("python tools/validate_state.py --directory data", restore)

    def test_missing_dedicated_robase_branch_falls_back_without_using_stale_prices(self):
        for path in (".github/workflows/scan.yml", ".github/workflows/scan-core.yml"):
            workflow = (ROOT / path).read_text(encoding="utf-8")
            restore = workflow.split(
                "      - name: Restore dedicated chromas.gg 7d price snapshot", 1
            )[1].split("      - name:", 1)[0]
            self.assertIn("refs/heads/robase-prices", restore)
            self.assertIn("refs/heads/state", restore)
            self.assertIn('snapshot["last_refresh_status"] = "failed"', restore)
            self.assertIn('snapshot.get("catalog_expected_count") != 222', restore)
            self.assertIn("Each item must still pass its own freshness check", restore)
            self.assertIn("age > 30 * 60", restore)
            self.assertIn("partial_catalogue = True", restore)
            self.assertIn("except (TypeError, ValueError, OverflowError)", restore)
            self.assertIn('snapshot["last_refresh_status"] = "failed"', restore)
            history = workflow.split(
                "      - name: Archive one daily ROBASE rolling-sales snapshot", 1
            )[1].split("      - name:", 1)[0]
            self.assertIn('snapshot.get("last_refresh_status") != "success"', history)
            self.assertIn("Daily ROBASE history skipped", history)
            cleanup = workflow.split(
                "      - name: Prepare state artifact", 1
            )[1].split("      - name:", 1)[0]
            self.assertIn("refs/remotes/origin/robase-prices", cleanup)
            self.assertIn("Dedicated ROBASE snapshot is not published yet", cleanup)
            self.assertIn("rm -f state-bundle/data/robase_prices.json", cleanup)

    def test_manual_scan_dispatch_defaults_to_dry_run(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        dispatch = workflow.split("  workflow_dispatch:", 1)[1].split("permissions:", 1)[0]
        self.assertIn("default: true", dispatch)
        self.assertIn("default: true", scheduler)
        self.assertIn("dry_run: ${{ github.event_name == 'workflow_dispatch' && inputs.dry_run || false }}", scheduler)
        self.assertNotIn("verify_rblxvalue_key", scheduler)

    def test_successful_scan_requires_durable_state_before_continuation(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn("Require scanner state artifact after successful scan", workflow)
        self.assertIn("needs.scan.result == 'success' && steps.download.outcome != 'success'", workflow)
        self.assertIn("Verify successful scan timestamp is durable", workflow)
        self.assertIn("state-artifact/data/last_successful_scan.json", workflow)
        self.assertIn("refs/remotes/origin/state:data/last_successful_scan.json", workflow)
        self.assertIn("Durable last_successful_scan timestamp does not match", workflow)
        artifact = workflow.split("      - name: Prepare state artifact", 1)[1].split("      - name:", 1)[0]
        self.assertIn("state-bundle/data/history.csv", artifact)
        self.assertNotIn("rm -f state-bundle/data/alert_freshness.json", artifact)

    def test_api_safety_ledger_is_persisted_when_scan_fails_without_replacing_cache(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn("name: Upload API safety ledger", workflow)
        self.assertIn("--api-safety-only", workflow)
        self.assertIn("Persist API safety ledger after failed scan", workflow)
        self.assertIn("needs.scan.result != 'success'", workflow)
        self.assertIn("steps.persist-state.outcome == 'success'", workflow)
        self.assertIn("Persisted only validated API safety files", workflow)
        self.assertIn("hashFiles('api-safety-artifact/data/*.json') != ''", workflow)

    def test_failed_scan_checkpoint_persistence_is_allowlisted_and_never_seeds_state_branch(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn("Prepare failed-scan checkpoint artifact", workflow)
        self.assertIn("python tools/validate_state.py --directory checkpoint-artifact/data --checkpoints-only", workflow)
        self.assertIn("Prepare failed-scan checkpoint artifact", workflow)
        self.assertIn("Validate failed-scan checkpoints independently", workflow)
        self.assertIn("Persist validated dedupe checkpoints after failed scan", workflow)
        self.assertIn("needs.scan.result != 'success'", workflow)
        self.assertIn("tools.persist_failed_scan_checkpoints", workflow)
        persister = (ROOT / "tools/persist_failed_scan_checkpoints.py").read_text(encoding="utf-8")
        self.assertIn("missing_state_branch", persister)
        self.assertIn('"push", "origin", "HEAD:refs/heads/state"', persister)
        self.assertIn("checkpoint-persist-audit", persister)
        self.assertNotIn('"--force"', persister)
        self.assertNotIn("git checkout --orphan state-safety", workflow)
        checkpoint = workflow.split(
            "      - name: Prepare failed-scan checkpoint artifact", 1
        )[1].split("      - name:", 1)[0]
        for filename in (
            "alerted.json", "telegram_uncertain.json", "telegram_uncertain_context.json",
            "seen_ads.json", "pending_recheck.json", "pending_recheck_schedule.json",
            "first_seen_ads.json", "watch_ads.json", "maintenance_alerts.json", "alert_freshness.json",
        ):
            self.assertIn(filename, checkpoint)
        for forbidden in (
            "robase_price_history.json", "cash_price_snapshot.json", "bloxswaps_items.json",
            "rblxvalue_latest.json", "public_dashboard_history.sqlite3", "market_history.sqlite3",
            "metrics.json", "failure_state.json", "unmatched_names.json",
            "history.csv", "last_successful_scan.json", "discord_messages.json",
        ):
            self.assertNotIn(forbidden, checkpoint)

    def test_watchdog_restores_inactivity_disabled_scan_schedule_but_respects_manual_disable(self):
        scheduler = (ROOT / ".github/workflows/watchdog-scheduler.yml").read_text(encoding="utf-8")
        self.assertIn("actions: write", scheduler)
        self.assertIn("disabled_inactivity)", scheduler)
        self.assertIn("disabled_manually)", scheduler)
        self.assertIn("respecting manual disable for $workflow", scheduler)
        self.assertIn("needs: enable-schedules", scheduler)
        self.assertIn("  enable-schedules:", scheduler)

    def test_watchdog_uses_a_dedicated_scheduled_entrypoint(self):
        workflow = (ROOT / ".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        scheduler = (ROOT / ".github/workflows/watchdog-scheduler.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_call:", workflow)
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertNotIn("  schedule:", workflow)
        self.assertIn('cron: "2-59/5 * * * *"', scheduler)
        self.assertIn("uses: ./.github/workflows/watchdog.yml", scheduler)
        self.assertNotIn("secrets: inherit", scheduler)
        self.assertIn("TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}", scheduler)
        self.assertIn("TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}", scheduler)
        self.assertIn("actions: write", scheduler)
        self.assertIn('workflows: ["MM2 Scanner Scheduler"]', scheduler)
        self.assertIn("types: [completed]", scheduler)
        self.assertIn("recover-stale-scan:", scheduler)
        self.assertIn("20-minute cooldown", scheduler)
        self.assertEqual(scheduler.count('select(.head_branch == "main" and .status != "completed")'), 1)
        self.assertIn("STALE_QUEUED_SCAN_SECONDS=900", scheduler)
        self.assertIn('actions/runs/$run_id/jobs?per_page=1', scheduler)
        self.assertIn('actions/runs/$run_id" --jq \'.status\'', scheduler)
        self.assertIn('if [ "$current_status" = "queued" ]; then', scheduler)
        self.assertIn("ignoring orphaned queued run", scheduler)
        self.assertIn("zero jobs", scheduler)
        self.assertNotIn("continue-scan-loop:", scheduler)
        self.assertNotIn("status=$status&per_page=20", scheduler)

    def test_scheduler_manual_runs_do_not_chain_unless_explicitly_internal(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        self.assertIn("run-name: MM2 Scanner Scheduler", scheduler)
        self.assertIn("auto_chain:", scheduler)
        self.assertIn("default: false", scheduler.split("auto_chain:", 1)[1].split("permissions:", 1)[0])
        self.assertIn("inputs.dry_run && 'dry-run'", scheduler)
        self.assertIn("inputs.auto_chain && 'chain'", scheduler)
        self.assertLess(scheduler.index("inputs.dry_run && 'dry-run'"), scheduler.index("inputs.auto_chain && 'chain'"))
        self.assertIn("  continue-scan-loop:", scheduler)
        self.assertIn("needs: [scan, refresh-robase-prices]", scheduler)
        self.assertIn("needs.scan.result == 'success'", scheduler)
        self.assertIn("(inputs.auto_chain && !inputs.dry_run)", scheduler)
        self.assertIn("gh api \"/repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID\" --jq '.run_started_at'", scheduler)
        self.assertIn("timedelta(minutes=10)", scheduler)
        self.assertNotIn("github.run_started_at", scheduler)
        self.assertIn("CURRENT_RUN_ID: ${{ github.run_id }}", scheduler)
        self.assertIn('.status == "in_progress"', scheduler)
        self.assertIn('.status == "queued"', scheduler)
        self.assertIn("STALE_QUEUED_SCAN_SECONDS=900", scheduler)
        self.assertIn("actions/runs/$stale_run_id/cancel", scheduler)
        self.assertIn("((.id | tostring) != $current)", scheduler)
        self.assertIn("workflow_state", scheduler)
        self.assertIn("actions: write", scheduler)
        self.assertIn("inputs[auto_chain]=true", scheduler)
        self.assertIn("inputs[dry_run]=false", scheduler)
        watchdog = (ROOT / ".github/workflows/watchdog-scheduler.yml").read_text(encoding="utf-8")
        self.assertNotIn("continue-scan-loop:", watchdog)

    def test_all_workflows_use_least_privilege_and_immutable_action_pins(self):
        import re
        workflows = sorted((ROOT / ".github/workflows").glob("*.yml"))
        self.assertTrue(workflows)
        for path in workflows:
            with self.subTest(workflow=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("write-all", text)
                self.assertNotIn("secrets: inherit", text)
                for line in text.splitlines():
                    match = re.match(r"\s*uses:\s*([^\s#]+)", line)
                    if match and not match.group(1).startswith("./"):
                        self.assertRegex(match.group(1), r"^[^@]+@[0-9a-f]{40}$")
                    if re.search(r"\b(?:echo|printf)\b.*(?:\$\{\{\s*secrets\.|\$[A-Z_]*(?:TOKEN|KEY|SECRET|CHAT))", line, re.I):
                        self.fail("workflow prints a secret-bearing value: " + path.name)
                root_permissions = re.search(r"(?m)^permissions:\n((?:[ \t]+[^\n]*\n)+)", text)
                if root_permissions:
                    self.assertNotRegex(root_permissions.group(1), r"(?m):\s*write\b")
                for match in re.finditer(r"(?m)^\s*actions:\s*write\s*$", text):
                    prefix = text[:match.start()]
                    job_match = list(re.finditer(r"(?m)^  ([a-zA-Z0-9_-]+):\s*$", prefix))
                    job_name = job_match[-1].group(1) if job_match else ""
                    if path.name == "watchdog-scheduler.yml":
                        allowed_jobs = {"enable-schedules", "recover-stale-scan", "recover-stale-rblxvalue-history"}
                    elif path.name == "scan-scheduler.yml":
                        allowed_jobs = {"continue-scan-loop", "refresh-robase-prices", "publish-dashboard"}
                    else:
                        allowed_jobs = set()
                    self.assertIn(job_name, allowed_jobs)

    def test_dashboard_attempts_pages_deployment_after_build(self):
        workflow = (ROOT / ".github/workflows/dashboard-pages.yml").read_text(encoding="utf-8")
        self.assertIn("pages: write", workflow)
        self.assertIn("id-token: write", workflow)
        self.assertIn("needs: build", workflow)
        self.assertIn("uses: actions/deploy-pages@", workflow)
        self.assertNotIn("pages-preflight", workflow)
        self.assertNotIn("pages_enabled", workflow)
        self.assertNotIn("if: needs.build.outputs.pages_enabled", workflow)


    def test_tools_that_import_the_tools_package_are_invoked_as_modules(self):
        scanner = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        weekly = (ROOT / ".github/workflows/weekly-report.yml").read_text(encoding="utf-8")
        self.assertIn("run: python -m tools.preflight --warn", scanner)
        self.assertNotIn("run: python tools/preflight.py", scanner)
        self.assertIn("run: python -m tools.weekly_report", weekly)
        self.assertNotIn("run: python tools/weekly_report.py", weekly)

    def test_weekly_report_keeps_cash_summary_separate_from_scanner_production_mode(self):
        workflow = (ROOT / ".github/workflows/weekly-report.yml").read_text(encoding="utf-8")
        self.assertIn('CASH_FILTER: "false"', workflow)
        self.assertNotIn("CASH_PRICES_CSV", workflow)
        self.assertNotIn("CASH_MAX_AGE_DAYS", workflow)

    def test_bloxswaps_scanner_step_has_no_duplicate_environment_keys(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        preflight_step = workflow.split("      - name: Run scanner preflight checks", 1)[1].split("      - name:", 1)[0]
        step = workflow.split("      - name: Run BloxSwaps scanner", 1)[1].split("      - name:", 1)[0]
        self.assertIn("id: preflight", preflight_step)
        self.assertIn("TELEGRAM_CHAT_TYPE: ${{ steps.preflight.outputs.telegram_chat_type || 'unknown' }}", step)
        self.assertEqual(step.count("CASH_MAX_AGE_DAYS:"), 1)


    def test_shared_external_action_pins_are_uniform_and_verified_release_pins(self):
        import re
        expected = {
            "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",  # v7.0.1
            "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",  # v7.0.2
            "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",  # v8.0.2
        }
        observed = {name: set() for name in expected}
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            for line in path.read_text(encoding="utf-8").splitlines():
                match = re.match(r"\s*uses:\s*([^@]+)@([0-9a-f]{40})", line)
                if match and match.group(1) in observed:
                    observed[match.group(1)].add(match.group(2))
        for action, sha in expected.items():
            with self.subTest(action=action):
                self.assertEqual(observed[action], {sha})

    def test_keepalive_and_reusable_shadow_workflows_have_bounded_timeouts(self):
        keepalive = (ROOT / ".github/workflows/keepalive.yml").read_text(encoding="utf-8")
        self.assertIn("  keepalive:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n", keepalive)
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        self.assertIn("  scan:\n    runs-on: ubuntu-latest\n    timeout-minutes: 20\n", core)
        for name in ("rblxvalue-value-profit-shadow.yml", "robase-daily-chart-shadow.yml"):
            wrapper = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertIn("timeout-minutes: 20", wrapper)
            self.assertIn("timeout-minutes on a reusable-workflow caller job", wrapper)

    def test_production_scan_persistence_jobs_remain_outside_shared_scan_core(self):
        live = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        self.assertIn("  persist-state:", live)
        self.assertIn("Persist API safety ledger after failed scan", live)
        self.assertNotIn("  persist-state:", core)
        self.assertIn("persists the API safety ledger after failed scans", live)

    def test_production_cash_scan_requires_offline_supreme_snapshot(self):
        for workflow_name in ("scan.yml", "scan-core.yml"):
            workflow = (ROOT / ".github/workflows" / workflow_name).read_text(encoding="utf-8")
            restore = workflow.split(
                "      - name: Restore required offline RBLXValue Supreme snapshot", 1
            )[1].split("      - name:", 1)[0]
            self.assertIn("git fetch --no-tags origin refs/heads/robase-daily-history", restore)
            self.assertIn("data/rblxvalue_latest.json", restore)
            self.assertIn("refusing to scan without the non-loss gate", restore)
            self.assertIn("exit 1", restore)
            self.assertIn("test -s data/rblxvalue_latest.json", restore)
            self.assertNotIn("cash scanning and alert delivery continue without it", restore)

    def test_robase_pricing_ci_cancels_superseded_runs_per_pull_request(self):
        workflow = (ROOT / ".github/workflows/robase-pricing-tests.yml").read_text(encoding="utf-8")
        self.assertIn("group: robase-pricing-tests-${{ github.event.pull_request.number || github.ref }}", workflow)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", workflow)

    def test_chroma_refresh_has_live_schema_and_freshness_canaries(self):
        workflow = (ROOT / ".github/workflows/robase-chromas-7d-refresh.yml").read_text(encoding="utf-8")
        for required in (
            'assert isinstance(rows, list) and len(rows) == 222',
            'row.get("price_basis") == "chromas_gg_7d_price"',
            'market = (row.get("marketplace_prices") or {}).get("chromas.gg")',
            'assert isinstance(sold, int) and sold >= 0',
            'assert catalog["cash_eligible_count"] >= 8',
        ):
            self.assertIn(required, workflow)

    def test_robase_live_refresh_is_scoped_to_price_source_and_loader_changes(self):
        workflow = (ROOT / ".github/workflows/robase-pricing-tests.yml").read_text(encoding="utf-8")
        gate = workflow.split('if printf \'%s\\n\' "$changed_files" | grep -Fxq', 1)[1].split("; then", 1)[0]
        for required in (
            "tools/robase_prices.py",
            "tools/cash_market.py",
            "tools/robase_identity.py",
            ".github/workflows/robase-chromas-7d-refresh.yml",
        ):
            self.assertIn(f'"{required}"', gate)
        for unrelated in (
            "scanner.py",
            "tools/validate_state.py",
            ".github/workflows/scan.yml",
            ".github/workflows/scan-core.yml",
        ):
            self.assertNotIn(f'"{unrelated}"', gate)

    def test_scan_loop_active_run_jq_filter_has_balanced_select_and_array_closures(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        self.assertIn(
            '''and (.status == "in_progress"
                    or (.status == "queued"
                      and ($now - ((.created_at // "") | try fromdateiso8601 catch 0)) <= $stale)))
              ] | length')''',
            scheduler,
        )


    def test_rblxvalue_ad_renewal_only_clears_confirmed_http_403_breaker(self):
        workflow = (ROOT / ".github/workflows/rblxvalue-daily-history.yml").read_text(encoding="utf-8")
        step = workflow.split(
            "      - name: Clear HTTP 403 breaker after confirmed manual ad renewal", 1
        )[1].split("      - name:", 1)[0]
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.confirm_ad_renewal", step)
        self.assertIn('state.get("schema_version") not in (2, 3)', step)
        self.assertIn('state.get("reason") != "HTTP 403"', step)
        self.assertIn('path.unlink()', step)
        self.assertNotIn("rblxvalue_request_budget.json", step)
        self.assertIn("Rolling request budget is preserved", step)


if __name__ == "__main__":
    unittest.main()
