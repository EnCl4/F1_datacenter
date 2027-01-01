"""The state of a drive in Assetto Corsa for the live page, and the drive so far (feature 013,
D10, design 5.3 and 5.5).

``AcShown`` holds an ``AcEngine``, which makes the laps, the reference lap, the fuel and the
difference for the wheel too, so page and wheel can't disagree. ``AcDrives`` chooses the drive,
and reads what happened before the page was opened:

* The live records go to a first state, so the page shows the car at once.
* A second thread feeds all recordings of the drive to a new state, up to the copy that arrived
  first. Nothing is left out: one record holds everything, and reading is quick enough.
* The records that arrived meanwhile follow, and the new state takes the place of the first one.

The number of a copy can't say where to stop: it begins again with each recording of a drive, and
stands still in a pause. But the recorder saves the same bytes that it passes on, and no two
copies of a driven car are the same. Two of a pause can be, and then they say the same.

``AcDrives`` belongs to the thread that receives. Nothing in here has a clock: each call takes
``now``, apart from a drive that was only read, whose age is the one of its recording.
"""

from __future__ import annotations

import contextlib
import io
import logging
import struct
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np

from rdc.capture.rawlog import (
    FILE_HEADER,
    MAX_DATAGRAM,
    RECORD_HEADER,
    RawLogError,
    read_file_header,
)
from rdc.config import Paths
from rdc.games.ac_files import Circuit
from rdc.ingest.compress import is_compressed
from rdc.live.ac.coach import LapCoach
from rdc.live.ac.engine import AcEngine, first_records
from rdc.live.ac.reference import make_provider
from rdc.live.catch_up import LOOK_AGAIN_S, WAIT_S, blocks, recordings
from rdc.live.earlier import shape_of
from rdc.models import GAME_ASSETTO_CORSA
from rdc.wire.header import AC_COPY, HEADER_SIZE, decode_header

log = logging.getLogger("rdc.live.ac.drive")

COPIES_PER_S = 62.5
JOINED = round(1.0 * COPIES_PER_S)
"""A drive whose first copy has a higher number was joined on the way."""
HOLE = round(2.0 * COPIES_PER_S)
"""So many missing copies are read from the recording."""
AGAIN_S = 30.0
MAX_WAITING = 20_000
"""Records kept while the recording is read: more than 5 minutes."""

#: Where the header has the number of the drive.
_UID = struct.Struct("<7xQ")

LoadCircuit = Callable[[str, str], Circuit]


class Trouble(Protocol):
    def note(self, where: str, exc: Exception) -> None: ...


class AcShown:
    """The live state of one drive."""

    game = GAME_ASSETTO_CORSA

    def __init__(
        self, uid: int, engine: AcEngine, coach: LapCoach, trouble: Trouble, now: float
    ) -> None:
        self.uid = uid
        self.engine = engine
        self.coach = coach
        engine.on_lap = coach.take
        self.over = self.closed = False
        """The recorder was closed."""
        self.packets = 0
        self.seen_at = now
        """When it was made. Until the first copy, the values are as old as that."""
        self.number: int | None = None
        """Of the newest copy."""
        self.incomplete = False
        """What happened before the page was opened couldn't be read."""
        self.read_again = False
        """Something is missing, and the recording will be read once more."""
        self.circuit: Future[Circuit] | None = None
        """The files of the game, once the circuit is known."""
        self._trouble = trouble

    def feed(self, payload: bytes, now: float) -> None:
        self.packets += 1
        try:
            self.engine.feed(payload, now)
        except Exception as exc:  # the next record goes on
            self._trouble.note("reading a record of Assetto Corsa", exc)

    def driving(self, now: float) -> bool:
        return self.engine.driving(now)

    def quiet_s(self, now: float) -> float:
        """Since the car was driven. In a pause a copy still comes each second."""
        at = self.engine.driven_at
        return now - (self.seen_at if at is None else at)

    @property
    def files(self) -> Circuit | None:
        """None as long as they are being read."""
        return self.circuit.result() if self.circuit and self.circuit.done() else None

    @property
    def lap_shape(self) -> list[list[float]] | None:
        """From the first full lap, for a circuit without a line of its own."""
        return None if self.engine.driven_line is None else self._lap_shape

    @cached_property
    def _lap_shape(self) -> list[list[float]] | None:
        metres, *places = self.engine.driven_line
        at, length = metres.astype(int), self.engine.drive.track_length_m
        x, z = (np.full(max(length, at[-1]) + 1, np.nan) for _ in places)
        x[at], z[at] = places
        return shape_of(x, z, length)


