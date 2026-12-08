from pathlib import Path
from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]


class RobaseChromas7DRefreshWorkflowTests(IsolatedDataTestCase):
    def test_dedicated_refresh_is_scheduled_and_uses_the_free_reader_fallback(self):
        workflow = (ROOT / ".github/workflows/robase-chromas-7d-refresh.yml").read_text(encoding="utf-8")
        source = (ROOT / "tools/robase_prices.py").read_text(encoding="utf-8")
        self.assertIn('cron: "7,37 * * * *"', workflow)
        self.assertIn("Fallback every 30m", workflow)
        self.assertNotIn('cron: "*/10 * * * *"', workflow)
        self.assertIn("push:\n    branches: [main]", workflow)
        self.assertIn('ROBASE_JINA_FALLBACK: "true"', workflow)
        self.assertIn("permissions:\n  contents: read", workflow)
        refresh_job = workflow.split("  refresh:\n", 1)[1]
        self.assertIn("permissions:\n      contents: write", refresh_job)
        self.assertNotIn("actions: write", refresh_job)
        rblx_workflow = (ROOT / ".github/workflows/rblxvalue-daily-history.yml").read_text(encoding="utf-8")
        self.assertGreaterEqual(rblx_workflow.count("refs/remotes/origin/main:tools/validate_state.py"), 2)
        self.assertIn("if git cat-file -e refs/remotes/origin/robase-daily-history:data/api_key_blocked.json", rblx_workflow)
        self.assertIn("refs/heads/robase-prices", workflow)
        self.assertIn("20 requests/minute", source)
        self.assertIn("JINA_REQUEST_INTERVAL_SECONDS = 3.2", source)
        self.assertNotIn("JINA_API_KEY", workflow)
        self.assertIn("chromas_gg_7d_price", workflow)
        self.assertIn('catalog["cash_eligible_count"] >= 8', workflow)

    def test_scanner_uses_state_fallback_and_withholds_feed_processing_when_snapshot_is_missing_or_stale(self):
        workflow = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn("Restore dedicated chromas.gg 7d price snapshot", workflow)
        self.assertIn("refs/remotes/origin/robase-prices:data/robase_prices.json", workflow)
        self.assertIn("refs/remotes/origin/state:data/robase_prices.json", workflow)
        self.assertIn('snapshot["last_refresh_status"] = "failed"', workflow)
        self.assertIn("age > 30 * 60", workflow)
        self.assertIn("stale rows are ineligible", workflow)
        self.assertIn("stale Chroma 7D snapshot; scan withheld", workflow)
        self.assertIn("Daily ROBASE history skipped", workflow)
        self.assertNotIn("python -m tools.robase_prices --output data/robase_prices.json", workflow)
        cleanup = workflow.split("      - name: Prepare state artifact", 1)[1].split("      - name:", 1)[0]
        self.assertIn("refs/remotes/origin/robase-prices", cleanup)
        self.assertIn("Dedicated ROBASE snapshot is not published yet", cleanup)
        self.assertIn("rm -f state-bundle/data/robase_prices.json", cleanup)

    def test_live_cash_catalogue_ttl_covers_the_rate_limited_refresh_cadence(self):
        source = (ROOT / "tools/cash_market.py").read_text(encoding="utf-8")
        self.assertIn("max_age_seconds=40 * 60", source)
