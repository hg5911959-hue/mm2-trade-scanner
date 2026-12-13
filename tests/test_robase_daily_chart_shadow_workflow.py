"""Regression guards for automatic, isolated daily-chart shadow workflow."""

from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]
SHADOW_WORKFLOW = ROOT / ".github" / "workflows" / "robase-daily-chart-shadow.yml"
CORE_WORKFLOW = ROOT / ".github" / "workflows" / "scan-core.yml"
SCAN_WORKFLOW = ROOT / ".github" / "workflows" / "scan.yml"


class DailyChartShadowWorkflowTests(IsolatedDataTestCase):
    @classmethod
    def setUpClass(cls):
        cls.shadow = SHADOW_WORKFLOW.read_text(encoding="utf-8")
        cls.core = CORE_WORKFLOW.read_text(encoding="utf-8")
        cls.scan = SCAN_WORKFLOW.read_text(encoding="utf-8")

    def test_shadow_runs_only_after_both_recent_successful_main_prerequisites(self):
        self.assertIn('"ROBASE Chroma.gg daily history"', self.shadow)
        self.assertIn('"ROBASE Chromas 7D Price Refresh"', self.shadow)
        self.assertIn('"RBLXValue Daily Weapon History"', self.shadow)
        self.assertIn("types: [completed]", self.shadow)
        self.assertIn("needs: prerequisites", self.shadow)
        self.assertIn("needs.prerequisites.outputs.ready == 'true'", self.shadow)
        self.assertIn("actions/workflows/", self.shadow)
        self.assertIn('latest.get("status") == "completed"', self.shadow)
        self.assertIn('latest.get("conclusion") == "success"', self.shadow)
        self.assertIn('latest.get("head_branch") == "main"', self.shadow)
        self.assertIn(
            '("robase-chromas-7d-refresh.yml", timedelta(minutes=30))',
            self.shadow,
        )
        self.assertIn(
            '("robase-daily-history.yml", timedelta(hours=24))',
            self.shadow,
        )
        self.assertIn("for workflow, max_age in workflows:", self.shadow)
        self.assertIn('latest.get("updated_at") or latest.get("created_at")', self.shadow)
        self.assertIn("updated_at >= now - max_age", self.shadow)

    def test_shadow_uses_read_only_core_without_state_writer(self):
        self.assertIn("uses: ./.github/workflows/scan-core.yml", self.shadow)
        self.assertIn("actions: read", self.shadow)
        self.assertIn("contents: read", self.shadow)
        self.assertNotIn("contents: write", self.shadow)
        self.assertNotIn("persist-state:", self.core)
        self.assertIn("contents: read", self.core)

    def test_shadow_is_dry_run_and_uses_daily_prices(self):
        self.assertIn("dry_run: true", self.shadow)
        self.assertIn("robase_daily_chart_shadow: true", self.shadow)
        self.assertIn("weapons_daily_chromas_after_fees.csv", self.core)
        self.assertIn("chromas_manifest.json", self.core)

    def test_shadow_never_persists_live_scanner_state(self):
        self.assertNotIn("persist-state:", self.core)
        self.assertIn("persist-state:", self.scan)
        self.assertIn("uses: ./.github/workflows/scan-core.yml", self.shadow)


