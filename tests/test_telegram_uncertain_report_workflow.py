import unittest
from pathlib import Path

from test_support import IsolatedDataTestCase


ROOT = Path(__file__).resolve().parents[1]


class TelegramUncertainReportWorkflowTests(IsolatedDataTestCase):
    def test_report_workflow_is_manual_private_and_read_only(self):
        workflow = (
            ROOT / ".github/workflows/telegram-uncertain-report.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertIn("refs/heads/state:refs/remotes/origin/state", workflow)
        self.assertIn("python -m tools.telegram_uncertain_report --directory data", workflow)
        self.assertIn("actions/upload-artifact@", workflow)
        self.assertIn("retention-days: 1", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("python-version: \"3.12\"", workflow)
        self.assertNotIn("contents: write", workflow)
        self.assertNotIn("TELEGRAM_BOT_TOKEN", workflow)
        self.assertNotIn("TELEGRAM_CHAT_ID", workflow)
        self.assertNotIn("git push", workflow)
        self.assertNotIn("sendMessage", workflow)


if __name__ == "__main__":
    unittest.main()
