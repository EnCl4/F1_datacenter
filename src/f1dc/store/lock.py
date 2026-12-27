"""T007 -- the write lock shared by ingest and session deletion (FR-031, research R7).

Constitution 1.1.0 added a second writer to the derived store: deleting a session. The two
must never interleave. A deletion during an ingest could otherwise remove a directory
ingest is about to rename into place, or the reverse.

The operating system holds the lock, on one byte of an open file, and frees it the moment
its holder ends, however it ends (feature 007). The file itself stays and means nothing by
existing; its content only tells who holds the lock, or who held it last.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from f1dc.config import Paths

if os.name == "nt":
    import msvcrt
else:
    import fcntl

LOCK_NAME = ".write.lock"

#: Far beyond the content: Windows blocks reading a locked byte, and the owner must stay readable.
LOCK_OFFSET = 2**30


class WriteLockBusy(Exception):
    """Another writer holds the lock."""

    def __init__(self, holder: str) -> None:
        super().__init__(holder)
        self.holder = holder


def lock_path(paths: Paths) -> Path:
    return paths.derived_dir / LOCK_NAME


def _describe(path: Path) -> str:
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        return f"{info.get('owner', 'another process')} (since {time.ctime(info.get('since', 0))})"
    except (OSError, ValueError):
        return "another process"


def _lock(fd: int) -> None:
    """Raises OSError if another open file has the lock."""
    if os.name == "nt":
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd: int) -> None:
    if os.name == "nt":
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def write_lock(paths: Paths, owner: str) -> Iterator[None]:
    """Hold the derived store's write lock for the duration of the block.

    Raises:
        WriteLockBusy: another writer holds the lock.
    """
    path = lock_path(paths)
    path.parent.mkdir(parents=True, exist_ok=True)

    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    try:
        try:
            _lock(fd)
        except OSError:
            raise WriteLockBusy(_describe(path)) from None
        try:
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            info = {"owner": owner, "pid": os.getpid(), "since": time.time()}
            os.write(fd, json.dumps(info).encode())
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)
