"""Process new recordings while the library is open (feature 007, design 4.4 and 5.2).

The work is done by `f1dc ingest --child`, a process of its own, so the server stays quick and
the work can be ended at any moment. One thread here starts it, reads its progress and looks
for new recordings. Nothing of ingest is imported: it would slow the start of the library.

It also opens the summary after a drive (feature 008, design 5.1). A second thread watches the
recorder, because the first one is busy for as long as a run takes, and a whole drive can
start and end meanwhile.

While the driver chooses which drives to keep, nothing here starts (feature 009, design 5.4).
A library started for the live page also holds its first run while the recorder is open
(feature 010, D6), so that nothing takes power from the game.
Drives that a run left out for the recorder window are not remembered as seen, so a later run
processes them.
"""

from __future__ import annotations

import json
import logging
import math
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from f1dc.capture.status import STATE_STOPPED
from f1dc.config import Paths
from f1dc.store import layout
from f1dc.store.recorder import recorder_status
from f1dc.store.window import STATE_CHOOSING, started_at

log = logging.getLogger("f1dc.api.processing")

EXIT_BUSY = 8
"""`f1dc.ingest.pipeline.EXIT_BUSY`: another writer holds the lock."""

FIRST_RUN_AFTER_S = 0.3
"""Once the server has started, so that the browser's first requests are answered first."""

CHOICE_EVERY_S = 0.5
"""How often the first run looks whether the driver has chosen."""

STOP_WAIT_S = 2.0

SMALL_RECORDING_BYTES = 100_000
"""`f1dc.ingest.pipeline.SMALL_SESSION_BYTES`: the recorder writes such files in the game's
menus, and they hold no session."""

NO_RECORDING = "new recordings"
"""The name of a problem that isn't about one recording. The page says "Couldn't process
new recordings: ..."."""


@dataclass(frozen=True)
class Problem:
    name: str
    message: str
    """Without a full stop: the page adds it."""


@dataclass(frozen=True)
class ProcessingState:
    running: bool = False
    done: int = 0
    total: int = 0
    library_revision: int = 0
    problems: tuple[Problem, ...] = ()


