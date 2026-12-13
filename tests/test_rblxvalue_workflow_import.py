import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RblxValueWorkflowImportTests(unittest.TestCase):
    def test_temporary_validator_copies_its_sibling_import_in_both_jobs(self):
        workflow = (
            ROOT / ".github/workflows/rblxvalue-daily-history.yml"
        ).read_text(encoding="utf-8")
        dependency_copy = (
            "git show refs/remotes/origin/main:tools/alert_freshness.py "
            "> /tmp/alert_freshness.py"
        )
        validator_copy = (
            "git show refs/remotes/origin/main:tools/validate_state.py "
            "> /tmp/mm2_validate_state.py"
        )
        validator_run = (
            "python /tmp/mm2_validate_state.py "
            "--directory /tmp/rblxvalue-budget-check --api-safety-only"
        )
        self.assertEqual(workflow.count(dependency_copy), 2)
        self.assertEqual(workflow.count(validator_copy), 2)
        self.assertEqual(workflow.count(validator_run), 1)
        self.assertIn(
            "python /tmp/mm2_validate_state.py "
            "--directory /tmp/rblxvalue-budget-check --api-safety-only",
            workflow,
        )
        self.assertIn(
            "python /tmp/mm2_validate_state.py "
            "--directory /tmp/rblxvalue-budget-check --api-safety-only",
            workflow,
        )
        self.assertEqual(
            workflow.count("python /tmp/mm2_validate_state.py"),
            2,
        )


if __name__ == "__main__":
    unittest.main()
