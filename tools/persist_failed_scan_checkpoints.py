"""Persist only validated scanner checkpoints after a failed production scan."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from tools.validate_state import CHECKPOINT_STATE_FILES, validate_checkpoint_state


def _git(repository: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "git command failed").strip()
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {detail[:500]}")
    return result


def persist_failed_scan_checkpoints(
    repository: str | Path,
    artifact_directory: str | Path,
) -> dict[str, object]:
    """Merge a validated checkpoint subset into an existing origin/state branch.

    Missing files are left untouched. Market caches/history and successful-scan
    timestamps are never copied. Pushes are fast-forward only; races fail safely.
    """
    repo = Path(repository).resolve()
    artifact = Path(artifact_directory).absolute()
    errors = validate_checkpoint_state(artifact)
    if errors:
        raise ValueError("; ".join(errors))

    checkpoint_files = sorted(
        name for name in CHECKPOINT_STATE_FILES if (artifact / name).is_file()
    )
    if not checkpoint_files:
        return {"status": "no_checkpoints", "updated_files": []}

    remote = _git(
        repo,
        "ls-remote",
        "--exit-code",
        "--heads",
        "origin",
        "refs/heads/state",
        check=False,
    )
    if remote.returncode == 2 and not remote.stdout.strip():
        return {"status": "missing_state_branch", "updated_files": []}
    if remote.returncode != 0 or not remote.stdout.strip():
        detail = (remote.stderr or remote.stdout or "unable to verify state branch").strip()
        raise RuntimeError(f"could not verify durable state branch: {detail[:500]}")

    _git(repo, "fetch", "origin", "refs/heads/state")
    _git(repo, "checkout", "--detach", "FETCH_HEAD")
    if _git(repo, "diff", "--quiet", check=False).returncode != 0:
        raise RuntimeError("durable state checkout is unexpectedly dirty")
    if _git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
        raise RuntimeError("durable state checkout has unexpected staged changes")

    data_directory = repo / "data"
    if data_directory.is_symlink():
        raise RuntimeError("durable state data directory is a symlink")
    data_directory.mkdir(exist_ok=True)
    for name in checkpoint_files:
        source = artifact / name
        target = data_directory / name
        if source.is_symlink() or target.is_symlink():
            raise RuntimeError(f"refusing symlinked checkpoint: {name}")
        shutil.copy2(source, target)
        _git(repo, "add", "--", f"data/{name}")

    staged = _git(repo, "diff", "--cached", "--quiet", check=False)
    if staged.returncode not in (0, 1):
        raise RuntimeError("could not inspect staged checkpoint changes")
    if staged.returncode == 1:
        _git(repo, "config", "user.name", "github-actions[bot]")
        _git(repo, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        _git(repo, "commit", "-m", "chore(state): persist validated checkpoints after failed scan")
        # Deliberately no --force: concurrent writers must cause a safe failure.
        _git(repo, "push", "origin", "HEAD:refs/heads/state")

    _git(repo, "fetch", "origin", "refs/heads/state")
    with tempfile.TemporaryDirectory(prefix="mm2-checkpoint-verify-") as temporary:
        verify_root = Path(temporary)
        for name in sorted(CHECKPOINT_STATE_FILES):
            result = _git(
                repo,
                "show",
                f"FETCH_HEAD:data/{name}",
                check=False,
            )
            if result.returncode == 0:
                (verify_root / name).write_text(result.stdout, encoding="utf-8")
            elif "path '" not in result.stderr:
                # A missing allowlisted file is valid; malformed git/object errors are not.
                raise RuntimeError(f"could not verify persisted checkpoint {name}")
        for name in checkpoint_files:
            persisted = (verify_root / name).read_text(encoding="utf-8")
            expected = (artifact / name).read_text(encoding="utf-8")
            if persisted != expected:
                raise RuntimeError(f"persisted checkpoint content differs from artifact: {name}")
        verification_errors = validate_checkpoint_state(verify_root)
        if verification_errors:
            raise RuntimeError(
                "persisted checkpoint verification failed: "
                + "; ".join(verification_errors)
            )

    return {
        "status": "persisted" if staged.returncode == 1 else "unchanged",
        "updated_files": checkpoint_files if staged.returncode == 1 else [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=".")
    parser.add_argument("--artifact-dir", required=True)
    args = parser.parse_args()
    result = persist_failed_scan_checkpoints(args.repository, args.artifact_dir)
    print("[checkpoint-persist-audit] " + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
