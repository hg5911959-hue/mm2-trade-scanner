from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.state_store import atomic_write_text


class AtomicStateStoreTests(unittest.TestCase):
    def test_atomic_write_flushes_file_and_parent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "nested" / "scanner-state.json"
            real_fsync = os.fsync

            with patch("tools.state_store.os.fsync", wraps=real_fsync) as fsync:
                atomic_write_text(target, '{"ok": true}\n')

            self.assertEqual(target.read_text(encoding="utf-8"), '{"ok": true}\n')
            self.assertEqual(fsync.call_count, 2)
            self.assertEqual(
                sorted(path.name for path in target.parent.iterdir()),
                [target.name],
            )

    def test_atomic_write_replaces_existing_file_without_stale_temp_files(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "scanner-state.json"
            target.write_text("old\n", encoding="utf-8")

            atomic_write_text(target, "new\n")

            self.assertEqual(target.read_text(encoding="utf-8"), "new\n")
            self.assertEqual(
                sorted(path.name for path in Path(directory).iterdir()),
                [target.name],
            )


if __name__ == "__main__":
    unittest.main()
