from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]


class RobaseRefreshSchedulerWatchdogTests(IsolatedDataTestCase):
    def test_automated_scheduler_gates_live_scans_on_fresh_chroma_prices(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        refresh = (ROOT / ".github/workflows/robase-chromas-7d-refresh.yml").read_text(encoding="utf-8")

        scan_job = scheduler.split("  scan:\n", 1)[1].split("  refresh-robase-prices:", 1)[0]
        refresh_job = scheduler.split("  refresh-robase-prices:", 1)[1].split("  continue-scan-loop:", 1)[0]
        self.assertIn("needs: refresh-robase-prices", scan_job)
        self.assertIn("needs.refresh-robase-prices.result == 'success'", scan_job)
        self.assertIn("actions: write", refresh_job)
        self.assertIn("contents: read", refresh_job)
        self.assertIn("timeout-minutes: 18", refresh_job)
        self.assertIn("group: robase-refresh-dispatch", refresh_job)
        self.assertIn("cancel-in-progress: false", refresh_job)
        self.assertIn("actions/workflows/$workflow_id/runs?per_page=20", refresh_job)
        self.assertIn("check_snapshot 1500", refresh_job)
        self.assertIn("check_snapshot 900", refresh_job)
        self.assertIn("chromas_gg_7d_price", refresh_job)
        self.assertIn("last_checked_at_utc", refresh_job)
        self.assertIn("waiting for Chroma 7D refresh run", refresh_job)
        self.assertIn("github.event_name != 'workflow_dispatch'", refresh_job)
        self.assertIn("!inputs.dry_run", refresh_job)
        self.assertIn(".github/workflows/robase-chromas-7d-refresh.yml", refresh_job)
        self.assertIn("gh api --method POST", refresh_job)
        self.assertIn("live scan withheld", refresh_job)
        self.assertNotIn("needs:", refresh_job)

        continuation = scheduler.split("  continue-scan-loop:", 1)[1]
        self.assertNotIn("Dispatch independent ROBASE price refresh", continuation)
        self.assertIn("Dispatch the next live scan when no other scan is active", continuation)

        # The refresh stays serialized separately and does not share scanner state.
        self.assertIn("group: robase-chromas-7d-refresh", refresh)
        self.assertIn("cancel-in-progress: false", refresh)
        self.assertIn('cron: "7,37 * * * *"', refresh)
        self.assertIn("Fallback every 30m", refresh)
        self.assertNotIn('cron: "*/10 * * * *"', refresh)
        scanner = (ROOT / "scanner.py").read_text(encoding="utf-8")
        self.assertIn("until a fresh, verified ROBASE price snapshot is available.", scanner)
        self.assertNotIn("until prices are manually verified.", scanner)
        self.assertNotIn("RBLXVALUE_API_KEY", scheduler)


    def test_stale_queued_scan_run_does_not_block_scheduler_continuation(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        continuation = scheduler.split("  continue-scan-loop:", 1)[1]
        self.assertIn("STALE_QUEUED_SCAN_SECONDS=900", continuation)
        self.assertIn('.status == "queued"', continuation)
        self.assertIn(".created_at", continuation)
        self.assertIn("actions/runs/$stale_run_id/cancel", continuation)
        self.assertIn('.status == "in_progress"', continuation)
        self.assertIn("cancelled stale queued scanner run", continuation)


    def test_chroma_refresh_failure_retries_without_processing_stale_listings(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        continuation = scheduler.split("  continue-scan-loop:", 1)[1]
        self.assertIn("needs: [scan, refresh-robase-prices]", continuation)
        self.assertIn("always()", continuation)
        self.assertIn("needs.scan.result == 'success'", continuation)
        self.assertIn("needs.refresh-robase-prices.result == 'failure'", continuation)
        self.assertIn("needs.refresh-robase-prices.outputs.rblx_snapshot_fresh == 'true'", continuation)
        self.assertIn("id: rblx-snapshot-gate", scheduler)
        self.assertIn('echo "fresh=true" >> "$GITHUB_OUTPUT"', scheduler)
        self.assertIn("needs.scan.result == 'skipped'", continuation)
        self.assertIn("Dispatch the next live scan when no other scan is active", continuation)
        self.assertIn("check_snapshot 900", scheduler)
        self.assertIn("live scan withheld to avoid consuming listings with stale prices", scheduler)
        self.assertIn("if [ \"$active_count\" -gt 0 ]; then", continuation)

    def test_live_scan_waits_for_fresh_chroma_7d_snapshot(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        scan_job = scheduler.split("  scan:\n", 1)[1].split("  refresh-robase-prices:", 1)[0]
        refresh_job = scheduler.split("  refresh-robase-prices:", 1)[1].split("  continue-scan-loop:", 1)[0]
        self.assertIn("needs: refresh-robase-prices", scan_job)
        self.assertIn("needs.refresh-robase-prices.result == 'success'", scan_job)
        self.assertIn("Ensure a fresh published chromas.gg 7D snapshot is available", refresh_job)
        self.assertIn("last_checked_at_utc", refresh_job)
        self.assertIn("timeout-minutes: 18", refresh_job)


    def test_live_scan_withholds_feed_processing_if_snapshot_ages_while_queued(self):
        for name in ("scan.yml", "scan-core.yml"):
            workflow = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
            restore = workflow.split(
                "      - name: Restore dedicated chromas.gg 7d price snapshot", 1
            )[1].split("      - name:", 1)[0]
            self.assertIn('raise SystemExit("stale Chroma 7D snapshot; scan withheld")', restore)


    def test_stale_scanner_queue_is_cleared_before_scan_job_acquires_concurrency(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        refresh_job = scheduler.split("  refresh-robase-prices:", 1)[1].split("  continue-scan-loop:", 1)[0]
        self.assertIn("Cancel stale queued scanner runs before acquiring scanner concurrency", refresh_job)
        self.assertIn("scan-scheduler.yml scan.yml", refresh_job)
        self.assertIn("STALE_QUEUED_SCAN_SECONDS=900", refresh_job)
        self.assertIn("actions/runs/$stale_run_id/cancel", refresh_job)
        self.assertIn("cancelled stale queued scanner run", refresh_job)
        self.assertNotIn("--jq --arg path", refresh_job)



    def test_scanner_concurrency_generation_bypasses_orphaned_legacy_group(self):
        live = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        core = (ROOT / ".github/workflows/scan-core.yml").read_text(encoding="utf-8")
        self.assertIn("group: mm2-trade-scanner-v2", live)
        self.assertIn("'mm2-trade-scanner-v2'", core)
        self.assertNotIn("group: mm2-trade-scanner\n", live)

    def test_scheduler_runs_watchdog_and_publishes_dashboard_after_scan(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        watchdog_job = scheduler.split("  watchdog:\n", 1)[1].split("  publish-dashboard:\n", 1)[0]
        dashboard_job = scheduler.split("  publish-dashboard:\n", 1)[1]

        self.assertIn("needs: [scan, refresh-robase-prices]", watchdog_job)
        self.assertIn("if: always()", watchdog_job)
        self.assertIn("uses: ./.github/workflows/watchdog.yml", watchdog_job)
        self.assertIn("TELEGRAM_BOT_TOKEN", watchdog_job)
        self.assertIn("TELEGRAM_CHAT_ID", watchdog_job)

        self.assertIn("needs: [scan, refresh-robase-prices]", dashboard_job)
        self.assertIn("needs.scan.result == 'success'", dashboard_job)
        self.assertIn("timeout-minutes: 8", dashboard_job)
        self.assertIn("actions: write", dashboard_job)
        self.assertIn(".github/workflows/dashboard-pages.yml", dashboard_job)
        self.assertIn("actions/workflows/$workflow_id/dispatches", dashboard_job)
        self.assertIn("actions/workflows/$workflow_id/runs?event=workflow_dispatch", dashboard_job)
        self.assertIn("${previous_run_id}", dashboard_job)
        self.assertIn("${expected_sha}", dashboard_job)
        self.assertIn(".head_sha == \\\"${expected_sha}\\\"", dashboard_job)
        self.assertIn(".head_branch == \\\"main\\\"", dashboard_job)
        self.assertIn(".id > ${previous_run_id}", dashboard_job)
        self.assertNotIn("--arg sha", dashboard_job)
        self.assertNotIn("--argjson previous", dashboard_job)
        self.assertIn("completed:success", dashboard_job)
        self.assertIn("Timed out waiting for dashboard workflow", dashboard_job)
        dashboard_workflow = (ROOT / ".github/workflows/dashboard-pages.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", dashboard_workflow)

    def test_stale_scan_recovery_uses_force_cancel_when_normal_cancel_fails(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        refresh_job = scheduler.split("  refresh-robase-prices:", 1)[1].split("  continue-scan-loop:", 1)[0]
        continuation = scheduler.split("  continue-scan-loop:", 1)[1]
        self.assertIn("force-cancel", refresh_job)
        self.assertIn("force-cancel", continuation)
        self.assertIn('actions/runs/$stale_run_id/jobs?per_page=1', refresh_job)
        self.assertIn('actions/runs/$stale_run_id/jobs?per_page=1', continuation)
        self.assertIn('jobs_count" = "0"', refresh_job)
        self.assertIn('jobs_count" = "0"', continuation)
        self.assertIn("orphaned queued Actions run", refresh_job)
        self.assertIn("orphaned queued Actions run", continuation)
        self.assertIn('if [ "$status" != "queued" ] && [ "$status" != "completed" ]; then', refresh_job)
        self.assertIn('if [ "$status" != "queued" ] && [ "$status" != "completed" ]; then', continuation)
        self.assertIn("refusing to overlap scans", refresh_job)
        self.assertIn("refusing to dispatch another scan", continuation)
        self.assertIn("cancel endpoint failed; trying force-cancel", refresh_job)
        self.assertIn("cancel endpoint failed; trying force-cancel", continuation)

    def test_watchdog_does_not_dispatch_live_scan_when_offline_rblx_snapshot_is_stale(self):
        workflow = (ROOT / ".github/workflows/watchdog-scheduler.yml").read_text(encoding="utf-8")
        recovery = workflow.split("  recover-stale-scan:", 1)[1].split(
            "  recover-stale-rblxvalue-history:", 1
        )[0]

        self.assertIn(
            "contents/data/rblxvalue_latest.json?ref=robase-daily-history",
            recovery,
        )
        self.assertIn("schema_version", recovery)
        self.assertIn("expected_weapons", recovery)
        self.assertIn("fetched_at_utc", recovery)
        self.assertIn("36 * 60 * 60", recovery)
        self.assertIn("live scan dispatch suppressed", recovery)
        self.assertLess(
            recovery.index("offline RBLXValue snapshot unavailable"),
            recovery.index("actions/workflows/$workflow_id/dispatches"),
        )
        self.assertNotIn("RBLXVALUE_API_KEY", recovery)
