"""Read the drive so far from the recording that is being written (feature 010, D4, design 5.1).

A page is often opened in the middle of a drive. The live state is then built again from the
start of the recording, and joined with the packets that arrived meanwhile.

Feeding every packet of a race of 99 minutes takes minutes, so it is thinned out, in a way that
doesn't change the result:

* Nearly all that the live state remembers of an old lap hangs on a value that jumps: a lap
  number, a place, the pits, an invalid lap. The packets around each jump are fed, and between
  two jumps one look every 2 s is enough.
* The board looks at fixed moments of the game's clock (``board.moment_of``). It is given just those
  packets that it would have looked at, so the times of what happened are the same too.
* What isn't sent 60 times per second is always fed, apart from repeats.
* The times of the reference lap and the engine's temperature are taken from every packet.
* In the last laps the board gets all of its 20 looks per second, because gaps and their
  changes are measured in them.

The recorder isn't touched, and the file is only open for a moment at a time: the driver may
want to delete it.
"""

from __future__ import annotations

import contextlib
import io
import math
import struct
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Protocol

from rdc.capture.rawlog import (
    FILE_HEADER,
    MAX_DATAGRAM,
    RECORD_HEADER,
    RawLogError,
    read_file_header,
)
from rdc.config import Paths
from rdc.ingest.compress import is_compressed, open_raw
from rdc.live.board import ENGINE_C, SAMPLE_S, TYRES_S, Board
from rdc.live.engine import LiveEngine
from rdc.store import layout
from rdc.wire.f1_2023.car_telemetry import CarTelemetryCodec
from rdc.wire.f1_2023.lap_data import LapDataCodec
from rdc.wire.header import HEADER_SIZE, MAX_CARS
from rdc.wire.registry import default_registry

BLOCK_BYTES = 1 << 20
READ_BYTES = 32 << 20
#: The recorder writes in blocks of 1 MB, so the newest seconds aren't in the file at first.
LOOK_AGAIN_S = 0.5
WAIT_S = 10.0
#: The end of the recording in which the board gets every look: about 7 minutes, 4 laps or more.
LAST_LAPS_BYTES = 160_000_000
#: What a compressed recording grows by (measured: 2.8 to 2.9).
COMPRESSION = 2.9
#: Moments of the board between two looks when nothing jumps: 2 s, as a safety car could come
#: and go.
GLANCE = 40

MOTION, SESSION, LAP_DATA, EVENT, PARTICIPANTS = 0, 1, 2, 3, 4
TELEMETRY, STATUS, RESULT, DAMAGE, HISTORY, TYRE_SETS = 6, 7, 8, 10, 11, 12
_USED = frozenset({MOTION, SESSION, LAP_DATA, EVENT, PARTICIPANTS, TELEMETRY, STATUS, RESULT,
                   DAMAGE, HISTORY, TYRE_SETS})
#: A button was pressed, and a speed trap. Neither is used, and they come often.
_IDLE_EVENTS = (b"BUTN", b"SPTP")

#: Of what isn't sent with every frame, the engine or the drive itself needs these.
_FOR_ENGINE = frozenset({SESSION, EVENT, RESULT, DAMAGE})

#: A record's length and time, and its packet's header without the last byte.
_HEAD = struct.Struct("<Id" + "HBBBBBQfIIB")
#: Of each car, the 14 values of LapData that jump, from the place to the result.
_JUMPS = struct.Struct("<" + "30x14s6x" * MAX_CARS).unpack_from
_LAP, _PENALTIES, _RESULT = 1, 6, 13
#: Of each car, the type and the age of the tyres.
_FITTED = struct.Struct("<" + "26x2s27x" * MAX_CARS).unpack_from
#: The session's clock: a Session packet in which only this is new is a repeat.
_TIME_LEFT = slice(9, 11)
#: Of the driver's car: the lap's clock, its metre, its number and the sector.
_CAR_BYTES = LapDataCodec.ITEM.size
_SAMPLE = struct.Struct("<4xI10xf9xB2xB").unpack_from
_ENGINE_AT = HEADER_SIZE + ENGINE_C.size - 2
_TEMPERATURE = struct.Struct("<H").unpack_from


_Packet = tuple[int, bytes, float]
"""Its number in the order of the recording, the packet, and when it was received."""


