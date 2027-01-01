"""The notes of deleted drives (feature 009, design D8 and 4.4).

A note is the only thing that can't be rebuilt from the recordings, so the file is next to
`derived/` and not in it, and a file that can't be read is never written over.
"""

from __future__ import annotations

import json
import math
import os
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path

from rdc.config import Paths
from rdc.store import layout

NOTES_FILE = "deleted_drives.json"


@dataclass(frozen=True)
class Note:
    session_uid: str
    """Only to know that it is the same drive (R7.9)."""
    started_at: str
    """ISO 8601, as the session in the library holds it."""
    track_id: int
    session_type: int
    duration_s: float
    full_laps: int
    track_name: str | None = None
    session_type_name: str | None = None
    """Only for Assetto Corsa: the app can't find these names by their numbers (feature 012)."""


NAMES = {"track_name", "session_type_name"}
FIELDS = {f.name for f in fields(Note)} - NAMES


class NotesUnreadable(Exception):
    """The file is damaged or can't be opened. The message is for the driver."""


def notes_path(paths: Paths) -> Path:
    return paths.data_dir / NOTES_FILE


def _checked(entry: object) -> Note:
    """The note that *entry* holds, or ValueError. A key too many counts: writing the file
    again would lose it."""
    if not isinstance(entry, dict) or entry.keys() - NAMES != FIELDS:
        raise ValueError("not a note")
    note = Note(**entry)
    if not isinstance(note.session_uid, str) or not isinstance(note.started_at, str):
        raise ValueError("not a text")
    if not all(isinstance(entry[name], str) for name in entry.keys() & NAMES):
        raise ValueError("not a name")
    datetime.fromisoformat(note.started_at)
    if not all(type(v) is int for v in (note.track_id, note.session_type, note.full_laps)):
        raise ValueError("not a whole number")
    if type(note.duration_s) not in (int, float) or not math.isfinite(note.duration_s):
        raise ValueError("not a length of time")
    if note.duration_s < 0 or note.full_laps < 0:
        raise ValueError("below zero")
    return note


def _entry(note: Note) -> dict:
    """The note as the file holds it: without the names if it has none."""
    return {k: v for k, v in asdict(note).items() if k not in NAMES or v is not None}


def read_notes(paths: Paths) -> list[Note]:
    """Every note, in the order written. No file: no notes.

    Raises:
        NotesUnreadable: the file is there and can't be read.
    """
    try:
        entries = json.loads(notes_path(paths).read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            raise ValueError("not a list")
        return [_checked(entry) for entry in entries]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as exc:
        raise NotesUnreadable(
            f"The notes of deleted drives can't be read: {NOTES_FILE} is damaged or can't be "
            f"opened, and was left as it is."
        ) from exc


def add_note(paths: Paths, note: Note) -> bool:
    """Save the note. False, and nothing written, if this drive already has one.

    The caller must hold the write lock (`rdc.store.lock.write_lock`): the file is read and
    then replaced, and another writer in between would be lost.

    Raises:
        NotesUnreadable: the file is damaged; it stays as it is.
        ValueError: the note holds something that couldn't be read back.
        OSError: the file couldn't be written; it stays as it was.
    """
    _checked(_entry(note))
    notes = read_notes(paths)
    if any(n.session_uid == note.session_uid for n in notes):
        return False
    _write(paths, [*notes, note])
    return True


def remove_note(paths: Paths, session_uid: str) -> bool:
    """Remove the note of this drive for good. False if it has none.

    The caller must hold the write lock, as for `add_note`.

    Raises:
        NotesUnreadable: the file is damaged; it stays as it is.
        OSError: the file couldn't be written; it stays as it was.
    """
    notes = read_notes(paths)
    left = [n for n in notes if n.session_uid != session_uid]
    if len(left) == len(notes):
        return False
    _write(paths, left)
    return True


def _write(paths: Paths, notes: list[Note]) -> None:
    """Whole or not at all: a temporary file, on the disk, then renamed into place."""
    target = notes_path(paths)
    temp = target.with_name(target.name + layout.TEMP_SUFFIX)
    try:
        with temp.open("w", encoding="utf-8") as out:
            json.dump([_entry(n) for n in notes], out, indent=1)
            out.flush()
            os.fsync(out.fileno())
        # Windows refuses to replace a file that somebody is reading.
        give_up = time.monotonic() + layout.RENAME_FOR_SECONDS
        while True:
            try:
                os.replace(temp, target)
                return
            except PermissionError:
                if time.monotonic() >= give_up:
                    raise
            time.sleep(layout.RENAME_EVERY_SECONDS)
    finally:
        temp.unlink(missing_ok=True)
