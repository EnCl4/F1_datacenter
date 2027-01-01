"""The memory reader: records Assetto Corsa from its shared memory (spec 012, design 4 and 5.1).

The game sends nothing. It shows its values in three areas of shared memory, and a value that
nobody reads in time is gone. So this file follows the same rule as the receive loop of F1 23
(constitution principle II): the thread that reads does nothing but read and queue, and it
never touches the disk. A second thread owns the recording, the state file and the game's
settings files. It also passes each record on to the live service, without ever waiting for it
(spec 013, design 5.2).

The few fields that are read here decide when a drive begins and ends, and what the window
shows. That is routing, not interpretation: every copy is saved exactly as it was read.

The memory is opened for reading only and never created. A view that stays open would keep the
memory alive after the game has ended, so it is let go as soon as the process is gone.
"""

from __future__ import annotations

import ctypes
import errno
import json
import logging
import math
import os
import queue
import secrets
import shutil
import struct
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from rdc.capture.loss import CopyMeter
from rdc.capture.rawlog import MAX_DATAGRAM, RawLogWriter
from rdc.capture.status import GAME_ASSETTO_CORSA, SessionStatus, unknown_memory_message
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_LAYOUT,
    AC_LAYOUT_UNKNOWN,
    AC_MEMORY_VERSION,
    AC_STATE,
    HEADER_SIZE,
    pack_ac_header,
)

log = logging.getLogger("rdc.capture.memory")

PREFIX = "acpmf"
PROGRAM = "acs.exe"

#: The areas and their sizes in version 1.7. Windows shows only whole pages of 4096 bytes, so a
#: smaller area can't be told from this one: only the version says that the layout is another.
AREA_SIZES = {"physics": 592, "graphics": 304, "static": 684}
KNOWN_VERSION = "{}.{}".format(*AC_MEMORY_VERSION)
#: Of an unknown version everything is saved, up to this many bytes for each area.
MAX_AREA = 32000

#: The few fields that decide when a drive begins and ends. ``test_ac_offsets.py`` compares
#: them with the structures of ``rdc.wire.ac``, which can't be imported here.
STATUS = struct.Struct("<ii")  # status, session
STATUS_AT = 4
COMPLETED_LAPS = struct.Struct("<i")
COMPLETED_LAPS_AT = 132
LAP_CLOCK = struct.Struct("<i")
LAP_CLOCK_AT = 140
TIME_LEFT = struct.Struct("<f")
TIME_LEFT_AT = 152
VERSION_AT, VERSION_SIZE = 0, 30
CAR_AT = 68
CIRCUIT_AT = 134
LAYOUT_AT = 524
NAME_SIZE = 66

STATUS_LIVE = 2
STATUS_PAUSE = 3

#: Between the header and the two areas of a copy, and before the name of a file.
COPY_SIZES = struct.Struct("<HH")
NAME_LENGTH = struct.Struct("<H")

PERIOD_S = 0.016
PAUSE_PERIOD_S = 1.0
LOOK_EVERY_S = 2.0
OFF_ENDS_AFTER_S = 5.0
RETRY_AFTER_S = 5.0
#: The writer saves this often, so a recorder that is killed loses no more (R1.8).
SAVE_EVERY_S = 1.0
#: About two minutes of copies may wait for the disk.
MAX_WAITING = 8192
#: A longer record is saved, but not passed on: one datagram can't hold much more.
MAX_FORWARD = 60_000
#: After a failure, a recording is only opened again with this much free space.
MIN_FREE_BYTES = 50 * 1024**2

TIME_LEFT_JUMP_MS = 1000.0
SAME_DRIVE_SLACK_S = 2.0
LATE_START_MS = 30_000

RACE_INI = "cfg/race.ini"
ASSISTS_INI = "cfg/assists.ini"
UI_CAR = "ui_car.json"
UI_TRACK = "ui_track.json"
#: A record can't be longer than MAX_DATAGRAM. The largest file measured has 4.6 KB.
MAX_FILE = MAX_DATAGRAM - HEADER_SIZE - NAME_LENGTH.size - 64