class Drive(Protocol):
    """What is fed. ``rdc.live.hub.Drive``."""

    over: bool
    engine: LiveEngine
    board: Board

    def feed(self, payload: bytes, now: float) -> None: ...
    def feed_engine(self, payload: bytes, now: float) -> None: ...
    def feed_board(self, payload: bytes, now: float) -> None: ...


def recordings(paths: Paths, session_uid: int) -> list[Path]:
    """All parts of one drive, oldest first."""
    found: dict[str, Path] = {}
    for path in layout.raw_logs(paths):
        name = path.name.split(".f1raw")[0]
        if name.endswith(f"_{session_uid}"):
            found.setdefault(name, path)  # the uncompressed one comes first
    return list(found.values())


class SoFar:
    """Feeds ``drive`` with the recordings of ``session_uid``, up to the frame ``until``."""

    def __init__(self, paths: Paths, session_uid: int, drive: Drive, until: int | None,
                 stop: threading.Event) -> None:
        """Without ``until``, up to the end of what is there."""
        self._paths = paths
        self._uid = session_uid
        self._drive = drive
        self._until = until
        self._stop = stop
        self.reached = False
        """The frame ``until`` was found, so nothing is missing."""
        self.packets = 0
        self.last_at = 0.0
        """When the newest packet was received: seconds since that recorder started."""
        self.last_t: float | None = None
        """The same in the game's time."""

        self._read: dict[str, int] = {}
        """Name of a recording -> how much of it was read."""
        self._left = 0.0
        self._last_laps = False
        self._cars: tuple[bytes, ...] | None = None
        self._clock = 0
        """The driver's lap clock."""
        self._moment = self._look = self._glanced = 0
        """Of the board's looks at the cars and at the tyres, and when it last had one."""
        self._wanted = False
        """The board has to get its next look at the cars: after a jump, or for a glance."""
        self._tyre_looks = 0
        """Looks at the tyres that are still wanted after a jump."""
        self._wants_tyres = self._wants_rest = False
        """What is fed of the frame that is read."""
        self._fitted: tuple[bytes, ...] | None = None
        self._hottest = 0
        self._same: dict[int, bytes] = {}
        """Car -> its lap list, as it was fed last. The driver's tyre sets are at -1, and the
        session is at -2."""
        self._repeated_session: _Packet | None = None

        self._waiting: list[_Packet] = []
        """What has to be fed before the board gets its next LapData, in this order."""
        self._newest: dict[int, _Packet] = {}
        """The same for the kinds of which only the newest one counts."""
        self._moment_began: _Packet | None = None
        self._previous: _Packet | None = None
        """LapData that wasn't fed. If the next one jumps, these two were right before it."""
        self._tyres_began: _Packet | None = None
        """The same for CarStatus: the board's look at the tyres."""

    def run(self) -> bool:
        """True if nothing is missing. Raises OSError, RawLogError or zstd's own error."""
        waited = 0.0
        while not self._stop.is_set():
            files = recordings(self._paths, self._uid)
            sizes = [_size(path) for path in files]
            for i, path in enumerate(files):
                self._read_on(path, sizes[i], sum(sizes[i + 1:]))
            if self.reached or self._until is None:
                self._finish()
                return True
            if waited >= WAIT_S:
                self._finish()
                return False
            self._stop.wait(LOOK_AGAIN_S)
            waited += LOOK_AGAIN_S
        return False

    def _finish(self) -> None:
        """What was left out last is the newest there is."""
        lap_data = self._previous
        self._release(cars=True)
        for packet in (lap_data, self._repeated_session):
            if packet is not None:
                self._drive.feed_engine(packet[1], packet[2])

    def missing_s(self, first_t: float | None) -> float:
        """The game's time between the end of what was read and ``first_t``."""
        if first_t is None:
            return 0.0
        return math.inf if self.last_t is None else max(0.0, first_t - self.last_t)

    # ------------------------------------------------------------------ the files

    def _read_on(self, path: Path, size: float, later: float) -> None:
        name = path.name.split(".f1raw")[0]
        at = self._read.get(name, 0)
        if is_compressed(path):
            if name in self._read:
                return  # it was compressed after it had been read
            blocks = _blocks_of_compressed(path)
        else:
            blocks = _blocks(path, at)
        rest = b""
        with contextlib.closing(blocks):
            for block in blocks:
                if self._stop.is_set() or self.reached:
                    break
                data = rest + block if rest else block
                start = 0
                if at == 0:
                    if len(data) < FILE_HEADER.size:
                        return  # nothing was written yet
                    read_file_header(io.BytesIO(data[: FILE_HEADER.size]))
                    start = FILE_HEADER.size
                self._left = size - at + later
                used = self._feed(data, start)
                at += used
                rest = data[used:]
        self._read[name] = at

    # ------------------------------------------------------------------ the packets

    def _feed(self, data: bytes, at: int) -> int:
        """Take each whole record of ``data``. Returns where the first one that isn't starts."""
        head, uid, end = _HEAD.unpack_from, self._uid, len(data)
        until = 1 << 32 if self._until is None else self._until
        contract, sizes = None, {}
        while at + _HEAD.size <= end:
            (length, when, format_, _, _, _, version, pid, its_uid, t, frame, overall, me) = head(
                data, at)
            if length > MAX_DATAGRAM:
                raise RawLogError(f"implausible datagram length {length}; file is corrupt")
            start = at + RECORD_HEADER.size
            stop = start + length
            if stop > end:
                break
            at = stop
            if its_uid != uid or length < HEADER_SIZE:
                continue
            if overall >= until:
                self.reached = True
                break
            self.packets += 1
            self.last_at = when
            if overall:
                self.last_t = t
            if (format_, version) != contract:
                contract = format_, version
                sizes = _sizes(format_, version)
            if sizes.get(pid) != length:
                continue
            if pid == LAP_DATA:
                self._on_lap_data(data, start, stop, when, t, frame, me)
            elif pid == TELEMETRY:
                if self._wants_rest:
                    self._release(cars=False)
                    self._drive.feed(data[start:stop], when)
                    continue
                at_car = start + me * CarTelemetryCodec.ITEM.size + _ENGINE_AT
                if (engine_c := _TEMPERATURE(data, at_car)[0]) > self._hottest:
                    self._hottest = engine_c
                    self._drive.board.heat(data[start:stop])
            elif pid == STATUS:
                if self._wants_tyres:
                    self._on_status(data, start, stop, when)
            elif pid == MOTION:
                if self._last_laps:  # the board looks at it with the next LapData
                    self._newest[pid] = self.packets, data[start:stop], when
            elif pid == DAMAGE:
                self._newest[pid] = self.packets, data[start:stop], when
            elif self._is_new(pid, data, start, stop, me):
                self._waiting.append((self.packets, data[start:stop], when))
            elif pid == SESSION:
                self._repeated_session = self.packets, data[start:stop], when
        return at

    def _is_new(self, pid: int, data: bytes, start: int, stop: int, me: int) -> bool:
        body = data[start + HEADER_SIZE : stop]
        if pid == EVENT:
            return body[:4] not in _IDLE_EVENTS
        if pid == HISTORY:
            which = body[0]
        elif pid == TYRE_SETS:
            if body[0] != me:
                return False
            which = -1
        elif pid == SESSION:
            self._last_laps = self._left - start < LAST_LAPS_BYTES
            body = body[: _TIME_LEFT.start] + body[_TIME_LEFT.stop :]
            which = -2
        else:
            return True
        if self._same.get(which) == body:
            return False
        self._same[which] = body
        return True

    def _on_lap_data(self, data: bytes, start: int, stop: int, when: float, t: float,
                     frame: int, me: int) -> None:
        drive = self._drive
        drive.over = False
        clock, metre, lap, sector = _SAMPLE(data, start + HEADER_SIZE + me * _CAR_BYTES)
        cars = _JUMPS(data, start + HEADER_SIZE)
        jump = (cars != self._cars and self._jumps(cars, me)) or clock < self._clock
        self._clock = clock
        moment, look = round(t / SAMPLE_S), round(t / TYRES_S)  # ``moment_of``
        begins, looks = moment != self._moment, look != self._look
        self._moment, self._look = moment, look

        if jump:
            self._wanted = True
            self._tyre_looks = 3  # the next one may be before the board sees the cars
        elif begins and moment - self._glanced >= GLANCE:
            self._wanted = True
        self._wants_tyres = jump or looks
        self._wants_rest = looks and self._last_laps
        self._tyre_looks -= looks and self._tyre_looks > 0

        packet = data[start:stop]
        if jump or (begins and (self._wanted or self._last_laps)):
            self._release(cars=jump)
            self._wanted = jump
            self._glanced = moment
            drive.feed_board(packet, when)
        else:
            if begins:
                self._moment_began = self.packets, packet, when
            self._previous = self.packets, packet, when
        if jump:
            drive.feed_engine(packet, when)
        else:
            drive.engine.sample(frame, lap, metre, clock, sector)

    def _on_status(self, data: bytes, start: int, stop: int, when: float) -> None:
        fitted = _FITTED(data, start + HEADER_SIZE)
        new, self._fitted = fitted != self._fitted, fitted
        if new or self._last_laps or self._tyre_looks > 0:
            self._release(cars=True)
            self._drive.feed(data[start:stop], when)
        else:
            self._tyres_began = self.packets, data[start:stop], when

    def _release(self, *, cars: bool) -> None:
        """Feed what came before the packet that follows. Whatever is fed keeps the order of the
        recording: something older after something newer would look like a flashback.

        With ``cars``, also the LapData that the board didn't get."""
        packets = [*self._waiting, *self._newest.values()]
        if self._tyres_began is not None:
            packets.append(self._tyres_began)
        if cars:
            packets += filter(None, {self._moment_began, self._previous})
        self._waiting, self._newest = [], {}
        self._moment_began = self._previous = self._tyres_began = None
        for _, packet, when in sorted(packets):
            if packet[6] in _FOR_ENGINE:
                self._drive.feed(packet, when)
            else:
                self._drive.feed_board(packet, when)

    def _jumps(self, cars: tuple[bytes, ...], me: int) -> bool:
        before, self._cars = self._cars, cars
        if before is None:
            return True
        jump = False
        for i, (old, new) in enumerate(zip(before, cars, strict=True)):
            if old == new:
                continue
            if (i == me or old[:4] != new[:4]  # place, lap, pits, stops
                    or old[_PENALTIES] != new[_PENALTIES] or old[_RESULT] != new[_RESULT]):
                jump = True
            if new[_LAP] != old[_LAP]:
                if i == me:
                    self._hottest = 0
                if new[_LAP] < old[_LAP]:
                    self._same.clear()  # a flashback: the board drops laps
        return jump