class _SoFar:
    """A thread that builds the state of a drive again, from its start."""

    def __init__(
        self, paths: Paths, drive: AcShown, first: tuple[bytes, float] | None
    ) -> None:
        """``first``: the copy before which to stop. Without it, the end of what is there."""
        self.drive = drive
        self.waiting: deque[tuple[bytes, float]] = deque([first] if first else [])
        """Records that arrived since then, with ``first``."""
        self.offline = first is None
        self.done = False
        """The thread doesn't touch anything any more."""
        self.usable = False
        self.reached = False
        """``first`` was found, so nothing is missing."""
        self._passed = False
        """And what came after it."""
        self.last: bytes | None = None
        """The newest record that was read."""
        self._paths = paths
        self._until = first[0] if first else None
        self._first_at = first[1] if first else 0.0
        self._when = 0.0
        """When the record that is read was saved, in seconds since 1970."""
        self._read: dict[str, int] = {}
        """Name of a recording -> how much of it was read."""
        self._stop = threading.Event()
        threading.Thread(target=self._run, name="live-so-far", daemon=True).start()

    def cancel(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            self._read_all()
            if self.offline:
                self._set_clock(time.monotonic() - max(0.0, time.time() - self._when))
            elif self.reached:
                self._set_clock(self._first_at)
            self.usable = (self.reached or self.drive.engine.copy is not None) and not (
                self._stop.is_set()
            )
            while self.reached and len(self.waiting) > 10 and not self._stop.is_set():
                self.drive.feed(*self.waiting.popleft())
        except Exception:  # whatever is wrong with the recording, the live values go on
            self.usable = False
            log.exception("the drive so far couldn't be read")
        finally:
            self.done = True

    def _read_all(self) -> None:
        waited = 0.0
        while not self._stop.is_set():
            for path in recordings(self._paths, self.drive.uid):
                self._read_on(path)
                if self.reached:
                    return
            if self.offline or waited >= WAIT_S:
                return
            self._stop.wait(LOOK_AGAIN_S)  # the recorder saves once per second
            waited += LOOK_AGAIN_S

    def _read_on(self, path: Path) -> None:
        name = path.name.split(".f1raw")[0]
        at = self._read.get(name, 0)
        if is_compressed(path) and at:
            return  # it was compressed after it had been read
        began, rest = _began(name), b""
        with contextlib.closing(blocks(path, at)) as parts:
            for part in parts:
                if self._stop.is_set() or self._passed:
                    break
                data, start = rest + part, 0
                if at == 0:
                    if len(data) < FILE_HEADER.size:
                        return  # nothing was written yet
                    read_file_header(io.BytesIO(data[: FILE_HEADER.size]))
                    start = FILE_HEADER.size
                used = self._feed(data, start, began)
                at += used
                rest = data[used:]
        self._read[name] = at

    def _feed(self, data: bytes, at: int, began: float) -> int:
        """Each whole record of ``data``. Returns where the first one that isn't starts."""
        while at + RECORD_HEADER.size <= len(data):
            length, when = RECORD_HEADER.unpack_from(data, at)
            if length > MAX_DATAGRAM:
                raise RawLogError(f"implausible record length {length}; file is corrupt")
            start = at + RECORD_HEADER.size
            if start + length > len(data):
                break
            at = start + length
            payload = data[start:at]
            if length < HEADER_SIZE or _UID.unpack_from(payload)[0] != self.drive.uid:
                continue
            if payload == self._until:
                # In a pause all copies are the same, and the page got the newest of them.
                self.reached, self._when = True, began + when
                continue
            if self.reached:
                self._passed = True
                break
            self.last, self._when = payload, began + when
            self.drive.feed(payload, self._when)
        return at

    def _set_clock(self, now: float) -> None:
        """The times of the recording become those of this program, where the record that was read
        last came at ``now``."""
        engine, later = self.drive.engine, now - self._when
        if engine.copy is not None:
            engine.heard_at += later
            engine.driven_at += later

    def rest(self) -> list[tuple[bytes, float]]:
        """What has to follow. If the file didn't show where to stop, it may hold some of it."""
        waiting = list(self.waiting)
        if not self.reached:
            for i, (payload, at) in enumerate(waiting):
                if payload == self.last:
                    self._set_clock(at)
                    return waiting[i + 1 :]
            self._set_clock(self._first_at)
        return waiting


def _began(name: str) -> float:
    """When a recording began, by its name."""
    try:
        at = datetime.strptime(name.split("_")[0], "%Y-%m-%dT%H-%M-%S")
    except ValueError:
        return 0.0
    return at.replace(tzinfo=UTC).timestamp()


class AcDrives:
    """The drives of this game, as the records come in."""

    def __init__(self, paths: Paths, trouble: Trouble, load_circuit: LoadCircuit) -> None:
        self.drive: AcShown | None = None
        """The newest one that has a copy."""
        self._next: AcShown | None = None
        """The one of which only the state or the files came."""
        self._so_far: _SoFar | None = None
        self._read_at = 0.0
        self._offline_tried: set[int] = set()
        self._paths = paths
        self._trouble = trouble
        self._load_circuit = load_circuit

    @property
    def reading(self) -> bool:
        return self._so_far is not None

    def cancel(self) -> None:
        if self._so_far is not None:
            self._so_far.cancel()
            self._so_far = None

    def take(self, payload: bytes, now: float) -> bool:
        """One record that a parser is known for. True for a copy."""
        header = decode_header(payload)
        uid, is_copy = header.session_uid, header.packet_id == AC_COPY
        if uid == 0:
            return False
        drive = next((d for d in (self.drive, self._next) if d and d.uid == uid), None)
        if drive is None:
            self.cancel()
            engine = AcEngine(
                make_provider(self._paths),
                lambda uid: first_records(self._paths, uid),
                lookup_in_background=True,
            )
            drive = self._next = self._shown(uid, engine, now)
        if is_copy and self._misses(drive, header.overall_frame_identifier, now):
            self._read(drive, (payload, now))
        elif self._so_far is not None:
            self._keep(self._so_far, payload, now)
        drive.feed(payload, now)
        if is_copy:
            drive.over = drive.closed = False
            if drive is self._next:
                self.drive, self._next = drive, None
        self._ask_circuit(drive)
        return is_copy

    def turn(self, now: float) -> None:
        """Put the state that was read in place of the one that began on the way."""
        so_far = self._so_far
        if so_far is None or not so_far.done:
            return
        self._so_far = None
        read, shown = so_far.drive, self.drive
        if so_far.offline:
            if so_far.usable and shown is None and self._next is None:
                read.read_again = True  # its end may still be with the recorder
                self.drive = read
                self._ask_circuit(read)
            return
        if not so_far.usable:
            shown.incomplete = True
            return
        for payload, at in so_far.rest():
            read.feed(payload, at)
        read.incomplete = not so_far.reached
        read.number, read.read_again = shown.number, shown.read_again
        read.over, read.closed = shown.over, shown.closed
        read.circuit = shown.circuit
        self.drive = read
        self._ask_circuit(read)

    def read_offline(self, uid: int, now: float) -> None:
        """Nothing arrives, but the recorder has a drive."""
        if self.drive or self._next or self._so_far or uid in self._offline_tried:
            return
        self._offline_tried.add(uid)
        self._so_far = _SoFar(self._paths, self._empty(uid, now), None)

    def _empty(self, uid: int, now: float) -> AcShown:
        """For the thread that reads, where looking for an earlier lap delays nobody."""
        return self._shown(uid, AcEngine(make_provider(self._paths)), now)

    def _shown(self, uid: int, engine: AcEngine, now: float) -> AcShown:
        return AcShown(uid, engine, LapCoach(self._paths, self._trouble), self._trouble, now)

    def _misses(self, drive: AcShown, number: int, now: float) -> bool:
        """Whether something of the drive wasn't received that the recorder may have."""
        last, drive.number = drive.number, number
        if last is None and not drive.read_again:
            # The numbers begin again in each recording, so a low one isn't enough.
            return number > JOINED or self._has_parts(drive.uid)
        if not (drive.read_again or number < last or number > last + HOLE):
            return False
        if last is not None and now - self._read_at < AGAIN_S:
            drive.read_again = True  # later
            return False
        return True

    def _has_parts(self, uid: int) -> bool:
        try:
            return len(recordings(self._paths, uid)) > 1
        except OSError as exc:
            self._trouble.note("looking for the recordings of a drive", exc)
            return False

    def _read(self, drive: AcShown, first: tuple[bytes, float]) -> None:
        self.cancel()
        drive.read_again = False
        self._read_at = first[1]
        self._so_far = _SoFar(self._paths, self._empty(drive.uid, first[1]), first)

    def _keep(self, so_far: _SoFar, payload: bytes, now: float) -> None:
        if so_far.offline:
            return
        so_far.waiting.append((payload, now))
        if len(so_far.waiting) > MAX_WAITING:
            self.cancel()
            if self.drive is not None:
                self.drive.incomplete = True

    def _ask_circuit(self, drive: AcShown) -> None:
        """Once per drive, in a thread of its own: it reads from the disk."""
        static = drive.engine.drive.static
        if drive.circuit is not None or static is None:
            return
        found = drive.circuit = Future()
        place = static.text("track"), static.text("track_configuration")

        def load() -> None:
            try:
                found.set_result(self._load_circuit(*place))
            except Exception as exc:
                self._trouble.note("reading the files of the circuit", exc)
                found.set_result(Circuit())

        threading.Thread(target=load, name="live-circuit", daemon=True).start()
