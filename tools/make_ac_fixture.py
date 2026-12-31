"""Make Assetto Corsa recordings without the game: from the saved test drive, and for the tests.

``convert`` turns the test drive of 2026-12-30, saved by a small test reader, into the
recordings that the recorder would have made of it (spec 012, design 4.2):

* every 16 ms the newest physics and graphics seen, and once per second in a pause
* a new recording where the game's time left jumps up by more than 1 s, its finished laps
  fall, or its session changes (design D7)
* a step in which the test reader saw nothing new is a missing copy: its number is used up
* the drive numbers are made up and fixed. The start in the file name comes from the time
  of ``race_out.json``, which the game writes when it closes

``cut`` makes the small file for the repository, which is public. It's made of real bytes,
but not of all of them, and these are changed:

* player name, surname and nick in the static area, with the padding after them: zeroed
* ``race.ini``: the driver's name, nationality and nation of every car, and the server, name,
  team, id and password of the online section: emptied
* ``ui_car.json`` and ``ui_track.json``: empty, because they are files of the game
* only a few seconds of the drive are kept. A copy that knows a finished lap is refused,
  and no copy is near the finish line, so no complete lap time can be read from the file

Usage:
    python tools/make_ac_fixture.py convert <test-drive-folder> <recordings-folder> [--game <folder>]
    python tools/make_ac_fixture.py cut <recording.f1raw> <dest.f1raw> [--keep 0-0.7,51-52]
"""

from __future__ import annotations

import argparse
import struct
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rdc.capture.memory import MAX_FILE
from rdc.capture.rawlog import RawLogWriter, iter_records
from rdc.wire.ac.copy import SIZES, CopyCodec
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_PAUSE, Graphics
from rdc.wire.ac.settings import (
    ASSISTS_INI,
    RACE_INI,
    UI_CAR,
    UI_TRACK,
    FileCodec,
    pack_file,
)
from rdc.wire.ac.static import Static
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_STATE,
    HEADER_SIZE,
    decode_header,
    pack_ac_header,
)

PERIOD_S = 0.016
PAUSE_PERIOD_S = 1.0
OFF_ENDS_AFTER_S = 5.0
TIME_LEFT_JUMP_MS = 1000.0

#: Made up. One for each drive of the test drive, in order.
DRIVE_NUMBERS = (1_201_230_000_000_000_001, 1_201_230_000_000_000_002)

PROBE_RECORD = struct.Struct("<BHd")
PHYSICS, GRAPHICS, STATIC = range(3)

#: Seconds of the first drive that the test file keeps: the start in the pit box, the pit
#: box and pit lane exits, the car leaving the track and coming back, and two sector changes.
FIXTURE_PARTS = (
    (0.0, 0.7),
    (6.4, 7.1),
    (10.8, 11.5),
    (35.4, 36.9),
    (38.4, 39.2),
    (51.0, 52.0),
    (100.5, 101.5),
)
MAX_FIXTURE = 500 * 1000

PRIVATE_SETTINGS = {
    "CAR": {"DRIVER_NAME", "NATIONALITY", "NATION_CODE"},
    "REMOTE": {"SERVER_IP", "SERVER_PORT", "NAME", "TEAM", "GUID", "PASSWORD"},
}


# --------------------------------------------------------------------------------------
# convert
# --------------------------------------------------------------------------------------


def read_probe(path: Path) -> Iterator[tuple[int, float, bytes]]:
    """Yield ``(area, seconds, bytes)`` of the test reader's file."""
    with path.open("rb", buffering=1 << 20) as handle:
        while len(head := handle.read(PROBE_RECORD.size)) == PROBE_RECORD.size:
            area, size, at = PROBE_RECORD.unpack(head)
            body = handle.read(size)
            if len(body) < size:
                return
            yield area, at, body