def _sizes(format_: int, version: int) -> dict[int, int]:
    """Packet id -> size, by format, id and version (constitution principle III)."""
    codecs = {pid: default_registry.get((format_, pid, version)) for pid in _USED}
    return {pid: codec.wire_size for pid, codec in codecs.items() if codec is not None}


def _size(path: Path) -> float:
    try:
        size = path.stat().st_size
    except OSError:
        return 0  # its reading fails too, and says why
    return size * COMPRESSION if is_compressed(path) else size


def blocks(path: Path, at: int = 0) -> Iterator[bytes]:
    """What a recording holds from ``at`` on. A compressed one is only read from its start."""
    return _blocks_of_compressed(path) if is_compressed(path) else _blocks(path, at)


def _blocks(path: Path, at: int) -> Iterator[bytes]:
    """The next part is read while this one is worked on.

    Closing a new recording can take 0.1 s or more each time (measured; probably the virus
    scanner). So it is opened once per READ_BYTES and not once per block, and nothing waits
    for the close.
    """

    def read(at: int) -> bytes:
        file = path.open("rb", buffering=0)
        try:
            file.seek(at)
            return file.read(READ_BYTES)
        finally:
            threading.Thread(target=file.close, name="live-close", daemon=True).start()

    with ThreadPoolExecutor(1, thread_name_prefix="live-read") as pool:
        part = read(at)
        while part:
            at += len(part)
            coming = pool.submit(read, at)
            for start in range(0, len(part), BLOCK_BYTES):
                yield part[start : start + BLOCK_BYTES]
            part = coming.result()


def _blocks_of_compressed(path: Path) -> Iterator[bytes]:
    with open_raw(path) as file:
        while block := file.read(BLOCK_BYTES):
            yield block
