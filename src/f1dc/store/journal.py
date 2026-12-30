"""What is being deleted right now, so that a drive is never half deleted (feature 009, R4.2).

A drive is several files and a folder, and they can't all be renamed in one step. The process
can end between any two steps: the recorder window ends its command, the PC is switched off.
So ``deleting.json`` is written before anything changes, and says what to do with a deletion
that was interrupted:

1. The deletion is written down: what gets another name, and whether it adds a note.
2. The note is added, and everything gets its other name. Nothing is lost yet.
3. The entry becomes **final**, in one step: the file is replaced. Only from here on is the
   drive deleted.
4. The renamed files are removed, and then the entry.

``recover`` undoes an entry that isn't final and finishes one that is. Files with those names
but without an entry, from before this feature, are left alone: nothing says that they may go.

Only while holding the write lock. Standard library only, apart from other light modules.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from f1dc.config import Paths
from f1dc.store import layout
from f1dc.store.notes import NotesUnreadable, remove_note
from f1dc.store.recorder import is_gone

log = logging.getLogger("f1dc.store")

JOURNAL_FILE = "deleting.json"

TOMBSTONE_SUFFIX = ".deleted"
"""At the end of a recording's name. Such a file isn't a recording to anything here."""

DELETING_PREFIX = ".deleting-"
"""Before the name of a session's folder. The library doesn't see such a folder."""


@dataclass(frozen=True)
class Deletion:
    session_uid: str
    moves: tuple[tuple[Path, Path], ...]
    """Each file or folder, and the name it gets until it is removed."""

    adds_note: bool
    """Whether its note is new, so that undoing it also takes the note back."""


def journal_path(paths: Paths) -> Path:
    """Next to ``derived/`` and not in it: that one may be removed at any time."""
    return paths.data_dir / JOURNAL_FILE


def is_pending(paths: Paths) -> bool:
    """True if a deletion was interrupted, or left something behind."""
    return not is_gone(journal_path(paths))


def plan(
    paths: Paths,
    session_uid: str,
    recordings: list[Path],
    folders: list[Path],
    *,
    adds_note: bool,
) -> Deletion:
    """Give each of them a name that isn't taken: an earlier deletion may have left something."""
    moves = []
    for path in recordings:
        moves.append((path, _free(path, lambda n, p=path: f"{p.name}{n}{TOMBSTONE_SUFFIX}")))
    for path in folders:
        # Not `.<uid>.old` as it is: with that end, it would be taken for an old version.
        name = f"old-{session_uid}" if path.name.startswith(".") else path.name
        moves.append((path, _free(path, lambda n, p=name: f"{DELETING_PREFIX}{p}{n}")))
    return Deletion(session_uid, tuple(moves), adds_note)


def _free(path: Path, name) -> Path:
    number, target = 1, path.with_name(name(""))
    while not is_gone(target):
        number += 1
        target = path.with_name(name(f".{number}"))
    return target


# ---------------------------------------------------------------- the steps


def begin(paths: Paths, deletion: Deletion) -> None:
    """Step 1. Nothing may change before it."""
    _write(paths, [*_read(paths), (deletion, False)])


def make_final(paths: Paths, deletion: Deletion) -> None:
    """Step 3. If it raises, the deletion isn't final."""
    entries = _read(paths)
    if all(d != deletion for d, _final in entries):
        raise OSError(f"{JOURNAL_FILE} was changed by another program")
    _write(paths, [(d, final or d == deletion) for d, final in entries])


def undo(paths: Paths, deletion: Deletion) -> None:
    """Back to how it was before ``begin``.

    Raises:
        OSError: something couldn't be put back. The entry stays, so ``recover`` tries again.
    """
    failed: OSError | None = None
    for source, tombstone in reversed(deletion.moves):
        if is_gone(tombstone):
            continue
        if not is_gone(source):
            log.warning("%s is back already, so %s was left there", source.name, tombstone.name)
            continue
        try:
            layout.rename_when_free(tombstone, source)
        except OSError as exc:  # the others still go back
            failed = exc
    if failed is not None:
        raise failed
    if deletion.adds_note:
        try:
            remove_note(paths, deletion.session_uid)
        except NotesUnreadable as exc:  # then nobody can see the note either
            log.warning("%s", exc)
    _drop(paths, deletion)


