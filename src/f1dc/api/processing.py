"""Process new recordings while the library is open (feature 007, design 4.4 and 5.2).

The work is done by `f1dc ingest --child`, a process of its own, so the server stays quick and
the work can be ended at any moment. One thread here starts it, reads its progress and looks
for new recordings. Nothing of ingest is imported: it would slow the start of the library.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from f1dc.capture.status import STATE_STOPPED, read_status
from f1dc.config import Paths
from f1dc.store import layout

log = logging.getLogger("f1dc.api.processing")

EXIT_BUSY = 8
"""`f1dc.ingest.pipeline.EXIT_BUSY`: another writer holds the lock."""

FIRST_RUN_AFTER_S = 0.3
"""Once the server has started, so that the browser's first requests are answered first."""

STOP_WAIT_S = 2.0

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
    ) -> None:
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

    def start(self, ready: Callable[[], bool]) -> None:
        """Start the thread. The first run begins shortly after ``ready()`` becomes true."""
        self._change(running=True)
        self._thread = threading.Thread(
            target=self._work, args=(ready,), name="processing", daemon=True
        )
        self._thread.start()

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
        if self._thread is not None:
            self._thread.join(timeout=STOP_WAIT_S)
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
            while not self._stopping.wait(self._check_every_s):
                try:
                    seen = self._check(seen)
                except Exception:
                    log.exception("could not look for new recordings")
        finally:
            self._change(running=False)

    def _first_run(self) -> frozenset[str] | None:
        """Always runs. Returns the recordings it has seen, or None to run again."""
        seen = self._recording_ids()
        recorder_open = self._recorder_open()
        code = self._run()
        # The session being recorded was left out: one more run when the recorder stops.
        return None if recorder_open or code == EXIT_BUSY else seen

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
        return None if self._run() == EXIT_BUSY else ids

    def _recorder_open(self) -> bool:
        try:
            return read_status(self._paths.status_path)["state"] != STATE_STOPPED
        except Exception:  # not knowing counts as open
            log.warning("could not read the recorder status", exc_info=True)
            return True

    def _recording_ids(self) -> frozenset[str] | None:
        """From the file names, so compressing a recording changes nothing. None: try later."""
        try:
            logs = layout.raw_logs(self._paths)
        except OSError as exc:
            log.warning("could not list the recordings: %s", exc)
            return None
        return frozenset(path.name.split(".f1raw")[0] for path in logs)

    # ------------------------------------------------------------------ one run

    def _run(self) -> int | None:
        """One child, from start to end. Returns its exit code, or None if there was none."""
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
        if kind not in ("start", "session", "skipped", "problem", "end"):
            log.warning("ignored a line from the processing: %.200r", line)
            return False
        if kind == "end":
            return True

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
