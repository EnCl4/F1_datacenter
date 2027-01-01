"""The drives that are recorded but that this version can't show yet (feature 012, D9 and 5.5).

Ingest writes the list while it holds the write lock, and the library only counts it. The list
can be made again from the recordings, so it is part of `derived/`, and a file that can't be
read counts as empty.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from rdc.config import Paths
from rdc.store import layout

WAITING_FILE = "waiting.json"


@dataclass(frozen=True)
class WaitingDrive:
    game: str
    """As in the library: ``assetto_corsa``."""
    session_type_name: str
    track_name: str


def waiting_path(paths: Paths) -> Path:
    return paths.derived_dir / WAITING_FILE


def read_waiting(paths: Paths) -> dict[str, WaitingDrive]:
    """Session uid -> the drive, for every drive in the list."""
    try:
        entries = json.loads(waiting_path(paths).read_text(encoding="utf-8"))
        return {uid: WaitingDrive(**entry) for uid, entry in entries.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def set_waiting(paths: Paths, session_uid: str, drive: WaitingDrive | None) -> None:
    """Put a drive in the list, or take it out with None. The caller holds the write lock.

    Raises:
        OSError: the file couldn't be written; it stays as it was.
    """
    before = read_waiting(paths)
    after = {uid: known for uid, known in before.items() if uid != session_uid}
    if drive is not None:
        after[session_uid] = drive
    if after == before:
        return
    path = waiting_path(paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + layout.TEMP_SUFFIX)
    entries = {uid: asdict(known) for uid, known in sorted(after.items())}
    temp.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    layout.when_free(lambda: os.replace(temp, path))


def count_waiting(paths: Paths) -> list[dict]:
    """How many drives of each game and type wait, for the library's status.

    A drive whose recordings were deleted, or that is in the library by now, doesn't count.
    """
    listed = read_waiting(paths)
    if not listed:
        return []
    waiting = listed.keys() & set(_recorded(paths)) - layout.readable_session_dirs(paths).keys()
    found = Counter((listed[uid].game, listed[uid].session_type_name) for uid in waiting)
    return [
        {"game": game, "session_type_name": type_name, "drives": drives}
        for (game, type_name), drives in sorted(found.items())
    ]


def _recorded(paths: Paths) -> Iterator[str]:
    """The drive of each recording: `<start>_<drive>.f1raw`."""
    for path in layout.raw_logs(paths):
        yield path.name.split(".f1raw")[0].rpartition("_")[2]
