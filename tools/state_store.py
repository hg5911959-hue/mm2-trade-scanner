"""Atomic state-file persistence helpers shared by scanner components."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def _fsync_parent_directory(path: Path) -> None:
    """Best-effort fsync of the containing directory after an atomic rename.

    Flushing the file contents alone does not make the new directory entry
    durable across a sudden host crash. Some platforms/filesystems do not allow
    opening or syncing directories, so retain the existing atomic-write
    behavior when directory fsync is unsupported.
    """
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        descriptor = os.open(path.parent, flags)
    except OSError:
        return
    try:
        try:
            os.fsync(descriptor)
        except OSError:
            pass
    finally:
        try:
            os.close(descriptor)
        except OSError:
            # Directory syncing is a best-effort durability enhancement; a
            # close error must not turn a completed atomic replacement into
            # an apparent scanner-state write failure.
            pass


def atomic_write_text(path, content):
    """Atomically write text through a unique same-directory temporary file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        _fsync_parent_directory(path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
