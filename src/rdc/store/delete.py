"""T016 -- permanently deleting a session (feature 003 User Story 7, research R7), and the
drives that the driver doesn't want when the recorder window is closed (feature 009).

It destroys the one artifact the system cannot regenerate, so it is built to fail safe:

1. **Every check before anything moves.** In the library, the typed confirmation must equal the
   circuit name -- checked HERE, never trusted from a page (FR-028). From the recorder window,
   only what that window recorded can go. The session being recorded cannot be deleted, and nor
   can a recording that also holds another session (FR-030).
2. **The write lock**, shared with ingest, so the two never interleave (FR-031). What an
   interrupted run left is cleaned up first: a leftover old version of the session would
   otherwise bring it back (feature 007).
3. **The note first** (D9), then every recording and the session's folder get another name,
   which ingest and the library ignore. If one step fails, all are undone and NOTHING is
   deleted. ``rdc.store.journal`` holds what is going on, so a process that is ended between
   two steps doesn't leave half a drive either.
4. **Then remove**, and report exactly what went and what did not (FR-032). Anything left
   behind is hidden, cannot come back, and the next run tries to remove it again.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from rdc.config import Paths
from rdc.ingest import recorded
from rdc.ingest.ac.names import FIRST_NUMBER
from rdc.store import catalog, journal, layout
from rdc.store.lock import WriteLockBusy, write_lock
from rdc.store.notes import FIELDS, NAMES, Note, NotesUnreadable, add_note, read_notes
from rdc.store.recorder import recorder_status
from rdc.store.window import started_at

log = logging.getLogger("rdc.store")

RENAME_FOR_SECONDS = 2.0
"""How long a file may be open in another program: a virus scanner, or a page being read."""

LOCK_FOR_SECONDS = 60.0
LOCK_EVERY_SECONDS = 0.2

BUTTON_GONE_AFTER_SECONDS = 0.5
"""After a wait, the recorder window offers "Keep everything" until it has read that the work
begins. It looks every 0.1 s."""


@dataclass
class DeleteReport:
    session_uid: str
    removed: list[str] = field(default_factory=list)
    left_behind: list[str] = field(default_factory=list)
    has_note: bool = False
    """Whether a note of the drive stays in the calendar."""

    def to_dict(self) -> dict:
        return {
            "deleted": not self.left_behind,
            "session_uid": self.session_uid,
            "removed": self.removed,
            "left_behind": self.left_behind,
        }


class DeleteError(Exception):
    """``reason`` is one sentence for the driver, who reads it below the name of the drive."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int,
        report: DeleteReport | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.report = report
        self.reason = reason or f"{message.rstrip('.')}."


def raw_logs_for(paths: Paths, session_uid: str) -> list[Path]:
    return [
        p for p in layout.raw_logs(paths)
        if p.name.split(".f1raw")[0].endswith(f"_{session_uid}")
    ]


# ---------------------------------------------------------------- one drive, for every caller


def _delete_drive(
    paths: Paths,
    session_uid: str,
    recordings: list[Path],
    *,
    from_library: bool,
    whole: bool,
    may_go: Callable[[], None] = lambda: None,
) -> DeleteReport:
    """Delete these recordings, and with ``from_library`` the session too: all of it or nothing.

    The caller holds the write lock, has called ``_recover``, and has made its checks.
    ``whole``: whether nothing of the drive stays, so that it leaves a note. ``may_go`` is
    asked once more at the last moment, and raises DeleteError if the answer has changed.
    """
    before = {path.name for path in raw_logs_for(paths, session_uid)}
    folders = []
    if from_library:
        # recover couldn't remove the old one, and it would become the session again
        for folder in (
            layout.session_dir(paths, session_uid),
            layout.old_session_dir(paths, session_uid),
        ):
            if folder.exists():
                folders.append(folder)

    note, noted = _note(paths, session_uid, whole=whole)
    deletion = journal.plan(
        paths, session_uid, recordings, folders, adds_note=note is not None and not noted
    )

    doing = "write down what is deleted"
    try:
        journal.begin(paths, deletion)
        if deletion.adds_note:
            doing = "save its note for the calendar"
            add_note(paths, note)
        for source, tombstone in deletion.moves:
            doing = f"delete {source.name}"
            layout.rename_when_free(source, tombstone, RENAME_FOR_SECONDS)
        doing = "check it once more"
        if {path.name for path in raw_logs_for(paths, session_uid)} - before:
            raise _more_recorded()
        may_go()
        doing = "write down that it is deleted"
        journal.make_final(paths, deletion)
    except Exception as exc:  # when the process is ended instead, recover undoes it
        raise _undone(paths, deletion, doing, exc) from exc

    report = DeleteReport(session_uid, has_note=note is not None or noted)
    left = set(journal.finish(paths, deletion))
    for source, tombstone in deletion.moves:
        if tombstone in left:
            report.left_behind.append(str(tombstone))
        else:
            report.removed.append(str(source))
    return report