def _text(area: bytes, at: int, size: int) -> str:
    return area[at : at + size].decode("utf-16-le", errors="replace").split("\0", 1)[0]


def _version_numbers(text: str) -> tuple[int, int]:
    """For the header, which has one byte for each. (0, 0) if there are no such numbers."""
    try:
        major, minor = (int(part) for part in text.split(".")[:2])
    except ValueError:
        return (0, 0)
    return (major, minor) if 0 <= major <= 255 and 0 <= minor <= 255 else (0, 0)


# --------------------------------------------------------------------------------------
# What the game shows
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GameRun:
    """One run of the game. Windows uses a process number again, but not with this start."""

    pid: int
    started: int
    """As Windows counts it: 100 ns since 1601."""
    folder: Path | None


class _ProcessEntry(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("program", ctypes.c_wchar * 260),
    )


class _MemoryInfo(ctypes.Structure):
    _fields_ = (
        ("base", ctypes.c_void_p),
        ("allocation_base", ctypes.c_void_p),
        ("allocation_protect", wintypes.DWORD),
        ("partition", wintypes.WORD),
        ("region_size", ctypes.c_size_t),
        ("state", wintypes.DWORD),
        ("protect", wintypes.DWORD),
        ("type", wintypes.DWORD),
    )


FILE_MAP_READ = 0x04
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
THREAD_PRIORITY_HIGHEST = 2
SNAPSHOT_PROCESSES = 0x02
INVALID_HANDLE = ctypes.c_void_p(-1).value
#: FOLDERID_Documents. Asked, because it can be anywhere, for example in OneDrive.
DOCUMENTS_ID = (ctypes.c_ubyte * 16).from_buffer_copy(
    bytes.fromhex("d09ad3fd8f23af46adb46c85480369c7")
)


class _Windows:
    """The Windows functions that are used. None of them can change the game."""

    def __init__(self) -> None:
        def function(dll, name: str, result, *arguments):
            f = getattr(dll, name)
            f.restype, f.argtypes = result, arguments
            return f

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        dword, handle, pointer = wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p
        flag = wintypes.BOOL
        self.open_mapping = function(
            k, "OpenFileMappingW", handle, dword, flag, wintypes.LPCWSTR
        )
        self.map_view = function(
            k, "MapViewOfFile", pointer, handle, dword, dword, dword, ctypes.c_size_t
        )
        self.query_view = function(
            k, "VirtualQuery", ctypes.c_size_t, pointer, pointer, ctypes.c_size_t
        )
        self.unmap_view = function(k, "UnmapViewOfFile", flag, pointer)
        self.close = function(k, "CloseHandle", flag, handle)
        self.snapshot = function(k, "CreateToolhelp32Snapshot", handle, dword, dword)
        self.first_process = function(k, "Process32FirstW", flag, handle, pointer)
        self.next_process = function(k, "Process32NextW", flag, handle, pointer)
        self.open_process = function(k, "OpenProcess", handle, dword, flag, dword)
        self.exit_code = function(k, "GetExitCodeProcess", flag, handle, pointer)
        self.times = function(k, "GetProcessTimes", flag, handle, *[pointer] * 4)
        self.program_path = function(
            k, "QueryFullProcessImageNameW", flag, handle, dword, wintypes.LPWSTR, pointer
        )
        self.this_thread = function(k, "GetCurrentThread", handle)
        self.set_priority = function(k, "SetThreadPriority", flag, handle, ctypes.c_int)
        self.known_folder = function(
            ctypes.WinDLL("shell32"),
            "SHGetKnownFolderPath",
            ctypes.c_long,
            pointer,
            dword,
            handle,
            pointer,
        )
        self.free = function(ctypes.WinDLL("ole32"), "CoTaskMemFree", None, pointer)