class Converter:
    """Does what the recorder does, with the test drive in the place of the game."""

    def __init__(self, out_dir: Path, files: dict[str, bytes], wall_offset: float) -> None:
        self.out_dir = out_dir
        self.files = files
        self.wall_offset = wall_offset  # test drive seconds to Unix time
        self.paths: list[Path] = []
        self.missed = 0
        self._writer: RawLogWriter | None = None
        self._areas: list[bytes | None] = [None, None, None]
        self._fresh = False  # something new since the last step

    def feed(self, area: int, at: float, body: bytes) -> None:
        while self._writer is not None and self._start + self._steps * PERIOD_S < at:
            self._step(self._start + self._steps * PERIOD_S)
        if area == STATIC and self._writer is not None and body != self._areas[STATIC]:
            self._write(AC_STATE, 0, body, at)
        self._areas[area] = body
        self._fresh = True
        if self._writer is None and self._ready():
            self._begin(at)

    def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            self._writer = None

    def _ready(self) -> bool:
        return None not in self._areas and self._graphics().status == STATUS_LIVE

    def _graphics(self) -> Graphics:
        return Graphics.parse(self._areas[GRAPHICS])

    def _begin(self, at: float) -> None:
        self.close()
        self._drive = DRIVE_NUMBERS[len(self.paths)]
        started = datetime.fromtimestamp(at + self.wall_offset, UTC)
        path = self.out_dir / f"{started:%Y-%m-%dT%H-%M-%S}_{self._drive}.f1raw"
        self.paths.append(path)
        self._writer = RawLogWriter(path, port=0)
        self._writer.open()
        self._start = at
        self._steps = 0
        self._number = 0
        self._last = self._graphics()
        self._first_left = self._last.session_time_left
        self._seconds = 0.0
        self._paused_at: float | None = None
        self._off_since: float | None = None
        self._write(AC_STATE, 0, self._areas[STATIC], at)
        for name, content in self.files.items():
            self._write(AC_FILE, 0, pack_file(name, content), at)

    def _step(self, at: float) -> None:
        now = self._graphics()
        self._steps += 1
        if now.status not in (STATUS_LIVE, STATUS_PAUSE):
            if self._off_since is None:
                self._off_since = at
            elif at - self._off_since >= OFF_ENDS_AFTER_S:
                self.close()
            return
        self._off_since = None

        if (
            now.session_time_left > self._last.session_time_left + TIME_LEFT_JUMP_MS
            or now.completed_laps < self._last.completed_laps
            or now.session != self._last.session
        ):
            self._begin(at)
            self._steps = 1
        self._last = now

        if now.status == STATUS_PAUSE:
            # Neither the driving time nor the number of the copy goes on in a pause.
            if self._paused_at is None or at - self._paused_at >= PAUSE_PERIOD_S:
                self._paused_at = at
                self._copy(at)
        else:
            self._paused_at = None
            self._number += 1
            self._seconds = (self._first_left - now.session_time_left) / 1000
            if self._fresh:
                self._copy(at)
            else:
                self.missed += 1
        self._fresh = False

    def _copy(self, at: float) -> None:
        physics, graphics = self._areas[PHYSICS], self._areas[GRAPHICS]
        body = SIZES.pack(len(physics), len(graphics)) + physics + graphics
        self._write(AC_COPY, self._number, body, at)

    def _write(self, record_type: int, number: int, body: bytes, at: float) -> None:
        header = pack_ac_header(record_type, self._drive, self._seconds, number)
        self._writer.write(header + body, at - self._start)


def game_file(folder: Path | None, *parts: str) -> bytes:
    """A small file of the game, or nothing if it isn't there."""
    path = folder.joinpath(*parts) if folder else None
    if path is None or not path.is_file() or path.stat().st_size > MAX_FILE:
        return b""
    return path.read_bytes()


def convert(probe_dir: Path, out_dir: Path, game_dir: Path | None = None) -> Converter:
    """Write the recordings of the test drive into *out_dir*."""
    source = probe_dir / "drive1.bin"
    end = 0.0
    car = track = layout = ""
    for area, at, body in read_probe(source):
        end = at
        if area == STATIC:
            static = Static.parse(body)
            car, track = static.text("car_model"), static.text("track")
            layout = static.text("track_configuration")

    files = {
        RACE_INI: game_file(probe_dir, "race.ini"),
        ASSISTS_INI: game_file(probe_dir, "assists.ini"),
        UI_CAR: game_file(game_dir, "content", "cars", car, "ui", "ui_car.json"),
        UI_TRACK: game_file(game_dir, "content", "tracks", track, "ui", layout, "ui_track.json"),
    }
    closed = (probe_dir / "race_out.json").stat().st_mtime
    converter = Converter(out_dir, files, wall_offset=closed - end)
    try:
        for area, at, body in read_probe(source):
            converter.feed(area, at, body)
    finally:
        converter.close()
    return converter