class Processing:
    def __init__(
        self,
        paths: Paths,
        *,
        allow_sync_root: bool = False,
        command: list[str] | None = None,
        check_every_s: float = 5.0,
        open_summary: Callable[[str], None] | None = None,
        after_drive: float | None = None,
        nothing_to_show: Callable[[], None] | None = None,
        wait_for_recorder: bool = False,
    ) -> None:
        """``open_summary`` gets the uid of the drive to show after the recorder has stopped;
        without it, no summary is looked for. ``after_drive`` is when a recorder that has
        already stopped had started. ``nothing_to_show`` is called when a recorder has stopped
        and none of its recordings gave a drive with a counting lap. With ``wait_for_recorder``,
        the first run waits until the recorder is closed; the later ones always do.
        """
        if command is None:
            command = [
                sys.executable, "-m", "f1dc.cli.main", "ingest", "--child",
                "--data-dir", str(paths.data_dir),
            ]
            if allow_sync_root:
                command.append("--allow-sync-root")
        self._paths = paths
        self._command = command
        self._check_every_s = check_every_s
        self._state = ProcessingState()
        self._state_lock = threading.Lock()
        self._child: subprocess.Popen | None = None
        self._child_lock = threading.Lock()  # stop() and the thread both reach the child
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        #: Recordings that the current run left for a later one.
        self._left_out: set[str] = set()
        self._open_summary = open_summary
        self._nothing_to_show = nothing_to_show
        self._wait_for_recorder = wait_for_recorder
        #: When the earliest recorder started whose summary is still to come, or None.
        self._since = after_drive
        self._since_lock = threading.RLock()  # the watcher and the thread both write it
        self._watcher: threading.Thread | None = None

    def start(self, ready: Callable[[], bool]) -> None:
        """Start the thread. The first run begins shortly after ``ready()`` becomes true."""
        self._change(running=True)
        self._thread = threading.Thread(
            target=self._work, args=(ready,), name="processing", daemon=True
        )
        self._thread.start()
        if self._open_summary is not None:
            self._watcher = threading.Thread(target=self._watch, name="recorder", daemon=True)
            self._watcher.start()

    def stop(self) -> None:
        """End the processing and its child. Safe at any moment, also more than once."""
        with self._child_lock:
            self._stopping.set()
            child = self._child
            if child is not None:
                child.stdin.close()  # the child ends when its stdin closes
        if child is not None:
            try:
                child.wait(timeout=STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                log.warning("the processing didn't end by itself, so it was killed")
                child.kill()
                child.wait()
        for thread in (self._thread, self._watcher):
            if thread is not None:
                thread.join(timeout=STOP_WAIT_S)
        self._change(running=False)

    def state(self) -> ProcessingState:
        with self._state_lock:
            return self._state

    def _change(self, **changes) -> None:
        with self._state_lock:
            self._state = replace(self._state, **changes)

    # ------------------------------------------------------------------ when to run

    def _work(self, ready: Callable[[], bool]) -> None:
        try:
            while not ready():
                if self._stopping.wait(0.02):
                    return
            if self._stopping.wait(FIRST_RUN_AFTER_S):
                return
            seen = self._first_run()
            self._summarise(seen)
            while not self._stopping.wait(self._check_every_s):
                try:
                    seen = self._check(seen)
                except Exception:
                    log.exception("could not look for new recordings")
                self._summarise(seen)
        finally:
            self._change(running=False)

    def _first_run(self) -> frozenset[str] | None:
        """Always runs, once the driver isn't choosing, or with ``wait_for_recorder`` once the
        recorder is closed. Returns the recordings it has seen, or None to run again."""
        while self._holds_first_run():
            self._change(running=False)
            if self._stopping.wait(min(self._check_every_s, CHOICE_EVERY_S)):
                return None
        ids = self._recording_ids()
        recorder_open = self._recorder_open()
        seen = self._run_for(ids)
        # The session being recorded was left out: one more run when the recorder stops.
        return None if recorder_open else seen

    def _holds_first_run(self) -> bool:
        state = self._recorder_state()
        return state == STATE_CHOOSING or (self._wait_for_recorder and state != STATE_STOPPED)

    def _check(self, seen: frozenset[str] | None) -> frozenset[str] | None:
        """Run if there is something new and the recorder is stopped."""
        ids = self._recording_ids()
        # The recorder is asked after the list: if it opened in between, nothing starts.
        if ids is None:
            return seen
        if seen is not None and ids <= seen:
            return ids  # nothing was added; a deleted recording needs no work
        if self._recorder_open():
            return seen
        return self._run_for(ids)

    def _run_for(self, ids: frozenset[str] | None) -> frozenset[str] | None:
        """One run. Returns those of ``ids`` that need no other run, or None to run again."""
        code = self._run()
        # A status that was too old can come back to life, for example when the PC wakes up:
        # the child may have seen an open recorder although none was open before.
        if ids is None or code == EXIT_BUSY or self._recorder_open():
            return None
        return ids - self._left_out

    def _recorder_open(self) -> bool:
        return self._recorder_state() != STATE_STOPPED

    def _recorder_state(self) -> str | None:
        """None if it isn't known, which counts as open.

        Also remembers the earliest start of a recorder that is open. A status that is too
        old counts as stopped: that is what a recorder that was ended by force leaves."""
        with self._since_lock:
            try:
                status = recorder_status(self._paths.status_path)
                state = status["state"]
                since = status.get("since")
                if state != STATE_STOPPED and isinstance(since, int | float):
                    self._since = since if self._since is None else min(since, self._since)
            except Exception:
                log.warning("could not read the recorder status", exc_info=True)
                return None
            return state

    def _watch(self) -> None:
        self._recorder_open()
        while not self._stopping.wait(self._check_every_s):
            self._recorder_open()

    def _recording_ids(self) -> frozenset[str] | None:
        """From the file names, so compressing a recording changes nothing. None: try later."""
        try:
            logs = layout.raw_logs(self._paths)
        except OSError as exc:
            log.warning("could not list the recordings: %s", exc)
            return None
        return frozenset(path.name.split(".f1raw")[0] for path in logs)

    # ------------------------------------------------------------------ the summary

    def _summarise(self, handled: frozenset[str] | None) -> None:
        """Open the summary of the drive, if it is time (R4.6 to R4.8).

        ``handled``: the recordings that a run which has ended has seen, or None while there
        is no such run. Once it covers all of the recorder's recordings, there is nothing
        more to wait for.
        """
        try:
            self._try_summary(handled)
        except Exception:  # it is tried again at the next look
            log.exception("could not look for the drive to show")

    def _try_summary(self, handled: frozenset[str] | None) -> None:
        if self._open_summary is None or self._stopping.is_set() or self._recorder_open():
            return
        since = self._since
        if since is None or (ids := self._recording_ids()) is None:
            return
        # The name holds the time in whole seconds.
        times = ((name, started_at(name)) for name in ids)
        recorded = {name: at for name, at in times if at is not None and at >= math.floor(since)}
        final = handled is not None and recorded.keys() <= handled
        if not final and not recorded:
            return
        best, in_place = self._drives(recorded)
        if not final and (best is None or self._newer_to_come(recorded, in_place, best[0])):
            return

        with self._since_lock:
            if self._recorder_open():  # R4.7: asked last
                return
            self._since = None  # once for each recorder that was closed
        if best is not None:
            log.info("opening the summary of session %s", best[1])
            self._open_summary(best[1])
        elif self._nothing_to_show is not None:
            self._nothing_to_show()

    def _drives(self, recorded: dict[str, float]) -> tuple[tuple[float, str] | None, set[str]]:
        """The newest drive with a counting lap built from ``recorded`` (name -> start), as
        (start, uid), and the names that are part of a session in the library."""
        if not recorded:
            return None, set()
        from f1dc.store import catalog  # not at the top: it is slow to load

        best: tuple[float, str] | None = None
        in_place: set[str] = set()
        for uid, names in catalog.stored_recording_ids(self._paths).items():
            mine = names & recorded.keys()
            if not mine:
                continue
            in_place |= mine
            session = catalog.get_session(self._paths, uid)
            if session is not None and session["best_lap_number"] is not None:
                found = (max(recorded[name] for name in mine), uid)
                best = found if best is None else max(best, found)
        return best, in_place

    def _newer_to_come(self, recorded: dict[str, float], in_place: set[str], than: float) -> bool:
        """True if a recording as new as ``than`` may still become a session."""
        return any(
            at >= than and self._size(name) >= SMALL_RECORDING_BYTES
            for name, at in recorded.items()
            if name not in in_place
        )

    def _size(self, name: str) -> int:
        try:
            return (self._paths.raw_dir / f"{name}.f1raw").stat().st_size
        except OSError:
            return 0  # compressed, so it has been processed, or gone

    # ------------------------------------------------------------------ one run

    def _run(self) -> int | None:
        """One child, from start to end. Returns its exit code, or None if there was none."""
        self._left_out = set()
        self._change(running=True, done=0, total=0, problems=())
        try:
            return self._follow_child()
        finally:
            self._change(running=False)

    def _follow_child(self) -> int | None:
        with self._child_lock:
            if self._stopping.is_set():
                return None
            try:
                # stderr is inherited, so the report for people shows in the console.
                child = subprocess.Popen(
                    self._command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
                )
            except OSError as exc:
                # strerror alone: the whole text of the error can hold a path.
                reason = (exc.strerror or type(exc).__name__).rstrip(". ")
                self._fail(f"Processing couldn't be started ({reason})")
                return None
            self._child = child

        ended = False
        try:
            for line in child.stdout:
                ended = self._heard(line) or ended
            code = child.wait()
        finally:
            if child.poll() is None:  # only if reading failed
                child.kill()
                child.wait()
            with self._child_lock:
                child.stdin.close()
                self._child = None
            child.stdout.close()

        if not ended and not self._stopping.is_set():
            self._fail(f"Processing stopped unexpectedly (code {code})")
        return code

    def _heard(self, line: bytes) -> bool:
        """Take in one line from the child (design 4.3). True if it was ``end``."""
        try:
            event = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            event = None
        kind = event.get("event") if isinstance(event, dict) else None
        if kind not in ("start", "session", "skipped", "left_out", "problem", "end"):
            log.warning("ignored a line from the processing: %.200r", line)
            return False
        if kind == "end":
            return True
        if kind == "left_out":
            names = event.get("recordings")
            if isinstance(names, list):
                self._left_out.update(name for name in names if isinstance(name, str))

        changes: dict = {}
        if kind == "start":
            if (total := _count(event.get("total"))) is not None:
                changes["total"] = total
        elif (done := _count(event.get("done"))) is not None:
            changes["done"] = done

        with self._state_lock:
            if kind == "session":
                changes["library_revision"] = self._state.library_revision + 1
            elif kind == "problem":
                name, message = event.get("name"), event.get("message")
                if isinstance(name, str) and isinstance(message, str):
                    changes["problems"] = (*self._state.problems, Problem(name, message))
                else:
                    log.warning("ignored a problem without its texts: %.200r", line)
            self._state = replace(self._state, **changes)
        if kind == "session":
            # Its drive may be the one to show, and the compression can take a while.
            self._summarise(None)
        return False

    def _fail(self, message: str) -> None:
        """A problem found here rather than told by the child."""
        log.warning("%s", message)
        with self._state_lock:
            problems = (*self._state.problems, Problem(NO_RECORDING, message))
            self._state = replace(self._state, problems=problems)


def _count(value: object) -> int | None:
    """``value`` if it can be a number of sessions."""
    return value if type(value) is int and value >= 0 else None