class MemorySource:
    """What the game shows. Only the reading thread uses it, except for :meth:`files`.

    *prefix*, *program* and *documents* are other ones only in tests, and *pid* only if several
    processes have the program's name.
    """

    def __init__(
        self,
        *,
        prefix: str = PREFIX,
        program: str = PROGRAM,
        pid: int | None = None,
        documents: Path | None = None,
    ) -> None:
        self.prefix = prefix
        self.program = program
        self.pid = pid
        self.documents = documents
        self._windows: _Windows | None = None
        self._handles: list[int] = []
        self._views: dict[str, int] = {}
        self._whole: dict[str, int] = {}
        self._sizes = dict(AREA_SIZES)
        self._process: int | None = None

    # ------------------------------------------------------------------ finding the game

    def attach(self) -> GameRun | None:
        """Open the memory of a running game. ``None`` if there is no game."""
        self.detach()
        if self._windows is None:
            self._windows = _Windows()
        try:
            # The areas first: a name that doesn't exist costs far less than a look at all
            # processes, and most of the time there is no game.
            run = self._find_run() if self._open_areas() else None
        except BaseException:
            self.detach()
            raise
        if run is None:
            self.detach()
        return run

    def hurry(self) -> None:
        """Let the calling thread wake up in time while the game uses the whole processor.

        Measured with all cores busy: a third of the 16 ms steps came too late without this, and
        none with it. The thread needs less than 1 % of one core, so the game doesn't notice.
        """
        w = self._windows
        w.set_priority(w.this_thread(), THREAD_PRIORITY_HIGHEST)

    def detach(self) -> None:
        w = self._windows
        for view in self._views.values():
            w.unmap_view(view)
        for handle in self._handles:
            w.close(handle)
        if self._process is not None:
            w.close(self._process)
        self._views, self._whole, self._handles, self._process = {}, {}, [], None

    def _open_areas(self) -> bool:
        w = self._windows
        for name in AREA_SIZES:
            handle = w.open_mapping(FILE_MAP_READ, False, f"{self.prefix}_{name}")
            if not handle:
                return False
            self._handles.append(handle)
            view = w.map_view(handle, FILE_MAP_READ, 0, 0, 0)
            if not view:
                raise ctypes.WinError(ctypes.get_last_error())
            self._views[name] = view
            info = _MemoryInfo()
            w.query_view(view, ctypes.byref(info), ctypes.sizeof(info))
            self._whole[name] = min(info.region_size, MAX_AREA)
        return True

    def _find_run(self) -> GameRun | None:
        """The game that was started last, if an earlier one is still closing."""
        w = self._windows
        newest: GameRun | None = None
        refused = 0
        for pid in self._pids():
            process = w.open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not process:
                refused = ctypes.get_last_error()
                continue
            old = process
            if self._runs(process):
                run = GameRun(pid, self._started(process), self._folder(process))
                if newest is None or run.started > newest.started:
                    newest, old, self._process = run, self._process, process
            if old is not None:
                w.close(old)
        if newest is None and refused:
            raise ctypes.WinError(refused)
        return newest

    def _pids(self) -> list[int]:
        w = self._windows
        snapshot = w.snapshot(SNAPSHOT_PROCESSES, 0)
        if snapshot == INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            pids = []
            entry = _ProcessEntry(size=ctypes.sizeof(_ProcessEntry))
            more = w.first_process(snapshot, ctypes.byref(entry))
            while more:
                if entry.program.lower() == self.program.lower():
                    pids.append(entry.pid)
                more = w.next_process(snapshot, ctypes.byref(entry))
        finally:
            w.close(snapshot)
        return pids if self.pid is None else [pid for pid in pids if pid == self.pid]

    def _started(self, process: int) -> int:
        times = (ctypes.c_uint64 * 4)()
        at = ctypes.addressof(times)
        if not self._windows.times(process, at, at + 8, at + 16, at + 24):
            raise ctypes.WinError(ctypes.get_last_error())
        return times[0]

    def _folder(self, process: int) -> Path | None:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if not self._windows.program_path(process, 0, path, ctypes.byref(size)):
            return None
        return Path(path.value).parent

    def _runs(self, process: int) -> bool:
        code = wintypes.DWORD()
        return bool(self._windows.exit_code(process, ctypes.byref(code))) and (
            code.value == STILL_ACTIVE
        )

    def alive(self) -> bool:
        return self._process is not None and self._runs(self._process)

    # ------------------------------------------------------------------ reading the memory

    def static(self) -> bytes:
        """The static area. Its version also says how much of the other two is read."""
        version = ctypes.string_at(self._views["static"] + VERSION_AT, VERSION_SIZE)
        known = _text(version, 0, VERSION_SIZE) == KNOWN_VERSION
        self._sizes = AREA_SIZES if known else self._whole
        return ctypes.string_at(self._views["static"], self._sizes["static"])

    def copy(self) -> tuple[bytes, bytes]:
        """Physics and graphics, read again once if they changed while they were read.

        All bytes are compared, not only the two counters: which one the game writes first,
        its counter or its values, was not measured.
        """
        taken = self._read()
        return taken if taken == self._read() else self._read()

    def _read(self) -> tuple[bytes, bytes]:
        return (
            ctypes.string_at(self._views["physics"], self._sizes["physics"]),
            ctypes.string_at(self._views["graphics"], self._sizes["graphics"]),
        )

    # ------------------------------------------------------------------ the settings files

    def files(self, run: GameRun, car: str, circuit: str, layout: str) -> dict[str, bytes]:
        """The game's settings and names, as they are now. Reads from the disk, so only the
        writing thread calls it."""
        documents = self.documents or self._documents()
        settings = documents / "Assetto Corsa" if documents else None
        content = run.folder / "content" if run.folder else None
        return {
            RACE_INI: _read_file(settings, "cfg", "race.ini"),
            ASSISTS_INI: _read_file(settings, "cfg", "assists.ini"),
            UI_CAR: _read_file(content, "cars", car, "ui", "ui_car.json"),
            UI_TRACK: _read_file(content, "tracks", circuit, "ui", layout, "ui_track.json"),
        }

    def _documents(self) -> Path | None:
        path = ctypes.c_wchar_p()
        failed = self._windows.known_folder(DOCUMENTS_ID, 0, None, ctypes.byref(path))
        try:
            return None if failed or not path.value else Path(path.value)
        finally:
            self._windows.free(path)