# --------------------------------------------------------------------------------------
# cut
# --------------------------------------------------------------------------------------


def anonymous_static(body: bytes) -> bytes:
    """Zero the player's names, and with them the padding that follows."""
    out = bytearray(body)
    start, end = Static.player_name.offset, Static.sector_count.offset
    out[start:end] = bytes(end - start)
    return bytes(out)


def anonymous_race_ini(content: bytes) -> bytes:
    """Empty every value that can name a person or a server. The rest stays as it is."""
    lines = []
    private: set[str] = set()
    for line in content.splitlines(keepends=True):
        text = line.decode("utf-8", errors="replace").strip()
        if text.startswith("["):
            section = text.strip("[]").upper()
            private = PRIVATE_SETTINGS.get("CAR" if section.startswith("CAR_") else section, set())
        elif text.split("=", 1)[0].strip().upper() in private:
            ending = line[len(line.rstrip(b"\r\n")) :]
            line = line.split(b"=", 1)[0] + b"=" + ending
        lines.append(line)
    return b"".join(lines)


def anonymous_file(name: str, content: bytes) -> bytes:
    if name == RACE_INI:
        return anonymous_race_ini(content)
    if name == ASSISTS_INI:
        return content  # eight assists and six rules, only numbers
    return b""


def cut(source: Path, dest: Path, parts: tuple[tuple[float, float], ...] = FIXTURE_PARTS) -> None:
    """Keep *parts* (seconds since the start of the recording) and make them anonymous."""
    with RawLogWriter(dest, port=0) as writer:
        for record in iter_records(source):
            head, body = record.payload[:HEADER_SIZE], record.payload[HEADER_SIZE:]
            kind = decode_header(head).packet_id
            if kind == AC_STATE:
                body = anonymous_static(body)
            elif kind == AC_FILE:
                name, content = FileCodec.decode(record.payload)
                body = pack_file(name, anonymous_file(name, content))
            elif not any(start <= record.timestamp < end for start, end in parts):
                continue
            else:
                lap = CopyCodec.decode(record.payload).graphics
                if lap.completed_laps or lap.last_time_ms or lap.best_time_ms:
                    raise SystemExit(f"the copy at {record.timestamp:.3f} s knows a finished lap")
            writer.write(head + body, record.timestamp)


def parse_parts(text: str) -> tuple[tuple[float, float], ...]:
    pairs = (part.split("-", 1) for part in text.split(","))
    return tuple((float(start), float(end)) for start, end in pairs)


def main() -> int:
    ap = argparse.ArgumentParser()
    commands = ap.add_subparsers(dest="command", required=True)
    one = commands.add_parser("convert")
    one.add_argument("source", type=Path)
    one.add_argument("dest", type=Path)
    one.add_argument(
        "--game", type=Path, help="the game's folder, for the names of car and circuit"
    )
    two = commands.add_parser("cut")
    two.add_argument("source", type=Path)
    two.add_argument("dest", type=Path)
    two.add_argument("--keep", type=parse_parts, default=FIXTURE_PARTS)
    args = ap.parse_args()

    if args.command == "convert":
        done = convert(args.source, args.dest, args.game)
        for path in done.paths:
            print(f"wrote {path}  ({path.stat().st_size / 1e6:.2f} MB)")
        print(f"  copies missing because the test reader saw nothing new: {done.missed}")
        return 0

    cut(args.source, args.dest, args.keep)
    size = args.dest.stat().st_size
    print(f"wrote {args.dest}  ({size / 1e3:.0f} KB)")
    if size > MAX_FIXTURE:
        print(f"  WARNING: over the {MAX_FIXTURE / 1e3:.0f} KB budget")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