def _note(paths: Paths, session_uid: str, *, whole: bool) -> tuple[Note | None, bool]:
    """The note this drive leaves, and whether it has one already. None without a full lap, or
    if a part of the drive stays.

    The only place that makes a note, so it is the same however the drive is deleted. Damaged
    notes refuse every deletion, also of a drive that needs none.
    """
    try:
        noted = any(note.session_uid == session_uid for note in read_notes(paths))
        drive = recorded.whole_drive(paths, session_uid) if whole else None
    except NotesUnreadable as exc:
        raise DeleteError(
            "notes_unreadable", f"{exc} Nothing was deleted.", 500, reason=str(exc)
        ) from exc
    except OSError as exc:
        raise DeleteError(
            "delete_failed",
            f"Could not read it ({exc}), so there would be no note of it; nothing was deleted",
            500,
            reason=f"It couldn't be read: {_plain(exc)}.",
        ) from exc
    if drive is None or not drive["full_laps"]:
        return None, noted
    named = FIELDS | NAMES if drive["track_id"] >= FIRST_NUMBER else FIELDS
    return Note(**{name: drive[name] for name in named}), noted


def _undone(paths: Paths, deletion: journal.Deletion, doing: str, exc: Exception) -> DeleteError:
    """Undo everything, and say what failed."""
    end, reason_end = "nothing was deleted", ""
    try:
        journal.undo(paths, deletion)
    except Exception:
        log.exception("could not undo the deletion of %s", deletion.session_uid)
        end = "it is hidden now, and comes back the next time the library is opened"
        reason_end = " It comes back the next time the library is opened."
    if isinstance(exc, DeleteError):
        exc.message = f"{exc.message}; {end}"
        exc.reason += reason_end
        return exc
    if doing.startswith("delete "):
        reason = f"It couldn't be deleted: {_plain(exc)}."
    elif "note" in doing:
        reason = f"Its note for the calendar couldn't be saved: {_plain(exc)}."
    else:
        reason = f"The deletion couldn't be prepared: {_plain(exc)}."
    return DeleteError(
        "delete_failed", f"Could not {doing} ({exc}); {end}", 500, reason=reason + reason_end
    )


def _plain(exc: Exception) -> str:
    """What went wrong, for the driver: the text of an OSError holds whole paths."""
    if isinstance(exc, PermissionError):
        return "it is open in another program"
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror.rstrip(". ")
    return str(exc).rstrip(". ") or type(exc).__name__


def _more_recorded() -> DeleteError:
    return DeleteError(
        "session_recording",
        "More of this drive was recorded in the meantime",
        409,
        reason="More of it was recorded after you were asked.",
    )


def _recover(paths: Paths) -> None:
    try:
        layout.recover(paths)
    except OSError as exc:
        raise DeleteError(
            "delete_failed",
            f"Could not clean up after an interrupted run ({exc}); nothing was deleted",
            500,
            reason=f"The library couldn't be put in order first: {_plain(exc)}.",
        ) from exc


