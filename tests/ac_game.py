"""A stand-in for Assetto Corsa: real Windows shared memory without the game.

The memory reader opens areas by name, so these tests create areas with the same layout
under names of their own. The names of the real game are refused unless asked for, and an
area that already exists is always refused: the stand-in never writes into a real game.

In the test's own process, step by step::

    with AcGame(f"rdc_test_{os.getpid()}") as game:
        drive = MadeUpDrive(game)
        drive.advance(0.016)            # 16 ms of driving
        game.set(tyres_out=4)           # any field by its name in rdc.wire.ac
        drive.pause()

As a process of its own, which can crash::

    with GameProcess(prefix, speed=10) as process:
        process.do("pause")
        process.set(session=2)
        process.kill()

From a shell: ``python tests/ac_game.py <prefix> [--recording <file>] [--speed 10]``, then
one JSON command per line, such as ``{"do": "set", "fields": {"status": 3}}``.

The made-up drive changes its values in the order that was measured in the real game: at
the line the lap time comes one change before the number of finished laps, and at a restart
the laps fall before the old times disappear.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rdc.capture.rawlog import iter_records
from rdc.wire.ac import CopyCodec, Graphics, Physics, StateCodec, Static
from rdc.wire.ac.area import Area
from rdc.wire.ac.graphics import (
    SESSION_PRACTICE,
    STATUS_LIVE,
    STATUS_OFF,
    STATUS_PAUSE,
)
from rdc.wire.ac.settings import Assists
from rdc.wire.header import AC_COPY, AC_STATE, decode_header

REAL_PREFIX = "acpmf"
RATE_HZ = 320.0  # how often the real game changes the physics

PAGE_READWRITE = 0x04
FILE_MAP_WRITE = 0x02
ERROR_ALREADY_EXISTS = 183
INVALID_HANDLE = ctypes.c_void_p(-1).value


def _kernel32() -> ctypes.WinDLL:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileMappingW.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPCWSTR,
    ]
    k.CreateFileMappingW.restype = wintypes.HANDLE
    k.MapViewOfFile.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_size_t,
    ]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


class SharedArea:
    """One named area of shared memory, created and written by the stand-in."""

    def __init__(self, name: str, size: int) -> None:
        self.name = name
        self.size = size
        self._k = _kernel32()
        ctypes.set_last_error(0)
        self._handle = self._k.CreateFileMappingW(
            INVALID_HANDLE, None, PAGE_READWRITE, 0, size, name
        )
        error = ctypes.get_last_error()
        if not self._handle:
            raise ctypes.WinError(error)
        if error == ERROR_ALREADY_EXISTS:
            self._k.CloseHandle(self._handle)
            raise FileExistsError(f"the shared memory {name} exists already")
        self._view = self._k.MapViewOfFile(self._handle, FILE_MAP_WRITE, 0, 0, size)
        if not self._view:
            error = ctypes.get_last_error()
            self._k.CloseHandle(self._handle)
            raise ctypes.WinError(error)

    def write(self, content: bytes) -> None:
        if len(content) > self.size:
            raise ValueError(f"{len(content)} bytes don't fit into {self.name}")
        ctypes.memmove(self._view, content, len(content))

    def close(self) -> None:
        if self._view:
            self._k.UnmapViewOfFile(self._view)
            self._k.CloseHandle(self._handle)
            self._view = None


class AcGame:
    """The three areas, and their values by name.

    *sizes* makes an area smaller or larger than the real one, for a game version with
    another layout.
    """

    def __init__(
        self,
        prefix: str,
        *,
        allow_real_names: bool = False,
        sizes: dict[str, int] | None = None,
    ) -> None:
        if prefix.lower().split("\\")[-1].startswith(REAL_PREFIX) and not allow_real_names:
            raise ValueError(f"{prefix} is the name that the real game uses")
        self.prefix = prefix
        self.physics = Physics()
        self.graphics = Graphics()
        self.static = Static()
        self.changes = 0
        self._shared: dict[str, SharedArea] = {}
        try:
            for name, area in self._areas().items():
                size = (sizes or {}).get(name, ctypes.sizeof(area))
                self._shared[name] = SharedArea(f"{prefix}_{name}", size)
        except BaseException:
            self._release()
            raise

    def __enter__(self) -> AcGame:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _areas(self) -> dict[str, Area]:
        return {"physics": self.physics, "graphics": self.graphics, "static": self.static}

    def set(self, **fields: object) -> None:
        """Set fields of any area by name and write them at once. Texts are given as text."""
        for name, value in fields.items():
            owner = next((a for a in self._areas().values() if hasattr(type(a), name)), None)
            if owner is None or name == "packet_id":
                raise AttributeError(f"no field {name}")
            _assign(owner, name, value)
        self.write()
        self.write_static()

    def load(self, area: str, content: bytes) -> None:
        """Replace a whole area with real bytes."""
        target = self._areas()[area]
        ctypes.memmove(ctypes.byref(target), content, min(len(content), ctypes.sizeof(target)))
        self._put(area)

    def write(self, *, physics: bool = True, graphics: bool = True) -> None:
        """Show the values, with the next number of the change."""
        self.changes += 1
        if physics:
            self.physics.packet_id = self.changes
            self._put("physics")
        if graphics:
            self.graphics.packet_id = self.changes
            self._put("graphics")

    def write_static(self) -> None:
        self._put("static")

    def _put(self, name: str) -> None:
        shared = self._shared[name]
        shared.write(bytes(self._areas()[name])[: shared.size])

    def _release(self) -> None:
        for shared in self._shared.values():
            shared.close()
        self._shared.clear()

    def close(self) -> None:
        """End as the game does: everything in the graphics area goes to 0, then it's gone."""
        if self._shared:
            self.load("graphics", bytes(ctypes.sizeof(Graphics)))
        self._release()