def _read_file(folder: Path | None, *parts: str) -> bytes:
    """Empty if the file isn't there, can't be read or is too large (design 4.2)."""
    if folder is None:
        return b""
    try:
        with folder.joinpath(*parts).open("rb") as handle:
            content = handle.read(MAX_FILE + 1)
    except (OSError, ValueError):
        return b""
    return content if len(content) <= MAX_FILE else b""


# --------------------------------------------------------------------------------------
# When a drive begins
# --------------------------------------------------------------------------------------


class Seen(NamedTuple):
    """What decides whether two moments belong to one drive (D7)."""

    pid: int
    started: int
    session: int
    car: str
    circuit: str
    layout: str
    completed_laps: int
    time_left_ms: float

    @property
    def place(self) -> tuple:
        """All that must stay the same during a drive."""
        return self[:6]


class DriveSplitter:
    """The rule of D7, without I/O. Fed every moment of driving and of a pause, in order."""

    def __init__(self) -> None:
        self._last: Seen | None = None

    def starts_new(self, seen: Seen) -> bool:
        """Also true for the first moment."""
        last, self._last = self._last, seen
        return (
            last is None
            or seen.place != last.place
            or seen.completed_laps < last.completed_laps
            or seen.time_left_ms > last.time_left_ms + TIME_LEFT_JUMP_MS
        )


