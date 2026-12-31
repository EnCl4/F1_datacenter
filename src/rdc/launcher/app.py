"""T039-T042 -- the launcher window.

The project owner chose manual start (spec: Resolved Decisions), accepting that a session
driven before the recorder starts cannot be recovered. That makes three things load-bearing
rather than cosmetic:

* starting must be one action with no command line (FR-025)
* the state must be readable at a glance, in under two seconds (FR-026, SC-010)
* starting late must announce itself, because the missing laps cannot come back (FR-027)

This runs in its own process and only polls the status file. It never touches the socket,
which is what keeps constitution principle II structurally true rather than argued.

The button says whether a drive will be saved (feature 009). It only changes a mark kept
here (``marks``): the recorder writes everything. When the window is closed after a drive, it
ends the recorder, asks which drives to keep (``question``), has ``rdc window`` delete the
others, and starts the library, which opens the drive's summary (feature 008, design 5.1).

"Live page" starts the library on that page, as a process of its own (feature 010, D5). It
has no part in recording: the window only says if it couldn't be started.

In doubt a drive is kept: any error while closing ends with every drive kept.

In the status file it writes only "choosing" and "stopped", and only after the recorder has
ended.
"""

from __future__ import annotations

import json
import logging
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox

from rdc.capture.status import (
    GAME_ASSETTO_CORSA,
    STATE_ERROR,
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    clear_status,
    read_status,
    write_status,
)
from rdc.config import ConfigError, Paths, load_paths
from rdc.ingest import recorded
from rdc.launcher.marks import Marks
from rdc.launcher.question import (
    AMBER,
    BG,
    BLUE,
    DIM,
    FG,
    FONT,
    GREEN,
    RED,
    Notice,
    Question,
    drive_name,
    ringed,
    start_time,
)
from rdc.live.config import STATUS_FILE as LIVE_STATUS_FILE
from rdc.models import GAME_NAMES
from rdc.store.window import STATE_CHOOSING, clear_window, read_window, write_window
from rdc.wire.f1_2023 import enums

log = logging.getLogger("rdc.launcher")

SW_SHOWMINNOACTIVE = 7
"""Windows: show the window minimised and leave the focus where it is."""

POLL_MS = 500
RESTART_BACKOFF = 3.0
LIVE_STALE_S = 3.0

# "Live page" (feature 010).
PAGE_AGAIN_S = 5.0
"""A press this soon after the last one is the same wish: the library is still loading."""
PAGE_FAILED_CODES = frozenset({1, 2, 4})
"""The ends of `rdc open` that are errors. Closing its console gives another code."""
PAGE_FAILED = "Couldn't open the live page"

# Closing (feature 009, design 5.2).
CHILD_POLL_MS = 100
BEAT_MS = 2000
"""How often "choosing" is written again: it counts as stopped once it is 10 s old."""
LIST_WAIT_S = 10.0
DELETE_WAIT_S = 180.0
"""The command waits up to 60 s for the library, and deleting a drive takes about 3 s."""
DOUBLE_CLOSE_S = 0.5
"""A second close this soon is the second click of a double-click, not an answer."""
STOPPED_TRIES = 20
STOPPED_EVERY_S = 0.05

RECORDING_VIEW = "recording"
LISTING = "listing"
ASKING = "question"
WAITING = "waiting"
DELETING = "deleting"
REPORT = "report"
CLOSED = "closed"


def read_live_status(path) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def wheel_status_text(
    status: dict | None,
    previous: dict | None,
    dt: float,
    now: float | None = None,
) -> str:
    """The launcher's "Wheel: ..." line, from live-status.json (None = unreadable)."""
    now = time.time() if now is None else now
    if status is None or now - float(status.get("updated_at") or 0.0) > LIVE_STALE_S:
        return "Wheel: live service not running"
    wheel = status.get("wheel") or {}
    state = wheel.get("state")
    port = wheel.get("port")
    if state == "connected":
        text = f"Wheel: connected on {port}" if port else "Wheel: connected"
        if previous is not None and dt > 0:
            try:
                delta = status["frames"]["fast"] - previous["frames"]["fast"]
            except (KeyError, TypeError):
                delta = None
            if delta is not None and delta >= 0:
                text += f" · {round(delta / dt)} frames/s"
        return text
    if state == "unavailable":
        detail = str(wheel.get("detail") or "")
        if "denied" in detail.lower() or "access" in detail.lower():
            return f"Wheel: {port or 'port'} busy — close the Arduino serial monitor"
        return "Wheel: no wheel found"
    if state == "no wheel":
        detail = str(wheel.get("detail") or "")
        if detail.startswith("several"):  # the driver must choose (feature 005, FR-004)
            return f"Wheel: {detail}"
        return "Wheel: no wheel found"
    if state == "reconnecting":
        return "Wheel: reconnecting…"
    if state == "stopped":
        return "Wheel: live service not running"
    return "Wheel: starting…"