def _assign(area: Area, name: str, value: object) -> None:
    if isinstance(value, str):
        field = getattr(area, name)
        units = value.encode("utf-16-le")
        if len(units) + 2 > ctypes.sizeof(field):
            raise ValueError(f"{value!r} is too long for {name}")
        ctypes.memmove(field, units.ljust(ctypes.sizeof(field), b"\0"), ctypes.sizeof(field))
    elif isinstance(value, (list, tuple)):
        target = getattr(area, name)
        if len(value) != len(target):
            raise ValueError(f"{name} has {len(target)} values")
        for i, item in enumerate(value):
            if isinstance(item, (list, tuple)):
                target[i][:] = item
            else:
                target[i] = item
    else:
        setattr(area, name, value)


# --------------------------------------------------------------------------------------
# What the game shows
# --------------------------------------------------------------------------------------


class MadeUpDrive:
    """A drive at constant speed, without real lap data.

    It owns the clock, the position, the lap and the sector. All other fields stay as they
    are, so a test can set them at any time; it can also set the finished laps, the session
    and the time left, and the drive goes on from there.
    """

    def __init__(
        self,
        game: AcGame,
        *,
        car: str = "rdc_test_car",
        track: str = "rdc_test_circuit",
        layout: str = "",
        track_length: float = 3000.0,
        sectors_ms: tuple[int, ...] = (20_000, 21_000, 22_000),
        pit_box_ms: int = 0,
        pit_lane_ms: int = 0,
        time_limit_ms: float = 0.0,
    ) -> None:
        self.game = game
        self.sectors_ms = sectors_ms
        self.lap_ms = sum(sectors_ms)
        self.pit_box_ms = pit_box_ms
        self.pit_lane_ms = pit_lane_ms
        self.time_limit_ms = time_limit_ms
        self.track_length = track_length
        self._after: list[dict[str, object]] = []  # what the next changes will show
        _set_fields(
            game.static,
            sm_version="1.7",
            ac_version="1.16.4",
            number_of_sessions=1,
            num_cars=1,
            car_model=car,
            track=track,
            track_configuration=layout,
            player_name="Test",
            sector_count=len(sectors_ms),
            max_rpm=7000,
            max_fuel=90.0,
            track_length=track_length,
        )
        _set_fields(
            game.physics,
            gas=0.7,
            fuel=30.0,
            gear=5,
            rpm=5000,
            speed_kmh=track_length / self.lap_ms * 3600,
            tyre_wear=[100.0] * 4,
            tyre_core_temp=[80.0] * 4,
            tyre_pressure=[35.0] * 4,
            brake_temp=[26.0] * 4,
            air_temp=26.0,
            road_temp=34.0,
        )
        _set_fields(
            game.graphics,
            status=STATUS_LIVE,
            session=SESSION_PRACTICE,
            position=1,
            tyre_compound="Test tyre (TT)",
            surface_grip=1.0,
            time_limit_session_left=-1,
        )
        self._start_clock()
        game.write_static()
        game.write()

    def _start_clock(self) -> None:
        self._lap_clock = 0.0
        self._first_lap = True
        self._left = self.time_limit_ms
        self._place()

    def _place(self) -> None:
        g = self.game.graphics
        g.current_time_ms = int(self._lap_clock)
        g.normalized_position = self._lap_clock / self.lap_ms
        g.session_time_left = self._left
        self._shown_left = g.session_time_left
        g.is_in_pit = int(self._first_lap and self._lap_clock < self.pit_box_ms)
        g.is_in_pit_lane = int(self._first_lap and self._lap_clock < self.pit_lane_ms)

    def advance(self, seconds: float) -> None:
        """Drive on and show one change. In a pause only the change number goes on."""
        g = self.game.graphics
        if g.status == STATUS_PAUSE:
            self.game.write(physics=False)
            return
        if g.status != STATUS_LIVE:
            self.game.write()
            return
        if self._after:
            _set_fields(g, **self._after.pop(0))
        if g.session_time_left != self._shown_left:  # a test changed it
            self._left = g.session_time_left

        ms = seconds * 1000
        self._lap_clock += ms
        self._left -= ms
        g.distance_traveled += ms / self.lap_ms * self.track_length
        ends = [sum(self.sectors_ms[: i + 1]) for i in range(len(self.sectors_ms))]
        if self._lap_clock >= self.lap_ms:
            self._finish_lap()
        elif not self._after:
            sector = sum(self._lap_clock >= end for end in ends)
            if sector > g.current_sector:
                g.last_sector_time_ms = self.sectors_ms[sector - 1]
            g.current_sector = sector
        self._place()
        self.game.write()

    def _finish_lap(self) -> None:
        g = self.game.graphics
        self._lap_clock -= self.lap_ms
        self._first_lap = False
        g.last_time_ms = self.lap_ms
        g.best_time_ms = min(g.best_time_ms or self.lap_ms, self.lap_ms)
        self._after.append(
            {
                "completed_laps": g.completed_laps + 1,
                "current_sector": 0,
                "last_sector_time_ms": self.sectors_ms[-1],
            }
        )

    def pause(self) -> None:
        self.game.set(status=STATUS_PAUSE)

    def resume(self) -> None:
        self.game.set(status=STATUS_LIVE)

    def restart(self) -> None:
        """The same session from the start. The old lap times disappear one change later."""
        g = self.game.graphics
        self._start_clock()
        _set_fields(
            g, status=STATUS_LIVE, completed_laps=0, current_sector=0, last_sector_time_ms=0
        )
        self._after = [{"last_time_ms": 0, "best_time_ms": 0}]
        self.game.write()

    def menu(self) -> None:
        """Leave the session: the status goes to "off"."""
        self.game.set(status=STATUS_OFF)


