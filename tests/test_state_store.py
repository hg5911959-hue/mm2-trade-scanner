from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from test_support import IsolatedDataTestCase
from tools.state_store import atomic_write_text


class AtomicStateStoreTests(IsolatedDataTestCase):
    def test_atomic_write_flushes_file_and_parent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "nested" / "scanner-state.json"
            real_fsync = os.fsync

            with patch("tools.state_store.os.fsync", wraps=real_fsync) as fsync:
                atomic_write_text(target, '{"ok": true}\n')

            self.assertEqual(target.read_text(encoding="utf-8"), '{"ok": true}\n')
            self.assertEqual(fsync.call_count, 2)
            self.assertEqual(sorted(path.name for path in target.parent.iterdir()), [target.name])

    def test_atomic_write_replaces_existing_file_without_stale_temp_files(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "scanner-state.json"
            target.write_text("old\n", encoding="utf-8")
            atomic_write_text(target, "new\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "new\n")
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), [target.name])

    def test_atomic_write_keeps_atomic_behavior_when_directory_fsync_is_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "scanner-state.json"
            real_fsync = os.fsync
            calls = 0

            def fsync_file_then_reject_directory(descriptor):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return real_fsync(descriptor)
                raise OSError("directory fsync unsupported")

            with patch("tools.state_store.os.fsync", side_effect=fsync_file_then_reject_directory):
                atomic_write_text(target, "durable file contents\n")

            self.assertEqual(target.read_text(encoding="utf-8"), "durable file contents\n")
            self.assertEqual(calls, 2)
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), [target.name])

    def test_atomic_write_keeps_atomic_behavior_when_directory_open_is_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "scanner-state.json"
            real_open = os.open
            directory_flag = getattr(os, "O_DIRECTORY", 0)

            def open_file_but_reject_directory(path, flags, *args, **kwargs):
                if directory_flag and flags & directory_flag:
                    raise OSError("directory open unsupported")
                return real_open(path, flags, *args, **kwargs)

            with patch("tools.state_store.os.open", side_effect=open_file_but_reject_directory):
                atomic_write_text(target, "state\n")

            self.assertEqual(target.read_text(encoding="utf-8"), "state\n")
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), [target.name])

    def test_directory_close_error_does_not_fail_completed_atomic_write(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "scanner-state.json"
            real_close = os.close
            calls = 0

            def close_directory_then_raise(descriptor):
                nonlocal calls
                calls += 1
                real_close(descriptor)
                if calls == 2:
                    raise OSError("directory close reported an error")

            with patch("tools.state_store.os.close", side_effect=close_directory_then_raise):
                atomic_write_text(target, "state remains committed\n")

            self.assertEqual(target.read_text(encoding="utf-8"), "state remains committed\n")
            self.assertEqual(calls, 1)