def _check_not_recording(paths: Paths, session_uid: str) -> None:
    status = recorder_status(paths.status_path)
    live = status.get("session") or {}
    if status.get("recording") and str(live.get("uid")) == session_uid:
        raise DeleteError(
            "session_recording",
            "This session is being recorded right now; stop the recorder before deleting it",
            409,
            reason="It is being recorded right now.",
        )


# ---------------------------------------------------------------- from the library


def _other_sessions_sharing(paths: Paths, session: dict) -> list[str]:
    """Sessions interpreted from the same recording as this one."""

    def read() -> list[tuple]:
        with catalog.connect(paths, [catalog.SESSION_VIEW]) as con:
            return con.execute(
                f"SELECT session_uid FROM {catalog.SESSION_VIEW} "
                f"WHERE recording_id = ? AND session_uid <> ?",
                [session["recording_id"], session["session_uid"]],
            ).fetchall()

    rows = catalog.read_retrying(read)
    return [r[0] for r in rows]


def check(paths: Paths, session_uid: str, confirm: str | None) -> dict:
    """Every refusal, before anything is touched. Returns the session."""
    session = catalog.get_session(paths, session_uid)
    if session is None:
        raise DeleteError("session_not_found", f"No session with uid {session_uid}", 404)

    if confirm is None or not confirm.strip():
        raise DeleteError(
            "confirmation_required",
            f"Type the circuit name ({session['track_name']}) to confirm the deletion",
            400,
        )
    if confirm.strip().casefold() != session["track_name"].strip().casefold():
        raise DeleteError(
            "confirmation_mismatch",
            f"The name typed does not match {session['track_name']}; nothing was deleted",
            400,
        )

    _check_not_recording(paths, session_uid)

    others = _other_sessions_sharing(paths, session)
    if others:
        raise DeleteError(
            "shared_recording",
            f"Its recording also holds {len(others)} other session(s) "
            f"({', '.join(others)}); deleting it would destroy them too, so nothing was deleted",
            409,
        )
    return session


def delete_session(paths: Paths, session_uid: str, confirm: str | None) -> DeleteReport:
    """Delete a session of the library with all its recordings, and leave a note of it."""
    check(paths, session_uid, confirm)
    try:
        with write_lock(paths, f"delete {session_uid}"):
            _recover(paths)
            check(paths, session_uid, confirm)  # it may have changed until the lock was ours
            report = _delete_drive(
                paths,
                session_uid,
                raw_logs_for(paths, session_uid),
                from_library=True,
                whole=True,
                may_go=lambda: _check_not_recording(paths, session_uid),
            )
            if session_uid in catalog.get_starred(paths):
                catalog.set_starred(paths, session_uid, False)
    except WriteLockBusy as exc:
        raise DeleteError(
            "busy",
            f"Recordings are being processed by {exc.holder}; try again when it finishes",
            409,
        ) from exc

    if report.left_behind:
        raise DeleteError(
            "partial_delete",
            "The session was removed from the library, but some files could not be "
            "deleted. They are hidden and cannot come back, and are removed the next time "
            "recordings are processed.",
            500,
            report,
        )
    return report


# ---------------------------------------------------------------- from the recorder window


def delete_window_drives(
    paths: Paths,
    since: float,
    session_uids: Iterable[str],
    say: Callable[[dict], None],
    *,
    listed: float,
    lock_for_s: float = LOCK_FOR_SECONDS,
) -> bool:
    """Delete the drives that the driver chose when the window was closed (design 4.3).

    ``since``: when the window opened. ``listed``: when it listed its drives; what was recorded
    later isn't what the driver was asked about. ``say`` gets one line for each drive, and
    before that ``waiting`` if the lock is taken, and ``working`` before anything changes.

    Returns True if every drive was deleted.
    """
    uids = list(dict.fromkeys(session_uids))
    waited = False

    def waiting(holder: str) -> None:
        nonlocal waited
        waited = True
        say({"waiting": holder})

    all_deleted = True
    try:
        with _lock_within(paths, "the recorder window", lock_for_s, waiting):
            say({"working": True})
            if waited:
                time.sleep(BUTTON_GONE_AFTER_SECONDS)
            for uid in uids:
                line = _delete_window_drive(paths, since, uid, listed)
                all_deleted = all_deleted and line["deleted"]
                say(line)
    except WriteLockBusy:
        for uid in uids:
            reason = "The library was still busy, so it was kept. You can delete it there."
            say({"session_uid": uid, "deleted": False, "reason": reason})
        return False
    return all_deleted