def _set_fields(area: Area, **fields: object) -> None:
    for name, value in fields.items():
        _assign(area, name, value)


def play_recording(
    game: AcGame, path: Path, *, speed: float = 1.0, stop: threading.Event | None = None
) -> None:
    """Show the copies of a recording at their own times, or *speed* times faster."""
    stop = stop or threading.Event()
    began = time.perf_counter()
    for record in iter_records(path):
        if stop.wait(max(0.0, record.timestamp / speed - (time.perf_counter() - began))):
            return
        kind = decode_header(record.payload).packet_id
        if kind == AC_STATE:
            game.load("static", bytes(StateCodec.decode(record.payload)))
        elif kind == AC_COPY:
            physics, graphics = CopyCodec.decode(record.payload)
            game.load("physics", bytes(physics))
            game.load("graphics", bytes(graphics))


def write_settings(folder: Path, *, car: str, track: str, layout: str = "", **assists: int) -> None:
    """Write ``cfg/race.ini`` and ``cfg/assists.ini`` as the game keeps them in Documents.

    *assists* have the names of :class:`rdc.wire.ac.settings.Assists`; the others are 0.
    """
    values = {name: assists.pop(name, 0) for name in Assists.__dataclass_fields__}
    if assists:
        raise ValueError(f"unknown assists: {sorted(assists)}")
    cfg = folder / "cfg"
    cfg.mkdir(parents=True, exist_ok=True)
    lines = [f"{name.upper()}={value}" for name, value in values.items()]
    (cfg / "assists.ini").write_text("\n".join(["[ASSISTS]", *lines, ""]), "utf-8")
    (cfg / "race.ini").write_text(
        f"[RACE]\nTRACK={track}\nCONFIG_TRACK={layout}\nMODEL={car}\nCARS=1\nAI_LEVEL=90\n"
        "PENALTIES=0\n\n[SESSION_0]\nNAME=Practice\nTYPE=1\nDURATION_MINUTES=0\n",
        "utf-8",
    )