def _creationflags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _stop_process(proc: subprocess.Popen | None) -> bool:
    """End ``proc`` and wait for it. True once it has really ended."""
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                return False
    return True


_job = None


def _end_with_window(proc: subprocess.Popen) -> None:
    """Have Windows end ``proc`` when this process ends, however it ends (a sign-out, "End
    task"), so that nothing is deleted after the window is gone."""
    global _job
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", Basic),
                ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        if _job is None:
            job = kernel32.CreateJobObjectW(None, None)
            limits = Extended()
            limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
            if not job or not kernel32.SetInformationJobObject(
                job, 9, ctypes.byref(limits), ctypes.sizeof(limits)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            _job = job  # never closed here: Windows closes it when this process ends
        if not kernel32.AssignProcessToJobObject(_job, int(proc._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
    except Exception:  # its stdin still closes with this process
        log.warning("could not tie the command to the window", exc_info=True)


def window_command(data_dir: Path, *args: str) -> list[str]:
    """`rdc window list` and `rdc window delete` (design 4.2 and 4.3)."""
    return [sys.executable, "-m", "rdc.cli.main", "window", *args, "--data-dir", str(data_dir)]


class Child:
    """One `rdc window` command. Threads read it, so the window never waits for it."""

    def __init__(self, command: list[str]) -> None:
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,  # held open for as long as the window lives
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
            creationflags=_creationflags(),
        )
        _end_with_window(self.proc)
        self.error = ""
        """The last line it wrote for people, the reason if it failed."""
        self._lines: queue.Queue[str] = queue.Queue()
        self._readers = [
            threading.Thread(target=self._read, daemon=True),
            threading.Thread(target=self._read_errors, daemon=True),
        ]
        for reader in self._readers:
            reader.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self._lines.put(line.decode("utf-8", "replace"))

    def _read_errors(self) -> None:
        for line in self.proc.stderr:
            self.error = line.decode("utf-8", "replace").strip() or self.error

    @property
    def done(self) -> bool:
        """True once it has ended and everything it wrote can be taken."""
        return self.proc.poll() is not None and not any(r.is_alive() for r in self._readers)

    def take(self) -> list[str]:
        lines = []
        while not self._lines.empty():
            lines.append(self._lines.get())
        return lines

    def end(self) -> None:
        _stop_process(self.proc)
        for reader in self._readers:
            reader.join(timeout=1)
        if self.proc.stdin is not None:
            self.proc.stdin.close()


def _quietly(step, *args) -> None:
    """One step of closing: its failure must not stop the others."""
    try:
        step(*args)
    except Exception:
        log.exception("a step of closing failed")


def _say_stopped(path: Path) -> None:
    """Write "stopped" and read it back: ``write_status`` gives up without a word while a
    reader has the file open, and the library would go on waiting."""
    for _ in range(STOPPED_TRIES):
        clear_status(path)
        try:
            if json.loads(path.read_text(encoding="utf-8"))["state"] == STATE_STOPPED:
                return
        except (OSError, ValueError, KeyError, TypeError):
            pass
        time.sleep(STOPPED_EVERY_S)
    log.warning("could not write that the recorder has stopped")


def _open_command(data_dir: Path, *args: str) -> list[str]:
    """`rdc open`. The window runs under pythonw.exe, which has no console; the library
    needs one, to show its messages and to be closed."""
    python = Path(sys.executable).with_name("python.exe")
    return [
        str(python) if python.exists() else sys.executable,
        "-m",
        "rdc.cli.main",
        "open",
        *args,
        "--data-dir",
        str(data_dir),
    ]


def library_command(data_dir: Path, since: float) -> list[str]:
    """`rdc open --after-drive`."""
    return _open_command(data_dir, "--after-drive", repr(since))


def library_start_options() -> dict:
    """A console of its own, minimised, that never takes the focus from the game (R4.7)."""
    if sys.platform != "win32":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = SW_SHOWMINNOACTIVE
    return {"startupinfo": startup, "creationflags": subprocess.CREATE_NEW_CONSOLE}


def start_library(data_dir: Path, since: float) -> subprocess.Popen:
    """It keeps running when this window is gone."""
    return subprocess.Popen(library_command(data_dir, since), **library_start_options())


def start_live_page(data_dir: Path) -> subprocess.Popen:
    """`rdc open --page live`: it starts the library, or only opens the page of the one that
    runs. Like after a drive, it keeps running when this window is gone."""
    command = _open_command(data_dir, "--page", "live")
    return subprocess.Popen(command, **library_start_options())


class LauncherApp:
    _since: float | None = None
    """The earliest start of a recorder seen while the window was open: it restarts one that
    failed."""
    _recorded = False
    _opened_at = 0.0
    _sinces: frozenset[float] = frozenset()
    """The start of each recorder of this window, to tell them from another window's."""
    _asks = False
    """Only a window made by ``__init__`` can mark and ask. Without it, all is kept."""
    _phase = RECORDING_VIEW
    _written: frozenset[str] = frozenset()
    """The unwanted drives that ``window.json`` holds."""
    _wrote_window = False
    _child: Child | None = None
    _works = False
    """Whether the delete command has begun, so there is no way back."""
    _listed_at = 0.0
    _screen: tk.Frame | None = None
    _poll_id = _beat_id = _child_id = None
    _quiet_until = 0.0
    _last_status: dict | None = None
    _pages: tuple[subprocess.Popen, ...] = ()
    """What "Live page" started and hasn't ended yet. One of them may be the library."""
    _page_quiet_until = 0.0
    _circuit_named: tuple[str, str] | None = None
    """An Assetto Corsa drive and the name of its circuit, once its recording said it."""

    def __init__(self, paths: Paths, port: int) -> None:
        self.paths = paths
        self.port = port
        self._opened_at = time.time()
        self._proc: subprocess.Popen | None = None
        self._stopping = False
        self._last_restart = 0.0
        self._live: subprocess.Popen | None = None
        self._live_prev: dict | None = None
        self._live_prev_t = 0.0
        self.marks = Marks()
        self._drives: list[dict] = []
        self._asks = True

        self.root = tk.Tk()
        self.root.title("Racing Data Center")
        self.root.configure(bg=BG)
        # Fonts in points grow with the display scale by themselves; sizes in pixels don't.
        self._scale = float(self.root.tk.call("tk", "scaling")) * 72 / 96
        px = self._px
        self.root.geometry(f"{px(460)}x{px(390)}")
        self.root.minsize(px(420), px(380))

        big = tkfont.Font(family=FONT, size=20, weight="bold")
        mid = tkfont.Font(family=FONT, size=12)
        line = tkfont.Font(family=FONT, size=11)
        small = tkfont.Font(family=FONT, size=9)

        self._main = tk.Frame(self.root, bg=BG)
        self._main.pack(fill="both", expand=True)

        self.dot = tk.Label(self._main, text="●", font=big, bg=BG, fg=DIM)
        self.dot.pack(pady=(px(14), 0))

        self.state_label = tk.Label(self._main, text="Starting…", font=big, bg=BG, fg=FG)
        self.state_label.pack()

        self.detail_label = tk.Label(
            self._main, text="", font=mid, bg=BG, fg=DIM, wraplength=px(420)
        )
        self.detail_label.pack(pady=(px(6), 0))

        # Always two lines high, so that the button doesn't move when the text changes.
        self.saving_label = tk.Label(
            self._main, text="", font=line, bg=BG, fg=FG, height=2, wraplength=px(390)
        )
        self.saving_label.pack(pady=(px(4), 0))

        # The two buttons side by side. Neither is a default: Enter needs the focus on it.
        self._buttons = tk.Frame(self._main, bg=BG)
        self.toggle = ringed(
            self._buttons, tk.Button, command=self.toggle_saving, width=18, pady=px(3)
        )
        self.toggle.master.pack(side="left", padx=px(3))
        self.page_button = ringed(
            self._buttons,
            tk.Button,
            text="Live page",
            command=self.open_live_page,
            width=10,
            pady=px(3),
            state="disabled",
            disabledforeground=DIM,
        )
        self.page_button.master.pack(side="left", padx=px(3))
        # Shown only after a failure, at the bottom, so that nothing above it moves.
        self.page_label = tk.Label(self._main, text=PAGE_FAILED, font=small, bg=BG, fg=AMBER)
        self.warning_label = tk.Label(
            self._main, text="", font=mid, bg=BG, fg=AMBER, wraplength=px(420), justify="center"
        )
        self.warning_label.pack(pady=(px(10), 0))
        self._show_button(True)
        self.saving_label.configure(text=self._next_line())

        self.stats_label = tk.Label(self._main, text="", font=small, bg=BG, fg=DIM)
        self.stats_label.pack(side="bottom", pady=(0, px(8)))

        self.wheel_label = tk.Label(self._main, text="", font=small, bg=BG, fg=DIM)
        self.wheel_label.pack(side="bottom", pady=(0, 2))

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Return>", self._on_return)
        self.root.bind("<KP_Enter>", self._on_return)
        self.root.bind("<Escape>", self._on_escape)
        # pythonw.exe has no stderr for Tk to report to.
        self.root.report_callback_exception = self._callback_failed
        _quietly(self._open_window_file)

    def _px(self, pixels: int) -> int:
        return round(pixels * self._scale)

    def _open_window_file(self) -> None:
        """A new window replaces what an earlier one left, but not what another open one
        has written."""
        state = read_status(self.paths.status_path).get("state")
        if state not in (STATE_LISTENING, STATE_RECORDING, STATE_CHOOSING):
            write_window(self.paths, self._opened_at, [])
            self._wrote_window = True

    # ------------------------------------------------------------------ process

    def start_recorder(self) -> None:
        creationflags = _creationflags()
        self._proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "rdc.cli.main",
                "record",
                "--data-dir",
                str(self.paths.data_dir),
                "--port",
                str(self.port),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        self._last_restart = time.monotonic()
        self.start_live()

    def start_live(self) -> None:
        """Start the wheel feed. Best effort: recording never depends on it."""
        if self._live is not None and self._live.poll() is None:
            return
        try:
            self._live = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "rdc.cli.main",
                    "live",
                    "--data-dir",
                    str(self.paths.data_dir),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_creationflags(),
            )
        except OSError:
            self._live = None

    def stop_live(self) -> None:
        _stop_process(self._live)
        self._live = None

    # ------------------------------------------------------------------ closing

    def on_close(self) -> None:
        if self._phase != RECORDING_VIEW:
            self._close_again()
            return
        self._stopping = True
        _quietly(self.stop_live)
        ended = False
        try:
            ended = _stop_process(self._proc)
        except Exception:
            log.exception("could not end the recorder")
        if not ended:  # it may still be recording: no question, and everything is kept
            self._phase = CLOSED
            _quietly(self._clear_window_file)
            self.root.destroy()
            return
        try:
            self._after_recording()
        except Exception:  # a drive that isn't processed yet is at the next opening
            log.exception("could not close as usual, so every drive is kept")
            self._finish(kept=True)

    def _close_again(self) -> None:
        """The X, Esc or "Close" once closing has begun."""
        if self._phase in (LISTING, ASKING):
            if time.monotonic() >= self._quiet_until:
                self._finish(kept=True)
        elif self._phase == WAITING:
            self._keep_everything()
        elif self._phase == REPORT:
            self._finish(kept=self._kept)
        # while deleting, there is nothing left to choose

    def _after_recording(self) -> None:
        """Only once the recorder has ended: it writes the status until then."""
        status = read_status(self.paths.status_path)
        self._note(status)
        if self._asks:
            self._mark(status)  # what the recorder wrote last
        if self._since is None or not (self._recorded and self._asks):
            self._finish(kept=True)
        else:
            self._list_drives()

    def _finish(self, *, kept: bool) -> None:
        """The last step, whatever happened before: "stopped", the library, and gone."""
        self._phase = CLOSED
        for timer in (self._poll_id, self._beat_id, self._child_id):
            if timer is not None:
                _quietly(self.root.after_cancel, timer)
        _quietly(self._end_child)
        if not self._another_recorder():
            _quietly(self._clear_window_file)
            # Without a recorder of this window, the status isn't ours to change.
            if self._since is not None:
                # Ended this way, the recorder doesn't say that it stopped, and it would
                # count as recording for 10 s more.
                _quietly(_say_stopped, self.paths.status_path)
        if kept and self._since is not None and self._recorded:
            _quietly(start_library, self.paths.data_dir, self._since)
        self.root.destroy()

    def _another_recorder(self) -> bool:
        """True if a window that was opened meanwhile is recording: its status and its
        ``window.json`` are left alone."""
        try:
            status = read_status(self.paths.status_path)
            running = status.get("state") in (STATE_LISTENING, STATE_RECORDING)
            return running and status.get("since") not in self._sinces
        except Exception:
            log.warning("could not read the recorder status", exc_info=True)
            return False

    def _clear_window_file(self) -> None:
        if self._wrote_window:
            clear_window(self.paths)
            self._wrote_window = False

    def _callback_failed(self, kind, value, trace) -> None:
        log.error("the recorder window failed", exc_info=(kind, value, trace))
        if self._phase not in (RECORDING_VIEW, CLOSED):
            self._finish(kept=True)

    def _show(self, screen: tk.Frame, width: int = 460) -> None:
        """Put a closing screen in place of the recording view, and make room for it."""
        self._main.pack_forget()
        if self._screen is not None:
            self._screen.destroy()
        self._screen = screen
        screen.pack(fill="both", expand=True)
        high = self.root.winfo_screenheight()
        if hasattr(screen, "fit"):
            screen.fit(high)
        self.root.update_idletasks()
        size, x, y = self.root.geometry().split("+")
        now_wide, now_high = (int(n) for n in size.split("x"))
        wide = max(self._px(width), screen.winfo_reqwidth(), now_wide)
        tall = min(max(screen.winfo_reqheight(), now_high), high - self._px(80))
        # A window that grows near the bottom of the screen moves up.
        top = max(0, min(int(y), high - tall - self._px(80)))
        self.root.geometry(f"{wide}x{tall}+{x}+{top}")

    def _on_return(self, event) -> None:
        if self._phase == ASKING:
            self._screen.on_return(event.widget)
        elif isinstance(event.widget, tk.Button):  # Windows buttons only take Space
            event.widget.invoke()

    def _on_escape(self, _event) -> None:
        if self._phase != RECORDING_VIEW:
            self._close_again()

    # -------------------------------------------------- closing: the drives, the question

    def _list_drives(self) -> None:
        self._phase = LISTING
        self._beat()  # at once: the recorder's last status still says "recording"
        self._show(Notice(self.root, self._px, "Looking at your drives"))
        self._quiet_until = time.monotonic() + DOUBLE_CLOSE_S
        self._listed_at = time.time()
        # Whole seconds: the name of a recording has no more, and it may start in the same
        # second as the window.
        self._start_child(LIST_WAIT_S, "list", "--since", str(math.floor(self._opened_at)))

    def _beat(self) -> None:
        """The library waits for as long as the status says "choosing"."""
        if not self._another_recorder():
            write_status(
                self.paths.status_path,
                RecorderStatus(state=STATE_CHOOSING, since=self._since),
            )
        self._beat_id = self.root.after(BEAT_MS, self._beat)

    def _start_child(self, limit_s: float, *args: str) -> None:
        self._out: list[str] = []
        self._results: dict[str, dict] = {}
        self._works = False
        self._child = Child(window_command(self.paths.data_dir, *args))
        self._deadline = time.monotonic() + limit_s
        self._child_id = self.root.after(CHILD_POLL_MS, self._watch_child)

    def _end_child(self) -> None:
        if self._child is not None:
            child, self._child = self._child, None
            child.end()

    def _watch_child(self) -> None:
        child = self._child
        if child is None:
            return
        done = child.done  # asked first, so that no line can come after the last take
        lines = child.take()
        late = time.monotonic() > self._deadline
        if self._phase == LISTING:
            self._out += lines
            if done:
                self._listed(child.proc.returncode, "".join(self._out))
                return
            if late:
                log.warning("the drives weren't listed in time, so every drive is kept")
                self._finish(kept=True)
                return
        else:
            self._heard(lines)
            if done or late:
                self._deleted("It didn't finish in time." if late else child.error)
                return
        self._child_id = self.root.after(CHILD_POLL_MS, self._watch_child)

    def _listed(self, code: int, out: str) -> None:
        self._end_child()
        if code != 0:
            raise RuntimeError(f"`rdc window list` ended with {code}")
        drives = json.loads(out)["drives"]
        for drive in drives:
            if not str(drive["session_uid"]).isdigit():
                raise ValueError("a drive without a session")
        if not drives:
            self._finish(kept=False)
            return
        self._drives = drives
        question = Question(self.root, drives, self.marks.unwanted, self._px, self._confirm)
        self._phase = ASKING
        self._show(question, width=520)
        question.focus_first()
        self._quiet_until = time.monotonic() + DOUBLE_CLOSE_S

    # ------------------------------------------------------------------ closing: deleting

    def _confirm(self, delete: list[str]) -> None:
        if self._phase != ASKING:
            return
        if not delete:
            self._finish(kept=True)
            return
        self._chosen = delete
        self._phase = DELETING
        self._show(Notice(self.root, self._px, "Deleting"))
        since = str(math.floor(self._opened_at))
        # Another window opened meanwhile can record more of the same drive.
        listed = str(self._listed_at)
        self._start_child(
            DELETE_WAIT_S, "delete", "--since", since, "--listed", listed, *delete
        )

    def _heard(self, lines: list[str]) -> None:
        waits = False
        for line in lines:
            try:
                said = json.loads(line)
                if "session_uid" in said:
                    self._results[str(said["session_uid"])] = said
                waits = waits or "waiting" in said
                # From here on, something can be deleted.
                self._works = self._works or "working" in said or "session_uid" in said
            except (ValueError, TypeError):
                log.warning("not understood from the delete command: %s", line.strip())
        if waits and not self._works and self._phase == DELETING:
            self._phase = WAITING
            self._show(
                Notice(
                    self.root,
                    self._px,
                    "Deleting",
                    "Waiting for the library to finish its work.",
                    button=("Keep everything", self._keep_everything),
                )
            )
        elif self._works and self._phase == WAITING:
            self._phase = DELETING
            self._show(Notice(self.root, self._px, "Deleting"))

    def _keep_everything(self) -> None:
        """Only while the command waits: it hasn't deleted anything then."""
        if self._phase != WAITING or self._child is None:
            return
        child = self._child
        self._heard(child.take())
        if self._phase != WAITING:
            return
        child.end()
        self._heard(child.take())
        if self._phase == WAITING:
            self._finish(kept=True)
        else:  # it began in the moment before it ended: say what it did
            if self._child_id is not None:
                self.root.after_cancel(self._child_id)
            self._deleted("")

    def _deleted(self, error: str) -> None:
        self._end_child()
        problems, gone = [], 0
        for drive in self._drives:
            uid = str(drive["session_uid"])
            if uid not in self._chosen:
                continue
            result = self._results.get(uid)
            name = f"{drive_name(drive)}, {start_time(drive)}"
            if result is None:
                reason = error or "No answer. Look for this drive in the library."
                problems.append((name, reason))
            elif not result.get("deleted"):
                problems.append((name, result.get("reason") or "No reason was given"))
            else:
                gone += 1
                if reason := result.get("reason"):
                    problems.append((name, f"Deleted, but: {reason}"))
        self._kept = gone < len(self._drives)
        if not problems:
            self._finish(kept=self._kept)
            return
        self._phase = REPORT
        screen = Notice(
            self.root,
            self._px,
            "Couldn't delete everything",
            problems=problems,
            button=("Close", self._close_again),
        )
        self._show(screen, width=520)
        screen.button.focus_set()

    def _note(self, status: dict) -> None:
        since = status.get("since")
        # A recorder that started before this window is another window's.
        if since is None or since < self._opened_at:
            return
        self._sinces = self._sinces | {since}
        if self._since is None or since < self._since:
            self._since = since
        if status.get("sessions_recorded"):
            self._recorded = True

    # ------------------------------------------------------------------ polling

    def poll(self) -> None:
        if self._stopping:
            return

        exited = self._proc is not None and self._proc.poll() is not None
        status = read_status(self.paths.status_path)
        self._note(status)  # before a restart overwrites it
        if self._asks:
            try:
                self._mark(status)
            except Exception:  # the window goes on showing what the recorder does
                log.exception("could not mark the drive")
        if exited:
            self.stop_live()
            self._handle_exit()
        else:
            self._last_status = status
            self._render(status)
        self._render_wheel()
        _quietly(self._watch_pages)

        self._poll_id = self.root.after(POLL_MS, self.poll)

    # ------------------------------------------------------------------ saving

    def _mark(self, status: dict) -> None:
        since = status.get("since")
        if since is not None and since >= self._opened_at:  # not another window's drive
            self.marks.status(status, time.monotonic())
            self._save_window_file()

    def _save_window_file(self) -> None:
        unwanted = self.marks.unwanted
        if unwanted == self._written:
            return
        write_window(self.paths, self._opened_at, sorted(unwanted))
        # It only logs a failure, so look: if it isn't there, the next status tries again.
        held = read_window(self.paths)
        if held is not None and held.unwanted == unwanted:
            self._written, self._wrote_window = unwanted, True

    def toggle_saving(self) -> None:
        if self._stopping:
            return
        self.marks.press(time.monotonic())
        self._save_window_file()
        self._render(self._last_status or {})

    def _next_line(self) -> str:
        if self.marks.saving:
            return "The next drive will be saved"
        return "The next drive will not be saved"

    def _drive_line(self, uid: str) -> str:
        """What happens to the drive the status names. In a pause or in the menus its mark
        may differ from the button: then both cases are said."""
        saving, mark = self.marks.saving, self.marks.mark(uid)
        if mark is None or mark == saving:
            if saving:
                return "This drive will be saved"
            return "This drive will not be saved. You choose when you close this window"
        if mark:
            return "This drive will be saved. If you drive on, it will not be saved"
        return "This drive will not be saved. If you drive on, it will be saved"

    def _show_button(self, shown: bool) -> None:
        """Both buttons."""
        if shown:
            self.toggle.configure(text="Turn saving off" if self.marks.saving else "Turn saving on")
            self._buttons.pack(before=self.warning_label, pady=(self._px(6), 0))
        else:
            self._buttons.pack_forget()

    # ------------------------------------------------------------------ the live page

    def open_live_page(self) -> None:
        """Nothing here may disturb recording: a failure only says one line."""
        if self._stopping or time.monotonic() < self._page_quiet_until:
            return
        self.page_label.pack_forget()
        try:
            self._pages = (*self._pages, start_live_page(self.paths.data_dir))
        except Exception:
            log.warning("could not open the live page", exc_info=True)
            self._say_page_failed()
            return
        self._page_quiet_until = time.monotonic() + PAGE_AGAIN_S

    def _watch_pages(self) -> None:
        """An error after the start, for example another program on the library's port."""
        if not self._pages:
            return
        codes = [page.poll() for page in self._pages]
        self._pages = tuple(p for p, code in zip(self._pages, codes, strict=True) if code is None)
        # While one runs, it may be the library: a second start that gave up doesn't matter.
        if not self._pages and PAGE_FAILED_CODES.intersection(codes):
            self._page_quiet_until = 0.0
            self._say_page_failed()

    def _say_page_failed(self) -> None:
        self.page_label.pack(side="bottom", pady=(0, 2))

    def _render_wheel(self) -> None:
        running = self._live is not None and self._live.poll() is None
        status = read_live_status(self.paths.data_dir / LIVE_STATUS_FILE) if running else None
        now = time.monotonic()
        text = wheel_status_text(status, self._live_prev, now - self._live_prev_t)
        self._live_prev, self._live_prev_t = status, now
        self.wheel_label.configure(text=text)

    def _handle_exit(self) -> None:
        assert self._proc is not None
        code = self._proc.returncode
        stderr = ""
        if self._proc.stderr is not None:
            try:
                stderr = self._proc.stderr.read().decode("utf-8", "replace").strip()
            except (OSError, ValueError):
                pass

        fatal = {
            3: "Another application is already receiving telemetry on this port.",
            4: "The data folder cannot be written to.",
            5: "Not enough free disk space to record safely.",
        }
        if code in fatal:
            self._set(RED, "Not recording", fatal[code], stderr or "")
            return

        # Unexpected death: restart, but not in a tight loop.
        if time.monotonic() - self._last_restart > RESTART_BACKOFF:
            self._set(AMBER, "Restarting…", "The recorder stopped unexpectedly.", "")
            self.start_recorder()
        else:
            self._set(RED, "Not recording", stderr or "The recorder keeps stopping.", "")

    def _render(self, status: dict) -> None:
        state = status.get("state")
        # Only once the recorder has said that it runs: before, the library would not know
        # that it must leave the recordings alone.
        running = state in (STATE_LISTENING, STATE_RECORDING)
        self.page_button.configure(state="normal" if running else "disabled")

        if state == STATE_RECORDING and (session := status.get("session")):
            lap = session.get("current_lap", 0)
            detail = self._where(session)
            if lap:
                detail += f", lap {lap}"

            warning = ""
            if session.get("started_late"):
                warning = (
                    "⚠  Recording started mid-session.\n"
                    "The earlier part of this session was not captured."
                )
            if msg := status.get("message"):
                warning = f"{warning}\n{msg}" if warning else f"⚠  {msg}"

            saving = self.marks.saving
            colour, title = (GREEN, "Recording") if saving else (AMBER, "Not saving")
            line = self._drive_line(str(session.get("uid")))
            self._set(colour, title, detail, warning, status, line)

        elif state == STATE_LISTENING:
            message = status.get("message") or ""
            self._set(BLUE, "Listening", "", message, status, self._next_line())

        elif state == STATE_ERROR:
            self._set(RED, "Not recording", status.get("message") or "", "")

        else:
            self._set(DIM, "Starting…", "", "", line=self._next_line())

    def _where(self, session: dict) -> str:
        """The circuit and type of an F1 23 drive; the game and circuit of another, whose
        types of session the status doesn't name."""
        if session.get("game") != GAME_ASSETTO_CORSA:
            track = enums.track_name(session.get("track_id", -1))
            return f"{track}, {enums.session_type_name(session.get('session_type', 0))}"
        circuit = self._circuit(session)
        game = GAME_NAMES[GAME_ASSETTO_CORSA]
        return f"{game}, {circuit}" if circuit else game

    def _circuit(self, session: dict) -> str:
        """The name the game shows, or its short name while the recording doesn't say it."""
        uid = str(session.get("uid"))
        if self._circuit_named is None or self._circuit_named[0] != uid:
            name = recorded.circuit_name(self.paths, uid)
            if name is None:
                return str(session.get("circuit") or "")
            self._circuit_named = uid, name
        return self._circuit_named[1]

    def _set(
        self,
        colour: str,
        state: str,
        detail: str,
        warning: str,
        status: dict | None = None,
        line: str | None = None,
    ) -> None:
        """``line``: whether the drive will be saved. None, while the recorder doesn't run,
        hides it and the button."""
        self.dot.configure(fg=colour)
        self.state_label.configure(text=state, fg=FG if colour != RED else RED)
        self.detail_label.configure(text=detail)
        self.warning_label.configure(text=warning, fg=RED if "⚠" in warning else AMBER)
        self.saving_label.configure(text=line or "", fg=FG if self.marks.saving else AMBER)
        self._show_button(line is not None)

        if status:
            packets = status.get("packets", 0)
            mb = status.get("bytes", 0) / 1e6
            loss = status.get("loss_pct", 0.0)
            free = status.get("free_disk_gb", 0.0)
            n = status.get("sessions_recorded", 0)
            self.stats_label.configure(
                text=(
                    f"{n} session(s)   ·   {packets:,} packets   ·   {mb:,.0f} MB"
                    f"   ·   {loss:.2f}% lost   ·   {free:,.0f} GB free"
                )
            )

    def run(self) -> int:
        self.start_recorder()
        self.root.after(POLL_MS, self.poll)
        self.root.mainloop()
        return 0


def _show_error(text: str) -> None:
    """The shortcut starts this program without a console, so an error needs a window."""
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Racing Data Center - Record", text, parent=root)
    root.destroy()


def main(data_dir: str | None = None, port: int = 20777) -> int:
    try:
        paths = load_paths(data_dir)
    except ConfigError as exc:
        _show_error(str(exc))
        raise
    return LauncherApp(paths, port).run()


if __name__ == "__main__":
    raise SystemExit(main())