def finish(paths: Paths, deletion: Deletion) -> list[Path]:
    """Step 4, only when it is final. Returns what couldn't be removed yet: it stays hidden, and
    ``recover`` tries again."""
    left = []
    for _source, tombstone in deletion.moves:
        try:
            if tombstone.is_dir():
                shutil.rmtree(tombstone)
            else:
                tombstone.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("could not remove %s: %s", tombstone.name, exc)
            left.append(tombstone)
    if not left:
        try:
            _drop(paths, deletion)
        except OSError as exc:  # it names nothing that exists any more
            log.warning("could not update %s: %s", JOURNAL_FILE, exc)
    return left


def recover(paths: Paths) -> None:
    """Undo or finish what was interrupted.

    Raises:
        OSError: a drive couldn't be put back whole, or the file can't be read.
    """
    for deletion, final in _read(paths):
        if final:
            finish(paths, deletion)
        else:
            undo(paths, deletion)


# ---------------------------------------------------------------- the file


def _drop(paths: Paths, deletion: Deletion) -> None:
    entries = _read(paths)
    left = [entry for entry in entries if entry[0] != deletion]
    if left == entries:
        return
    if left:
        _write(paths, left)
    else:
        layout.when_free(lambda: journal_path(paths).unlink(missing_ok=True))


def _write(paths: Paths, entries: list[tuple[Deletion, bool]]) -> None:
    """Whole or not at all, and on the disk before anything that follows."""

    def name(path: Path) -> str:
        return path.relative_to(paths.data_dir).as_posix()

    target = journal_path(paths)
    temp = target.with_name(target.name + layout.TEMP_SUFFIX)
    text = json.dumps(
        [
            {
                "session_uid": deletion.session_uid,
                "final": final,
                "adds_note": deletion.adds_note,
                "moves": [[name(source), name(tombstone)] for source, tombstone in deletion.moves],
            }
            for deletion, final in entries
        ],
        indent=1,
    )
    with temp.open("w", encoding="utf-8") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    layout.when_free(lambda: os.replace(temp, target))


def _read(paths: Paths) -> list[tuple[Deletion, bool]]:
    try:
        text = layout.when_free(lambda: journal_path(paths).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    try:
        return [_entry(paths, raw) for raw in json.loads(text)]
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        # Guessing could remove a drive that nobody wanted to delete, or hide half of one.
        raise OSError(
            f"{JOURNAL_FILE} is damaged. It says which recordings were being deleted, so "
            f"nothing was changed"
        ) from exc


def _entry(paths: Paths, raw: dict) -> tuple[Deletion, bool]:
    if not isinstance(raw["final"], bool) or not isinstance(raw["adds_note"], bool):
        raise ValueError("neither true nor false")
    moves = tuple(
        (_inside(paths, source), _inside(paths, tombstone, hidden=True))
        for source, tombstone in raw["moves"]
    )
    return Deletion(str(raw["session_uid"]), moves, raw["adds_note"]), raw["final"]


def _inside(paths: Paths, name: str, *, hidden: bool = False) -> Path:
    """Only something directly in one of the two folders, and only a hidden name is ever
    removed."""
    path = paths.data_dir / PurePosixPath(name)
    if ".." in path.parts or path.parent not in (paths.raw_dir, paths.sessions_dir):
        raise ValueError(f"not a recording or a session: {name}")
    if hidden and not (
        path.name.endswith(TOMBSTONE_SUFFIX)
        if path.parent == paths.raw_dir
        else path.name.startswith(DELETING_PREFIX)
    ):
        raise ValueError(f"not a hidden name: {name}")
    return path
