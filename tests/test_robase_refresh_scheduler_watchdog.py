from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]


class RobaseRefreshSchedulerWatchdogTests(IsolatedDataTestCase):
    def test_automated_scan_chain_dispatches_price_refresh_without_waiting_for_it(self):
        scheduler = (ROOT / ".github/workflows/scan-scheduler.yml").read_text(encoding="utf-8")
        refresh = (ROOT / ".github/workflows/robase-chromas-7d-refresh.yml").read_text(encoding="utf-8")

        self.assertIn("continue-scan-loop:", scheduler)
        self.assertIn("actions: write", scheduler)
        wait = scheduler.index("Wait until ten minutes after this scan started")
        refresh_dispatch = scheduler.index("Dispatch independent ROBASE price refresh")
        next_scan = scheduler.index("Dispatch the next live scan when no other scan is active")
        self.assertLess(wait, refresh_dispatch)
        self.assertLess(refresh_dispatch, next_scan)
        self.assertIn(".github/workflows/robase-chromas-7d-refresh.yml", scheduler)
        self.assertIn("gh api --method POST", scheduler)
        self.assertIn("independent ROBASE 222-item refresh dispatched", scheduler)

        # The scanner chain dispatches the refresh asynchronously. The refresh
        # retains its own serialization and never shares the scanner's state.
        self.assertIn("group: robase-chromas-7d-refresh", refresh)
        self.assertIn("cancel-in-progress: false", refresh)
        self.assertIn("cron: \"*/10 * * * *\"", refresh)
        self.assertNotIn("RBLXVALUE_API_KEY", scheduler)