# --------------------------------------------------------------------------------------
# As a process of its own
# --------------------------------------------------------------------------------------


class GameProcess:
    """The stand-in in another process, with the made-up drive or a recording."""

    def __init__(
        self,
        prefix: str,
        *,
        speed: float = 1.0,
        rate_hz: float = RATE_HZ,
        recording: Path | None = None,
        **drive: object,
    ) -> None:
        command = [sys.executable, str(Path(__file__).resolve()), prefix]
        command += ["--speed", str(speed), "--rate", str(rate_hz), "--drive", json.dumps(drive)]
        if recording is not None:
            command += ["--recording", str(recording)]
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
        )
        ready = self._process.stdout.readline().split()
        if ready[:1] != ["ready"]:
            self._process.wait(10)
            raise RuntimeError("the stand-in game didn't start")
        #: Its own number: in a virtual environment the started program is only a launcher.
        self.pid = int(ready[1])

    def __enter__(self) -> GameProcess:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def do(self, command: str, **values: object) -> None:
        """Send a command and wait until it's done: pause, resume, restart, menu, set, quit."""
        self._process.stdin.write(json.dumps({"do": command, **values}) + "\n")
        self._process.stdin.flush()
        answer = self._process.stdout.readline().strip()
        if answer != "ok":
            raise RuntimeError(answer or "the stand-in game has ended")

    def set(self, **fields: object) -> None:
        self.do("set", fields=fields)

    def kill(self) -> None:
        """Crash: the process is gone without a last change."""
        if self._process.poll() is None:
            with contextlib.suppress(OSError):
                os.kill(self.pid, signal.SIGTERM)  # on Windows this ends it at once
        self._process.wait(10)

    def wait(self, timeout: float | None = None) -> int:
        """Wait for the end, for example of a recording."""
        return self._process.wait(timeout)

    def close(self) -> None:
        """Close the game normally."""
        if self._process.poll() is None:
            try:
                self.do("quit")
                self._process.wait(10)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                self.kill()
        for stream in (self._process.stdin, self._process.stdout):
            with contextlib.suppress(OSError):
                stream.close()


def _read_commands(into: queue.Queue) -> None:
    for line in sys.stdin:
        into.put(json.loads(line))
    into.put({"do": "quit", "silent": True})


def _run_drive(game: AcGame, drive: MadeUpDrive, commands: queue.Queue, args) -> None:
    step = 1.0 / args.rate
    last = time.perf_counter()
    while True:
        while not commands.empty():
            command = commands.get()
            name = command["do"]
            try:
                if name == "set":
                    game.set(**command["fields"])
                elif name in ("pause", "resume", "restart", "menu"):
                    getattr(drive, name)()
                elif name != "quit":
                    raise ValueError(f"unknown command {name}")
                answer = "ok"
            except (AttributeError, TypeError, ValueError) as error:
                answer = f"error: {error}"
            if not command.get("silent"):
                print(answer, flush=True)
            if name == "quit":
                return
        time.sleep(step)
        now = time.perf_counter()
        drive.advance((now - last) * args.speed)
        last = now


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix", help="the areas are called <prefix>_physics and so on")
    ap.add_argument("--recording", type=Path, help="play this instead of a made-up drive")
    ap.add_argument("--speed", type=float, default=1.0, help="game seconds per real second")
    ap.add_argument("--rate", type=float, default=RATE_HZ, help="changes per second")
    ap.add_argument("--drive", type=json.loads, default={}, help="values of MadeUpDrive, as JSON")
    ap.add_argument("--allow-real-names", action="store_true")
    args = ap.parse_args()

    commands: queue.Queue = queue.Queue()
    with AcGame(args.prefix, allow_real_names=args.allow_real_names) as game:
        drive = None if args.recording else MadeUpDrive(game, **args.drive)
        print("ready", os.getpid(), flush=True)
        threading.Thread(target=_read_commands, args=(commands,), daemon=True).start()
        if drive is not None:
            _run_drive(game, drive, commands, args)
            return 0

        stop = threading.Event()

        def obey() -> None:  # a recording can only be ended
            while commands.get()["do"] != "quit":
                print("error: a recording can only be ended with quit", flush=True)
            stop.set()

        threading.Thread(target=obey, daemon=True).start()
        play_recording(game, args.recording, speed=args.speed, stop=stop)
        if stop.is_set():
            print("ok", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
