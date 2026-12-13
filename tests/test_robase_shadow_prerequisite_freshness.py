import unittest
from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]


class RobaseShadowPrerequisiteFreshnessTests(IsolatedDataTestCase):
    def test_chart_shadow_uses_source_specific_freshness_windows(self):
        workflow = (
            ROOT / ".github/workflows/robase-daily-chart-shadow.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            '("robase-chromas-7d-refresh.yml", timedelta(minutes=30))',
            workflow,
        )
        self.assertIn(
            '("robase-daily-history.yml", timedelta(hours=24))',
            workflow,
        )
        self.assertIn(
            '("rblxvalue-daily-history.yml", timedelta(hours=36))',
            workflow,
        )
        self.assertIn("for workflow, max_age in workflows:", workflow)
        self.assertIn('latest.get("updated_at") or latest.get("created_at")', workflow)
        self.assertIn("updated_at >= now - max_age", workflow)
        self.assertIn("max_age_seconds=", workflow)
        self.assertIn("skipping this shadow run without failing the workflow", workflow)


if __name__ == "__main__":
    unittest.main()
