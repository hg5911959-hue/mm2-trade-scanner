from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from test_support import IsolatedDataTestCase
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_git(repository: Path | None, *args: str, check: bool = True):
    command = ["git", *args]
    result = subprocess.run(
        command,
        cwd=repository,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        raise AssertionError(
            f"{' '.join(command)} failed: {result.stderr or result.stdout}"
        )
    return result


class FailedScanCheckpointPersistenceTests(IsolatedDataTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="mm2-failed-checkpoint-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.origin = self.root / "origin.git"
        self.repository = self.root / "work"
        self.artifact = self.root / "artifact" / "data"
        self.artifact.mkdir(parents=True)
        run_git(None, "init", "--bare", "--initial-branch=main", str(self.origin))
        run_git(None, "clone", str(self.origin), str(self.repository))
        run_git(self.repository, "config", "user.name", "Checkpoint Test")
        run_git(self.repository, "config", "user.email", "checkpoint@example.invalid")
        (self.repository / "README.md").write_text("main\n", encoding="utf-8")
        run_git(self.repository, "add", "README.md")
        run_git(self.repository, "commit", "-m", "initial main")
        run_git(self.repository, "push", "-u", "origin", "main")

    def tearDown(self):
        self.temporary.cleanup()

    def create_state_branch(self):
        run_git(self.repository, "checkout", "-b", "state")
        data = self.repository / "data"
        data.mkdir()
        preserved = {
            "alerted.json": {"version": 2, "alerted": ["old-trade"]},
            "telegram_uncertain.json": {
                "version": 2,
                "ids": ["uncertain-1"],
                "created_at": {"uncertain-1": 1_800_000_000},
            },
            "seen_ads.json": {
                "version": 1,
                "updated_at": "2026-12-11T18:00:00+00:00",
                "ad_ids": ["old-ad"],
            },
            "watch_ads.json": {"version": 1, "ads": {}},
            "maintenance_alerts.json": {"telegram-preflight": 1_800_000_000},
        }
        for name, document in preserved.items():
            (data / name).write_text(json.dumps(document), encoding="utf-8")
        (data / "robase_price_history.json").write_text(
            '{"sales_history":"must remain unchanged"}\n',
            encoding="utf-8",
        )
        (data / "cash_price_snapshot.json").write_text(
            '{"sha256":"must-remain-unchanged"}\n',
            encoding="utf-8",
        )
        (data / "bloxswaps_items.json").write_text(
            '{"catalogue":"must remain unchanged"}\n',
            encoding="utf-8",
        )
        (data / "metrics.json").write_text('{"scans":12}\n', encoding="utf-8")
        (data / "failure_state.json").write_text('{"count":2}\n', encoding="utf-8")
        (data / "unmatched_names.json").write_text('{}\n', encoding="utf-8")
        (data / "history.csv").write_text("listing_id,cash_profit\nold,2.5\n", encoding="utf-8")
        (data / "market_history.sqlite3").write_bytes(b"immutable-market-history")
        (data / "public_dashboard_history.sqlite3").write_bytes(b"immutable-public-dashboard-history")
        (data / "last_successful_scan.json").write_text(
            '{"timestamp":"2026-12-11T18:00:00Z"}\n',
            encoding="utf-8",
        )
        run_git(self.repository, "add", "data")
        run_git(self.repository, "commit", "-m", "initial durable state")
        run_git(self.repository, "push", "origin", "state")
        run_git(self.repository, "checkout", "main")

    def write_artifact(self, name: str, document):
        (self.artifact / name).write_text(json.dumps(document), encoding="utf-8")

    def run_persister(self):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.persist_failed_scan_checkpoints",
                "--repository",
                str(self.repository),
                "--artifact-dir",
                str(self.artifact),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def remote_show(self, path: str) -> str:
        return run_git(
            None,
            "--git-dir",
            str(self.origin),
            "show",
            f"refs/heads/state:{path}",
        ).stdout

    def remote_state_sha(self) -> str:
        return run_git(
            None,
            "--git-dir",
            str(self.origin),
            "rev-parse",
            "refs/heads/state",
        ).stdout.strip()

    def test_missing_state_branch_is_never_seeded_from_failed_scan(self):
        self.write_artifact("alerted.json", {"version": 2, "alerted": ["new-trade"]})

        result = self.run_persister()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("missing_state_branch", result.stdout)
        refs = run_git(
            None,
            "--git-dir",
            str(self.origin),
            "show-ref",
            "--verify",
            "refs/heads/state",
            check=False,
        )
        self.assertNotEqual(refs.returncode, 0)

    def test_partial_checkpoint_artifact_updates_only_present_allowlisted_files(self):
        self.create_state_branch()
        before = {
            name: self.remote_show(f"data/{name}")
            for name in (
                "telegram_uncertain.json",
                "seen_ads.json",
                "watch_ads.json",
                "maintenance_alerts.json",
                "robase_price_history.json",
                "cash_price_snapshot.json",
                "bloxswaps_items.json",
                "metrics.json",
                "failure_state.json",
                "unmatched_names.json",
                "history.csv",
                "last_successful_scan.json",
            )
        }
        history_blob = run_git(
            None,
            "--git-dir",
            str(self.origin),
            "rev-parse",
            "refs/heads/state:data/market_history.sqlite3",
        ).stdout.strip()
        public_history_blob = run_git(
            None,
            "--git-dir",
            str(self.origin),
            "rev-parse",
            "refs/heads/state:data/public_dashboard_history.sqlite3",
        ).stdout.strip()

        self.write_artifact("alerted.json", {"version": 2, "alerted": ["new-trade"]})
        result = self.run_persister()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"status": "persisted"', result.stdout)
        self.assertIn('"alerted.json"', result.stdout)
        updated = json.loads(self.remote_show("data/alerted.json"))
        self.assertEqual(updated["alerted"], ["new-trade"])
        for name, content in before.items():
            self.assertEqual(self.remote_show(f"data/{name}"), content, name)
        self.assertEqual(
            run_git(
                None,
                "--git-dir",
                str(self.origin),
                "rev-parse",
                "refs/heads/state:data/market_history.sqlite3",
            ).stdout.strip(),
            history_blob,
        )
        self.assertEqual(
            run_git(
                None,
                "--git-dir",
                str(self.origin),
                "rev-parse",
                "refs/heads/state:data/public_dashboard_history.sqlite3",
            ).stdout.strip(),
            public_history_blob,
        )

    def test_invalid_or_market_artifact_does_not_change_durable_state(self):
        self.create_state_branch()
        before = self.remote_state_sha()
        self.write_artifact("alerted.json", {"version": 2, "alerted": ["new-trade"]})
        (self.artifact / "robase_price_history.json").write_text("{}", encoding="utf-8")

        result = self.run_persister()

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.remote_state_sha(), before)

    def test_non_directory_artifact_is_rejected(self):
        artifact_file = self.root / "artifact-file"
        artifact_file.write_text("not a directory", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.persist_failed_scan_checkpoints",
                "--repository",
                str(self.repository),
                "--artifact-dir",
                str(artifact_file),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a directory", result.stderr)

    def test_empty_checkpoint_artifact_is_a_noop(self):
        self.create_state_branch()
        before = self.remote_state_sha()

        result = self.run_persister()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no_checkpoints", result.stdout)
        self.assertEqual(self.remote_state_sha(), before)

    def test_symlinked_checkpoint_artifact_is_rejected(self):
        self.write_artifact("alerted.json", {"version": 2, "alerted": ["new-trade"]})
        outside = self.root / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        (self.artifact / "seen_ads.json").symlink_to(outside)

        result = self.run_persister()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr)