class LastDrive(NamedTuple):
    """The last drive, as ``recorder-ac.json`` holds it."""

    number: int
    seen: Seen
    at: float
    """Unix time."""

    def goes_on(self, seen: Seen, at: float) -> bool:
        """Whether *seen* is a later moment of the same drive (R2.4).

        The time left counts down while driving and stands still in a pause, so it can't have
        fallen by more than the time that has passed since then. In a pause it goes up a
        little; only a larger jump is a restart, as for :class:`DriveSplitter`.
        """
        driven = (self.seen.time_left_ms - seen.time_left_ms) / 1000
        return (
            seen.place == self.seen.place
            and seen.completed_laps >= self.seen.completed_laps
            and -TIME_LEFT_JUMP_MS / 1000 <= driven <= at - self.at + SAME_DRIVE_SLACK_S
        )

    def to_json(self) -> str:
        return json.dumps({"number": self.number, "at": self.at, **self.seen._asdict()}, indent=2)

    @classmethod
    def load(cls, path: Path) -> LastDrive | None:
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
            seen = Seen(*(values[name] for name in Seen._fields))
            seen = seen._replace(time_left_ms=float(seen.time_left_ms))
            last = cls(int(values["number"]), seen, float(values["at"]))
        except (OSError, ValueError, TypeError, KeyError):
            return None  # not there or not readable: the next drive gets a new number
        return last if 0 < last.number < 2**63 else None


def new_number() -> int:
    """A number for a drive: random like the ones of F1 23, never 0, and with 63 bits."""
    return 2**62 + secrets.randbelow(2**62)


# --------------------------------------------------------------------------------------
# Recording
# --------------------------------------------------------------------------------------


@dataclass(eq=False)
class Drive:
    """Bookkeeping for one recording. The reader fills it, except where it says otherwise."""

    number: int
    run: GameRun
    seen: Seen
    static: bytes
    started_at: float
    """Unix time."""
    began: float
    """Monotonic time, from which the times of the records count."""
    started_late: bool

    copy_number: int = 0
    seconds: float = 0.0
    """Seconds of driving in this recording."""

    failed: bool = False
    """The writer's, like the rest."""
    loss: CopyMeter = field(default_factory=CopyMeter)

    def __post_init__(self) -> None:
        self._first_left = self.seen.time_left_ms

    @property
    def version(self) -> str:
        return _text(self.static, VERSION_AT, VERSION_SIZE)

    @property
    def known(self) -> bool:
        return self.version == KNOWN_VERSION

    def step(self, skipped: int) -> None:
        """One step of driving further, and *skipped* more that were too late to be read."""
        self.copy_number += 1 + skipped
        seconds = (self._first_left - self.seen.time_left_ms) / 1000
        self.seconds = seconds if math.isfinite(seconds) and abs(seconds) < 1e9 else 0.0

    def record(self, kind: int, body: bytes, number: int = 0, seconds: float = 0.0) -> bytes:
        return (
            pack_ac_header(
                kind,
                self.number,
                seconds,
                number,
                memory_version=_version_numbers(self.version),
                layout=AC_LAYOUT if self.known else AC_LAYOUT_UNKNOWN,
            )
            + body
        )


class _RecordingFailed(Exception):
    """The writer could not save; the reader begins again after a moment."""