@contextmanager
def _lock_within(
    paths: Paths, owner: str, seconds: float, waiting: Callable[[str], None]
) -> Iterator[None]:
    """The write lock, or WriteLockBusy after this time. ``waiting`` is called once."""
    give_up = time.monotonic() + seconds
    told = False
    with ExitStack() as held:
        while True:
            try:
                held.enter_context(write_lock(paths, owner))
                break
            except WriteLockBusy as exc:
                if not told:
                    told = True
                    waiting(exc.holder)
                if time.monotonic() >= give_up:
                    raise
            time.sleep(LOCK_EVERY_SECONDS)
        yield


def _delete_window_drive(paths: Paths, since: float, uid: str, listed: float) -> dict:
    """One line of the answer. A failure here must not stop the other drives."""
    try:
        report = _delete_from_window(paths, since, uid, listed)
    except DeleteError as exc:
        log.info("%s", exc.message)
        return {"session_uid": uid, "deleted": False, "reason": exc.reason}
    except Exception as exc:
        log.exception("could not delete %s", uid)
        reason = f"It couldn't be deleted: {_plain(exc)}."
        return {"session_uid": uid, "deleted": False, "reason": reason}
    line = {"session_uid": uid, "deleted": True}
    if left := [Path(path).name for path in report.left_behind]:
        line["reason"] = (
            f"{', '.join(left)} couldn't be removed yet. It takes space until the library is "
            f"opened again."
        )
    return line


def _delete_from_window(paths: Paths, since: float, uid: str, listed: float) -> DeleteReport:
    _recover(paths)

    def refuse(reason: str) -> DeleteError:
        return DeleteError("refused", reason, 409, reason=reason)

    def check_again() -> None:
        _check_not_recording(paths, uid)
        if uid in catalog.get_starred(paths):
            raise refuse("It is marked to be kept permanently.")

    drives = recorded.drives_since(paths, since, only={uid})
    if not drives:
        raise refuse("This window didn't record it.")
    drive = drives[0]
    if drive.locked == recorded.STARRED:
        raise refuse("It is marked to be kept permanently.")
    if drive.locked == recorded.EARLIER_PART:
        raise refuse(
            "Part of it was recorded before this window opened. You can delete it in the library."
        )
    if drive.locked:
        raise refuse(f"It is locked: {drive.locked}.")
    _check_not_recording(paths, uid)

    mine = {path.name.split(".f1raw")[0] for path in drive.recordings}
    # The names hold whole seconds.
    if any((at := started_at(name)) is None or at > math.floor(listed) for name in mine):
        raise _more_recorded()

    in_library = uid in layout.readable_session_dirs(paths)
    built_from = catalog.stored_recording_ids(paths)
    if any(mine & ids for other, ids in built_from.items() if other != uid):
        raise refuse("Its recording also holds another drive.")
    of_drive = built_from.get(uid, set())
    if in_library and not of_drive:
        raise refuse(
            "The library doesn't say which recordings it was made from. "
            "You can delete it in the library."
        )
    from_library = in_library and of_drive <= mine
    if of_drive & mine and not from_library:  # as `locked`, which may have looked earlier
        raise refuse(
            "Part of it was recorded before this window opened. You can delete it in the library."
        )
    stays = {path.name for path in raw_logs_for(paths, uid)} - {p.name for p in drive.recordings}
    return _delete_drive(
        paths,
        uid,
        list(drive.recordings),
        from_library=from_library,
        whole=not stays and from_library == in_library,
        may_go=check_again,
    )
