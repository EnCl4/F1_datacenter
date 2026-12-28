"""T039-T042 -- the launcher window.

The project owner chose manual start (spec: Resolved Decisions), accepting that a session
driven before the recorder starts cannot be recovered. That makes three things load-bearing
rather than cosmetic:

* starting must be one action with no command line (FR-025)
* the state must be readable at a glance, in under two seconds (FR-026, SC-010)
* starting late must announce itself, because the missing laps cannot come back (FR-027)

This runs in its own process and only polls the status file. It never touches the socket,
which is what keeps constitution principle II structurally true rather than argued.

When the window is closed after a drive, it starts the library, which opens the drive's
summary (feature 008, design 5.1). The one thing it writes is that the recorder has stopped,
and only after the recorder has ended.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

from f1dc.capture.status import (
    STATE_ERROR,
    STATE_LISTENING,
    STATE_RECORDING,
    clear_status,
    read_status,
)
from f1dc.config import Paths, load_paths
from f1dc.live.config import STATUS_FILE as LIVE_STATUS_FILE
from f1dc.wire.f1_2023 import enums

log = logging.getLogger("f1dc.launcher")

SW_SHOWMINNOACTIVE = 7
"""Windows: show the window minimised and leave the focus where it is."""

POLL_MS = 500
RESTART_BACKOFF = 3.0
LIVE_STALE_S = 3.0

BG = "#15161a"
FG = "#e8e8ea"
DIM = "#8b8d98"
GREEN = "#3ecf8e"
AMBER = "#e8b339"
RED = "#e5484d"
BLUE = "#5b9dd9"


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


def library_command(data_dir: Path, since: float) -> list[str]:
    """`f1dc open --after-drive`. The window runs under pythonw.exe, which has no console;
    the library needs one, to show its messages and to be closed."""
    python = Path(sys.executable).with_name("python.exe")
    return [
        str(python) if python.exists() else sys.executable,
        "-m",
        "f1dc.cli.main",
        "open",
        "--after-drive",
        repr(since),
        "--data-dir",
        str(data_dir),
    ]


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


class LauncherApp:
    _since: float | None = None
    """The earliest start of a recorder seen while the window was open: it restarts one that
    failed."""
    _recorded = False
    _opened_at = 0.0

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

        self.root = tk.Tk()
        self.root.title("Racing Data Center")
        self.root.configure(bg=BG)
        self.root.geometry("460x300")
        self.root.minsize(420, 280)

        big = tkfont.Font(family="Segoe UI", size=20, weight="bold")
        mid = tkfont.Font(family="Segoe UI", size=12)
        small = tkfont.Font(family="Segoe UI", size=9)

        self.dot = tk.Label(self.root, text="●", font=big, bg=BG, fg=DIM)
        self.dot.pack(pady=(22, 0))

        self.state_label = tk.Label(self.root, text="Starting…", font=big, bg=BG, fg=FG)
        self.state_label.pack()

        self.detail_label = tk.Label(self.root, text="", font=mid, bg=BG, fg=DIM, wraplength=400)
        self.detail_label.pack(pady=(6, 0))

        self.warning_label = tk.Label(
            self.root, text="", font=mid, bg=BG, fg=AMBER, wraplength=400, justify="center"
        )
        self.warning_label.pack(pady=(12, 0))

        self.stats_label = tk.Label(self.root, text="", font=small, bg=BG, fg=DIM)
        self.stats_label.pack(side="bottom", pady=(0, 10))

        self.wheel_label = tk.Label(self.root, text="", font=small, bg=BG, fg=DIM)
        self.wheel_label.pack(side="bottom", pady=(0, 2))

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ process

    def start_recorder(self) -> None:
        creationflags = _creationflags()
        self._proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "f1dc.cli.main",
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
                    "f1dc.cli.main",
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

    def on_close(self) -> None:
        self._stopping = True
        self.stop_live()
        try:
            if _stop_process(self._proc):
                self._after_recording()
        except Exception:  # the drive is processed at the next opening of the library
            log.exception("could not start the library")
        finally:
            self.root.destroy()

    def _after_recording(self) -> None:
        """Only once the recorder has ended: it writes the status until then."""
        self._note(read_status(self.paths.status_path))
        if self._since is None:
            return  # no recorder of this window was seen: the status isn't ours to change
        # Ended this way, the recorder doesn't say that it stopped, and it would count as
        # recording for 10 s more.
        clear_status(self.paths.status_path)
        if self._recorded:
            start_library(self.paths.data_dir, self._since)

    def _note(self, status: dict) -> None:
        since = status.get("since")
        # A recorder that started before this window is another window's.
        if since is None or since < self._opened_at:
            return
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
        if exited:
            self.stop_live()
            self._handle_exit()
        else:
            self._render(status)
        self._render_wheel()

        self.root.after(POLL_MS, self.poll)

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

        if state == STATE_RECORDING and (session := status.get("session")):
            track = enums.track_name(session.get("track_id", -1))
            stype = enums.session_type_name(session.get("session_type", 0))
            lap = session.get("current_lap", 0)
            detail = f"{track} — {stype}"
            if lap:
                detail += f"   ·   lap {lap}"

            warning = ""
            if session.get("started_late"):
                warning = (
                    "⚠  Recording started mid-session.\n"
                    "The earlier part of this session was not captured."
                )
            if msg := status.get("message"):
                warning = f"{warning}\n{msg}" if warning else f"⚠  {msg}"

            self._set(GREEN, "Recording", detail, warning, status)

        elif state == STATE_LISTENING:
            self._set(
                BLUE,
                "Listening",
                "Waiting for F1 23. Start a session and it will record.",
                status.get("message") or "",
                status,
            )

        elif state == STATE_ERROR:
            self._set(RED, "Not recording", status.get("message") or "", "")

        else:
            self._set(DIM, "Starting…", "", "")

    def _set(
        self,
        colour: str,
        state: str,
        detail: str,
        warning: str,
        status: dict | None = None,
    ) -> None:
        self.dot.configure(fg=colour)
        self.state_label.configure(text=state, fg=FG if colour != RED else RED)
        self.detail_label.configure(text=detail)
        self.warning_label.configure(text=warning, fg=RED if "⚠" in warning else AMBER)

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


def main(data_dir: str | None = None, port: int = 20777) -> int:
    paths = load_paths(data_dir)
    return LauncherApp(paths, port).run()


if __name__ == "__main__":
    raise SystemExit(main())