class MemoryRecorder:
    """Records Assetto Corsa next to F1 23, with two threads of its own.

    Nothing here may reach the recording of F1 23: both threads catch their own failures.
    """

    def __init__(
        self,
        raw_dir: Path,
        state_path: Path,
        source: MemorySource,
        period_s: float = PERIOD_S,
        forward: Callable[[bytes], object] | None = None,
    ) -> None:
        """*forward* gets each record before it is saved, in the writing thread. It may fail, but
        it must not wait."""
        self.raw_dir = Path(raw_dir)
        self.state_path = Path(state_path)
        self.source = source
        self.period_s = period_s
        self.forward = forward

        self._queue: queue.SimpleQueue[tuple[Drive, bytes | None, float, int] | None] = (
            queue.SimpleQueue()
        )
        self._stop = threading.Event()
        self._reader = threading.Thread(target=self._read_loop, name="rdc-ac-reader", daemon=True)
        self._writer = threading.Thread(target=self._write_loop, name="rdc-ac-writer", daemon=True)

        # The reader's.
        self._drive: Drive | None = None
        self._last: LastDrive | None = None
        self._run: GameRun | None = None
        self._late = False
        self._numbers: set[int] = set()
        self._late_numbers: set[int] = set()
        self.last_copy_at = -math.inf
        """Monotonic time of the last copy."""
        self.skipped = 0
        """Steps of driving that came too late."""
        self.dropped_by_backpressure = 0

        # The writer's.
        self._open: Drive | None = None
        self._file: RawLogWriter | None = None
        self._unsaved = False
        self._saved_at = 0.0
        self.total_copies = 0
        self.total_bytes = 0
        self.forwarded = 0
        self.forward_errors = 0

        self._trouble: str | None = None

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._last = LastDrive.load(self.state_path)
        self._writer.start()
        self._reader.start()

    def stop(self) -> None:
        """End both threads and close the recording."""
        self._stop.set()
        if self._reader.ident is not None:
            self._reader.join(timeout=2)
        self._queue.put(None)
        if self._writer.ident is not None:
            self._writer.join(timeout=10)

    def snapshot(self) -> SessionStatus | None:
        """The drive that is being recorded, for the status."""
        drive = self._drive
        if drive is None:
            return None
        seen = drive.seen
        return SessionStatus(
            uid=str(drive.number),
            track_id=-1,  # the numbers of F1 23, which this game doesn't have
            session_type=0,
            current_lap=seen.completed_laps + 1,
            started_late=drive.started_late,
            game=GAME_ASSETTO_CORSA,
            circuit=f"{seen.circuit}/{seen.layout}" if seen.layout else seen.circuit,
            car=seen.car,
        )

    @property
    def loss_pct(self) -> float:
        drive = self._drive
        return drive.loss.loss_pct if drive is not None else 0.0

    @property
    def drives_recorded(self) -> int:
        return len(self._numbers)

    @property
    def message(self) -> str | None:
        if self._trouble:
            return self._trouble
        if self.dropped_by_backpressure:
            return (
                f"{self.dropped_by_backpressure} copies of Assetto Corsa dropped: the disk "
                f"could not keep up"
            )
        drive = self._drive
        if drive is not None and not drive.known:
            return unknown_memory_message(drive.version)
        return None

    # ---------------------------------------------------------------- the reading thread

    def _read_loop(self) -> None:
        while not self._stop.is_set():
            pause = LOOK_EVERY_S
            try:
                while not self._stop.is_set() and (run := self.source.attach()) is not None:
                    self._follow(run)
            except _RecordingFailed:
                pause = RETRY_AFTER_S  # the writer has said why
            except Exception as exc:
                log.exception("reading Assetto Corsa failed; trying again")
                self._trouble = (
                    f"reading Assetto Corsa failed ({exc}); a part of the drive may be missing"
                )
                pause = RETRY_AFTER_S
            self._end_drive()
            self._detach()
            self._stop.wait(pause)

    def _detach(self) -> None:
        try:
            self.source.detach()
        except Exception:
            log.exception("could not let go of the memory of Assetto Corsa")

    def _follow(self, run: GameRun) -> None:
        """Read one run of the game until it ends. Nothing in here touches the disk."""
        monotonic = time.monotonic
        splitter = DriveSplitter()
        off_since: float | None = None
        paused_at = -math.inf
        was_live = False
        step = 0
        self.source.hurry()
        base = monotonic()

        while not self._stop.is_set():
            # Fixed times, so that a late step doesn't move the next ones. time.sleep and not
            # Event.wait: measured here, 16 ms take 17 ms with the first and 31 with the second.
            step += 1
            due = base + step * self.period_s
            wait = due - monotonic()
            if wait > 0:
                time.sleep(wait)
            skipped = max(0, int((monotonic() - due) / self.period_s))
            step += skipped

            if not self.source.alive():
                self._end_drive()
                return
            static = self.source.static()
            physics, graphics = self.source.copy()
            at = monotonic()
            status, session = STATUS.unpack_from(graphics, STATUS_AT)
            (laps,) = COMPLETED_LAPS.unpack_from(graphics, COMPLETED_LAPS_AT)
            driving = status in (STATUS_LIVE, STATUS_PAUSE)

            if run != self._run:
                # The first look at this game. Later drives begin while the recorder watches.
                self._run = run
                (clock,) = LAP_CLOCK.unpack_from(graphics, LAP_CLOCK_AT)
                self._late = driving and (laps > 0 or clock > LATE_START_MS)

            if not driving:
                self._late = was_live = False
                if off_since is None:
                    off_since = at
                elif self._drive is not None and at - off_since >= OFF_ENDS_AFTER_S:
                    self._end_drive()
                continue
            off_since = None

            (left,) = TIME_LEFT.unpack_from(graphics, TIME_LEFT_AT)
            seen = Seen(
                run.pid,
                run.started,
                session,
                _text(static, CAR_AT, NAME_SIZE),
                _text(static, CIRCUIT_AT, NAME_SIZE),
                _text(static, LAYOUT_AT, NAME_SIZE),
                laps,
                left,
            )
            restarted = splitter.starts_new(seen)
            drive = self._drive
            if drive is None and status != STATUS_LIVE:
                continue
            if drive is None or restarted:
                drive = self._begin(run, seen, static, at, new=drive is not None)
                was_live, paused_at = False, -math.inf
            elif drive.failed:
                raise _RecordingFailed
            drive.seen = seen
            if static != drive.static:
                drive.static = static
                self._put(drive, AC_STATE, static, at)

            if status == STATUS_PAUSE:
                # Neither the driving time nor the number of the copy goes on.
                was_live = False
                if at - paused_at < PAUSE_PERIOD_S:
                    continue
                paused_at = at
            else:
                paused_at = -math.inf
                skipped = skipped if was_live else 0
                self.skipped += skipped
                drive.step(skipped)
                was_live = True
            body = COPY_SIZES.pack(len(physics), len(graphics)) + physics + graphics
            self._put(drive, AC_COPY, body, at, drive.copy_number)
            self.last_copy_at = at

    def _begin(self, run: GameRun, seen: Seen, static: bytes, at: float, *, new: bool) -> Drive:
        """Start a recording. Unless it's *new* for sure, it may go on with the last drive."""
        self._end_drive()
        now = time.time()
        last = self._last
        again = not new and last is not None and last.goes_on(seen, now)
        number = last.number if again else new_number()
        if not again:
            self._trouble = None
        if self._late and not new:
            self._late_numbers.add(number)
        self._late = False
        drive = Drive(number, run, seen, static, now, at, number in self._late_numbers)
        self._numbers.add(number)
        self._put(drive, AC_STATE, static, at)
        self._drive = drive
        return drive

    def _end_drive(self) -> None:
        drive, self._drive = self._drive, None
        if drive is not None:
            self._last = LastDrive(drive.number, drive.seen, time.time())
            self._queue.put((drive, None, 0.0, 0))

    def _put(self, drive: Drive, kind: int, body: bytes, at: float, number: int = 0) -> None:
        if kind == AC_COPY and self._queue.qsize() >= MAX_WAITING:
            # Its number is used up, so the recording shows the loss too.
            self.dropped_by_backpressure += 1
            return
        payload = drive.record(kind, body, number, drive.seconds)
        self._queue.put((drive, payload, at - drive.began, number))

    # ---------------------------------------------------------------- the writing thread

    def _write_loop(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=SAVE_EVERY_S)
            except queue.Empty:
                item = (self._open, b"", 0.0, 0)
            if item is None:
                self._close()
                return
            drive = item[0]
            if drive is None or drive.failed:
                continue
            try:
                self._write(*item)
            except Exception as exc:
                log.exception("saving the drive of Assetto Corsa failed")
                self._failed(exc)
                drive.failed = True
                self._close()

    def _write(self, drive: Drive, payload: bytes | None, at: float, number: int) -> None:
        """One record. ``None`` ends the recording, and no bytes only save it."""
        if payload is None:
            if drive is self._open:
                self._close()
            return
        if drive is not self._open:
            self._close()
            self._open_file(drive)
            self._append(payload, at)  # the state
            # The copies wait in the queue meanwhile, so none is lost and the files come first.
            for name, content in self._files(drive).items():
                raw = name.encode("utf-8")
                body = NAME_LENGTH.pack(len(raw)) + raw + content
                self._append(drive.record(AC_FILE, body), at)
        elif payload:
            self._append(payload, at)
            if number:
                self.total_copies += 1
                drive.loss.observe(number)
        if self._unsaved and time.monotonic() - self._saved_at >= SAVE_EVERY_S:
            self._save(drive)

    def _files(self, drive: Drive) -> dict[str, bytes]:
        try:
            return self.source.files(drive.run, *drive.seen.place[3:])
        except Exception:
            log.exception("could not read the settings of Assetto Corsa")
            return dict.fromkeys((RACE_INI, ASSISTS_INI, UI_CAR, UI_TRACK), b"")

    def _append(self, payload: bytes, at: float) -> None:
        self._pass_on(payload)  # first, so the wheel sees it soonest
        self._file.write(payload, at)
        self._unsaved = True
        self.total_bytes += len(payload)

    def _pass_on(self, payload: bytes) -> None:
        """Principle II: once, without waiting, and no failure gets out."""
        if self.forward is None or len(payload) > MAX_FORWARD:
            return
        try:
            self.forward(payload)
            self.forwarded += 1
        except Exception:
            self.forward_errors += 1

    def _failed(self, exc: Exception) -> None:
        self._trouble = f"saving the drive of Assetto Corsa failed ({exc}); a part of it is missing"

    def _open_file(self, drive: Drive) -> None:
        free = shutil.disk_usage(self.raw_dir).free
        if self._trouble and free < MIN_FREE_BYTES:
            # Without this, a full disk would get another useless file every few seconds.
            raise OSError(errno.ENOSPC, "the disk is full")
        stamp = drive.started_at
        while True:
            name = f"{datetime.fromtimestamp(stamp, UTC):%Y-%m-%dT%H-%M-%S}_{drive.number}.f1raw"
            path = self.raw_dir / name
            if not path.exists():
                break
            stamp += 1  # the same drive again within one second: never write over it
        self._open = drive
        self._file = RawLogWriter(path, port=0)
        self._file.open()
        log.info("recording Assetto Corsa: %s", path.name)

    def _save(self, drive: Drive) -> None:
        """Give everything to Windows, so that it stays when this process is killed."""
        self._file.flush()
        self._saved_at = time.monotonic()
        self._unsaved = False
        self._save_state(LastDrive(drive.number, drive.seen, time.time()))

    def _save_state(self, last: LastDrive) -> None:
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        try:
            tmp.write_text(last.to_json(), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            # Without it, a recorder that starts again gives the drive another number. That
            # is better than losing the drive.
            log.debug("could not write %s", self.state_path, exc_info=True)

    def _close(self) -> None:
        file, self._file = self._file, None
        drive, self._open = self._open, None
        self._unsaved = False
        if file is None:
            return
        try:
            file.close()
        except Exception as exc:
            if not drive.failed:  # else it's the same failure again
                log.exception("could not close %s", file.path)
                self._failed(exc)
