"""The library's live part: packets in, messages for every open page out (feature 010).

The live service passes each packet on after the wheel has been served (design 4.1). Here they
feed the live state of the drive, which is told to the pages 20 times per second (4.3). Nothing
here can reach back to the recorder or the wheel: they only send, and don't wait for anybody.

Each game has a state of its own, which goes on whether it is shown or not: here the one of F1 23,
and in ``live.ac.drive`` the one of Assetto Corsa (feature 013). The game that is driven is shown,
by the same rule as on the wheel. Another one begins with all messages anew.

Threads: one receives and owns the state that is shown, one watches the status files, and one
more reads the drive so far when a page is opened in the middle of a drive (``live.catch_up``).
After each lap in Assetto Corsa, another one compares it (``live.ac.coach``).
The pages are served by the event loop of the library. It only takes what is newest, so a page
that reads slowly, or not at all, delays nobody and gathers nothing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import socket
import sys
import threading
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from typing import Any

from rdc.capture.status import GAME_ASSETTO_CORSA, STATE_LISTENING, STATE_RECORDING
from rdc.config import Paths
from rdc.games import ac_files
from rdc.live import earlier as earlier_drives
from rdc.live import messages
from rdc.live.ac import messages as ac_messages
from rdc.live.ac.drive import AcDrives, AcShown, LoadCircuit
from rdc.live.board import Board
from rdc.live.catch_up import SoFar
from rdc.live.config import STATUS_FILE, load
from rdc.live.earlier import Earlier
from rdc.live.engine import LiveEngine
from rdc.live.reference import make_provider
from rdc.live.switch import driven_instead
from rdc.models import GAME_F1_23
from rdc.store.recorder import is_gone, recorder_status
from rdc.wire.header import AC_COPY, AC_FILE, AC_FORMAT, HEADER_SIZE, decode_header, peek_dispatch
from rdc.wire.registry import default_registry

log = logging.getLogger("rdc.live.hub")

SILENT_S = 2.0
STATE_S = 1.0
"""How often ``state`` is sent. It also tells the page that the library is still there."""
TURN_S = 0.05
#: Seconds between two messages of each kind. A little less than wanted, because packets come
#: 16.7 ms apart, and waiting for the next one would make it a frame later each time.
RATES = {"fast": 0.045, "car": 0.19, "race": 0.49}
ORDER = ("state", "drive", "race", "car", "laps", "coach", "log", "fast")

RECV_BUFFER = 65536
"""The files of Assetto Corsa are longer than any packet of F1 23."""
WATCH_S = 0.5
SERVICE_GONE_S = 5.0
SERVICE_STARTS_S = 10.0
"""The live service starts with the recorder, and takes a moment."""
BIND_AGAIN_S = 2.0
SWITCH_S = 0.0005
"""How long a thread may compute while another one waits. With Python's own 5 ms the thread that
receives waited that long for almost each of 380 packets per second while the drive so far was
read: the page fell 5 s behind in 9 s (measured), and packets would have been lost."""
FAILED_S = 5.0
"""For how long after an error the page says that values may be old."""

JOINED_S = 1.0
"""A drive whose first packet is later than this was joined on the way."""
HOLE_S = 2.0
"""Game time without packets that counts as missing."""
AGAIN_S = 30.0
MAX_WAITING = 100_000
"""Packets kept while the recording is read: more than 4 minutes."""
STRANGERS = 10

SESSION_ENDED = b"SEND"
EVENT, LAP_DATA, TELEMETRY, RESULT = 3, 2, 6, 8


class _Trouble:
    """Counts errors, and logs the first of each kind (design 6)."""

    def __init__(self) -> None:
        self.last_at = -math.inf
        self.count = 0
        self._known: set[tuple[str, str]] = set()

    def note(self, where: str, exc: Exception) -> None:
        self.last_at = time.monotonic()
        self.count += 1
        kind = (where, type(exc).__name__)
        if kind not in self._known:
            self._known.add(kind)
            log.error("live page: %s failed; this is logged once", where, exc_info=exc)


class Drive:
    """The live state of one drive in F1 23."""

    game = GAME_F1_23

    def __init__(self, uid: int, engine: LiveEngine, trouble: _Trouble, now: float) -> None:
        self.uid = uid
        self.engine = engine
        self.board = Board()
        self.over = False
        """The game ended it, or the recorder was closed."""
        self.closed = False
        """The latter."""
        self.heard_at = now
        self.packets = 0
        self.earlier: Earlier | None = None
        self.earlier_for: tuple | None = None
        self.incomplete = False
        """What happened before the page was opened couldn't be read."""
        self.read_again = False
        """The end of the recording was missing when it was read."""
        self._trouble = trouble

    @property
    def can_show(self) -> bool:
        return self.board.session is not None and self.engine.lap is not None

    def driving(self, now: float) -> bool:
        """In a pause the game sends nothing."""
        return self.quiet_s(now) <= SILENT_S

    def quiet_s(self, now: float) -> float:
        return now - self.heard_at

    def feed(self, payload: bytes, now: float) -> None:
        pid = payload[6]
        if pid == RESULT or (pid == EVENT and payload[HEADER_SIZE:][:4] == SESSION_ENDED):
            self.over = True
        elif pid == LAP_DATA:
            self.over = self.closed = False
        self.packets += 1
        self.feed_engine(payload, now)
        self.feed_board(payload, now)

    def feed_engine(self, payload: bytes, now: float) -> None:
        try:
            self.engine.feed(payload, now)
        except Exception as exc:  # the next packet goes on
            self._trouble.note(f"reading packet {payload[6]} for the lap", exc)

    def feed_board(self, payload: bytes, now: float) -> None:
        try:
            self.board.feed(payload, now)
        except Exception as exc:
            self._trouble.note(f"reading packet {payload[6]} for the race", exc)


class _CatchUp:
    """A thread that builds the state of a drive again, from its start (design 5.1)."""

    def __init__(self, paths: Paths, drive: Drive, until: int | None) -> None:
        self.drive = drive
        self.waiting: deque[tuple[bytes, float]] = deque()
        """Packets that arrived since the frame ``until``."""
        self.done = False
        """The thread doesn't touch anything any more."""
        self.usable = False
        self.so_far = SoFar(paths, drive.uid, drive, until, stop := threading.Event())
        self._stop = stop
        self._thread = threading.Thread(target=self._run, name="live-so-far", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            reached = self.so_far.run()
            self.drive.read_again = not reached
            self.usable = self.drive.can_show and not self._stop.is_set()
            while len(self.waiting) > 10 and not self._stop.is_set():
                self.drive.feed(*self.waiting.popleft())
        except Exception:  # whatever is wrong with the recording, the live values go on
            self.usable = False
            log.exception("the drive so far couldn't be read")
        finally:
            self.done = True


@dataclass(frozen=True)
class _Watched:
    recorder_open: bool = False
    since: float | None = None
    recording: int | None = None
    """The drive that the recorder has a file for."""
    service_runs: bool = False
    assetto_corsa: bool = False
    """Whether that is one in Assetto Corsa."""


class Hub:
    def __init__(
        self,
        paths: Paths,
        *,
        port: int | None = None,
        load_earlier: Callable[..., Earlier] = earlier_drives.load,
        load_circuit: LoadCircuit = ac_files.load,
    ) -> None:
        config = load(paths.data_dir)
        self.port = config.page_port if port is None else port
        self._paths = paths
        self._tyre_windows = config.tyre_windows
        self._load_earlier = load_earlier
        self._stopping = threading.Event()
        self._switch_s: float | None = None
        self._threads: list[threading.Thread] = []
        self._trouble = _Trouble()

        self._sock: socket.socket | None = None
        self._bind_at = -math.inf
        self._watched = _Watched()
        self._service_seen = 0.0

        self._shown: Drive | AcShown | None = None
        """What the pages are told. The next ones are those of F1 23, also if it isn't shown."""
        self._ac = AcDrives(paths, self._trouble, load_circuit)
        self._drive: Drive | None = None
        """The newest one that can be shown."""
        self._next: Drive | None = None
        """Another one that can't be shown yet. The game also sends lone packets of drives that
        never come, and they must not take away what is shown."""
        self._catch_up: _CatchUp | None = None
        self._catch_up_at = -math.inf
        self._until: int | None = None
        self._offline_tried: set[int] = set()
        self._found: deque[tuple[tuple, Earlier]] = deque()
        self._strangers = 0
        self._stranger_at = -math.inf
        self.received = 0

        self._started_at = time.monotonic()
        self._turn_at = 0.0
        self._state: tuple | None = None
        self._state_at = -math.inf
        self._due = dict.fromkeys(RATES, 0.0)
        self._told: dict[str, object] = {}
        """Kind -> what the last message was made from."""
        self._engine_c: float | None = None
        self._seq = 0
        self._newest: dict[str, tuple[int, bytes]] = {}
        """Never changed, only replaced: the event loop reads it at any moment."""
        self._pages: tuple[tuple[asyncio.AbstractEventLoop, asyncio.Event], ...] = ()
        self._ended = False

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._started_at = time.monotonic()
        self._switch_s = sys.getswitchinterval()
        sys.setswitchinterval(SWITCH_S)
        for name, target in (("live-receive", self._receive), ("live-watch", self._watch)):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def end_pages(self) -> None:
        """End every stream. The server waits for them before it ends."""
        self._ended = True
        self._wake()

    def stop(self) -> None:
        self.end_pages()
        self._stopping.set()
        for thread in self._threads:
            thread.join(timeout=2)
        if self._switch_s is not None:
            sys.setswitchinterval(self._switch_s)

    # ------------------------------------------------------------------ pages

    async def stream(self) -> AsyncIterator[bytes]:
        """Everything there is, then what changes, as server-sent events."""
        wake = asyncio.Event()
        page = (asyncio.get_running_loop(), wake)
        self._pages = (*self._pages, page)
        sent: dict[str, int] = {}
        try:
            yield b"retry: 2000\n\n"
            while not self._ended:
                wake.clear()
                chunks = []
                for kind, (seq, message) in self._newest.items():
                    if sent.get(kind) != seq:
                        sent[kind] = seq
                        chunks.append(message)
                if chunks:
                    yield b"".join(chunks)  # waits for a slow page, and only for itself
                    continue
                await wake.wait()
        finally:
            self._pages = tuple(p for p in self._pages if p is not page)

    def _wake(self) -> None:
        for loop, wake in self._pages:
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:
                pass  # the library is ending

    # ------------------------------------------------------------------ the status files

    def _watch(self) -> None:
        while not self._stopping.is_set():
            try:
                self._look()
            except Exception as exc:
                self._trouble.note("reading the status files", exc)
            self._stopping.wait(WATCH_S)

    def _look(self) -> None:
        status = recorder_status(self._paths.status_path)
        is_open = status["state"] in (STATE_LISTENING, STATE_RECORDING)
        session = (status.get("session") or {}) if is_open else {}
        uid = session.get("uid")

        path = self._paths.data_dir / STATUS_FILE
        try:
            self._service_seen = float(json.loads(path.read_text(encoding="utf-8"))["updated_at"])
        except (OSError, ValueError, TypeError, KeyError):
            # Windows refuses to read a file while it is replaced: then the last time counts.
            if is_gone(path):
                self._service_seen = 0.0
        self._watched = _Watched(
            is_open, status.get("since"), int(uid) if uid else None,
            time.time() - self._service_seen <= SERVICE_GONE_S,
            session.get("game") == GAME_ASSETTO_CORSA,
        )

    # ------------------------------------------------------------------ receiving

    def _bind(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if sys.platform == "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21)
            sock.bind(("127.0.0.1", self.port))
            sock.settimeout(TURN_S)
        except (OSError, OverflowError) as exc:
            sock.close()
            if self._bind_at == -math.inf:
                log.warning("the live page can't listen on port %d: %s", self.port, exc)
            return
        self._sock = sock

    def _receive(self) -> None:
        try:
            self._look()  # before the first message
        except Exception as exc:
            self._trouble.note("reading the status files", exc)
        while not self._stopping.is_set():
            now = time.monotonic()
            if self._sock is None and now - self._bind_at >= BIND_AGAIN_S:
                self._bind()
                self._bind_at = now
            payload = self._receive_one()
            now = time.monotonic()
            closes_frame = False
            if payload:
                try:
                    closes_frame = self._on_packet(payload, now)
                except Exception as exc:
                    self._trouble.note("taking a packet", exc)
            if closes_frame or payload is None or now - self._turn_at >= TURN_S:
                self._turn_at = now
                try:
                    self._turn(now)
                except Exception as exc:
                    self._trouble.note("the live page", exc)
        if self._catch_up is not None:
            self._catch_up.cancel()
        self._ac.cancel()
        if self._sock is not None:
            self._sock.close()

    def _receive_one(self) -> bytes | None:
        if self._sock is None:
            self._stopping.wait(TURN_S)
            return None
        try:
            return self._sock.recv(RECV_BUFFER)
        except TimeoutError:
            return None
        except OSError:
            self._stopping.wait(TURN_S)  # so that a broken socket can't take the processor
            return None

    def _on_packet(self, payload: bytes, now: float) -> bool:
        """True if it is the last of its frame that the ``fast`` message needs."""
        key = peek_dispatch(payload)
        codec = default_registry.get(key) if key else None
        if key and key[0] == AC_FORMAT:
            return self._on_ac_record(payload, key, codec, now)
        if codec is None or len(payload) != codec.wire_size:
            if key and key[0] not in default_registry.known_formats():
                self._strangers += 1
                self._stranger_at = now
            return False
        h = decode_header(payload)
        if h.session_uid == 0:
            return False  # the game's menus
        self._strangers = 0
        self.received += 1

        drive = self._drive
        if drive is None or h.session_uid != drive.uid:
            drive = self._next
            if drive is None or h.session_uid != drive.uid:
                if self._drive is None or self._catches_up() != self._drive.uid:
                    self._drop_catch_up()
                drive = self._next = self._new_drive(h.session_uid, now)
        in_frame = h.has_frame_counter and math.isfinite(h.session_time)
        if in_frame:
            self._see_holes(drive, h, now)
        if self._catches_up() == drive.uid:
            self._keep(self._catch_up, payload, h.overall_frame_identifier, now)
        drive.feed(payload, now)
        if h.packet_id != EVENT:
            drive.heard_at = now  # buttons are also sent while the game is paused
        if drive is self._next and drive.can_show:
            self._show(drive)
        return h.packet_id == TELEMETRY

    def _on_ac_record(self, payload: bytes, key: tuple[int, int, int], codec: Any,
                      now: float) -> bool:
        """True for a copy, which holds everything."""
        # A file has no fixed size. Of a newer recorder there may be other records too.
        if codec is None or (key[1] != AC_FILE and len(payload) != codec.wire_size):
            if codec is None and key[1] == AC_COPY:  # an unknown version of the game's memory
                self._strangers += 1
                self._stranger_at = now
            return False
        self._strangers = 0
        self.received += 1
        return self._ac.take(payload, now)

    def _new_drive(self, uid: int, now: float) -> Drive:
        engine = LiveEngine(make_provider(self._paths), self._tyre_windows,
                            lookup_in_background=True)
        return Drive(uid, engine, self._trouble, now)

    def _show(self, drive: Drive) -> None:
        self._drive = drive
        if self._next is not None and self._next.uid == drive.uid:
            self._next = None
        if self._catches_up() != drive.uid:
            self._drop_catch_up()

    def _choose(self, now: float) -> None:
        """What is shown: the game that is driven (feature 013, D4)."""
        shown = self._shown
        drives = [drive for drive in (self._drive, self._ac.drive) if drive is not None]
        newest = next((d for d in drives if shown is not None and d.game == shown.game), None)
        newest = driven_instead(newest, drives, now) or newest or next(iter(drives), None)
        if newest is not shown:
            self._shown = newest
            self._told.clear()
            self._engine_c = None
            self._due = dict.fromkeys(RATES, 0.0)

    # ------------------------------------------------------------------ the drive so far

    def _see_holes(self, drive: Drive, h: Any, now: float) -> None:
        """Read the recording if something of the drive wasn't received."""
        t = drive.board.t
        if t is None:
            missing = h.session_time > JOINED_S
        else:
            missing = drive.read_again or h.session_time - t > HOLE_S
        if not missing:
            return
        if t is not None and now - self._catch_up_at < AGAIN_S:
            drive.read_again = True  # later
        else:
            drive.read_again = False
            self._drop_catch_up()
            self._catch_up_at = now
            self._until = h.overall_frame_identifier + 1  # the next one is whole
            self._catch_up = _CatchUp(self._paths, self._new_drive(drive.uid, now), self._until)

    def _keep(self, catch_up: _CatchUp, payload: bytes, frame: int, now: float) -> None:
        if self._until is None:
            return  # read without a drive to join
        if catch_up.waiting or frame >= self._until:
            catch_up.waiting.append((payload, now))
            if len(catch_up.waiting) > MAX_WAITING:
                self._drop_catch_up()
                for drive in filter(None, (self._drive, self._next)):
                    drive.incomplete = True

    def _catches_up(self) -> int | None:
        return None if self._catch_up is None else self._catch_up.drive.uid

    def _drop_catch_up(self) -> None:
        if self._catch_up is not None:
            self._catch_up.cancel()
            self._catch_up = None

    def _join(self, now: float) -> None:
        """Put the state that was read in place of the one that began on the way."""
        done = self._catch_up
        if done is None or not done.done:
            return
        self._catch_up = None
        read, shown = done.drive, self._drive
        if self._until is None:
            self._join_offline(done)
            return
        if shown is None or shown.uid != read.uid:
            shown = self._next
        if shown is None or shown.uid != read.uid:
            return
        if not done.usable:
            shown.incomplete = True
            return
        first_t = decode_header(done.waiting[0][0]).session_time if done.waiting else None
        gap = done.so_far.missing_s(first_t)
        read.incomplete = shown.incomplete or (read.read_again and gap > HOLE_S)
        # Try once more only if the game stopped sending meanwhile: the recorder then keeps
        # the last second to itself until it goes on.
        read.read_again = read.read_again and now - shown.heard_at > SILENT_S
        while done.waiting:
            read.feed(*done.waiting.popleft())
        read.heard_at = shown.heard_at
        read.over, read.closed = shown.over, shown.closed
        read.earlier, read.earlier_for = shown.earlier, shown.earlier_for
        self._show(read)

    def _read_offline(self, now: float) -> None:
        """The page was opened in a pause: nothing arrives, but the recorder has a drive."""
        uid = self._watched.recording
        if self._watched.assetto_corsa:
            if uid is not None and now - self._started_at >= SILENT_S:
                self._ac.read_offline(uid, now)
            return
        if (uid is None or uid in self._offline_tried or self._drive or self._next
                or self._catch_up or now - self._started_at < SILENT_S):
            return
        self._offline_tried.add(uid)
        self._until = None
        self._catch_up = _CatchUp(self._paths, self._new_drive(uid, now), None)

    def _join_offline(self, done: _CatchUp) -> None:
        drive = done.drive
        if not done.usable or drive.over or self._drive or self._next:
            return
        drive.read_again = True  # its end is still with the recorder
        since = self._watched.since
        if since is not None:
            ago = max(0.0, time.time() - since - done.so_far.last_at)
            drive.heard_at = time.monotonic() - ago
        self._show(drive)

    # ------------------------------------------------------------------ earlier drives

    def _ask_earlier(self, drive: Drive) -> None:
        s = drive.board.session
        key = (s.track_id, s.formula, s.session_type, str(drive.uid))
        if key == drive.earlier_for:
            return
        drive.earlier_for, drive.earlier, self._engine_c = key, None, None

        def read() -> None:
            try:
                found = self._load_earlier(self._paths, *key)
            except Exception as exc:
                self._trouble.note("reading earlier drives", exc)
                found = Earlier()
            self._found.append((key, found))

        threading.Thread(target=read, name="live-earlier", daemon=True).start()

    def _earlier(self, drive: Drive) -> Earlier | None:
        """With the engine temperature of this drive, if there is none from another one."""
        if self._engine_c is None:
            return drive.earlier
        return replace(drive.earlier, engine_c=self._engine_c, engine_from="this drive")

    # ------------------------------------------------------------------ telling

    def _turn(self, now: float) -> None:
        self._join(now)
        self._ac.turn(now)
        self._choose(now)
        if self._shown is None:
            self._read_offline(now)
        new: dict[str, bytes] = {}
        state, silent_s = self._judge(now)
        if state != self._state or now - self._state_at >= STATE_S:
            self._state, self._state_at = state, now
            name, reading, problem = state
            self._make(new, "state", lambda: {
                "state": name, "silent_s": silent_s, "reading": reading, "problem": problem,
                "port": self.port if problem == "port" else None,
            })
        fresh = not self._told
        drive = self._shown
        if isinstance(drive, AcShown):
            self._tell_ac(new, drive, now)
        elif drive is not None:
            self._tell_drive(new, drive, now)
        if not new:
            return
        newest = {} if fresh else dict(self._newest)
        if "state" in self._newest:
            newest.setdefault("state", self._newest["state"])
        for kind, message in new.items():
            self._seq += 1
            newest[kind] = (
                self._seq,
                b"event: %s\nid: %d\ndata: %s\n\n" % (kind.encode(), self._seq, message),
            )
        self._newest = {kind: newest[kind] for kind in ORDER if kind in newest}
        self._wake()

    def _tell_drive(self, new: dict[str, bytes], drive: Drive, now: float) -> None:
        engine, board, told = drive.engine, drive.board, self._told
        self._ask_earlier(drive)
        while self._found:
            key, found = self._found.popleft()
            if key == drive.earlier_for:
                drive.earlier = found

        if told.get("laps") != board.lap_changes:
            told["laps"] = board.lap_changes
            self._make(new, "laps", lambda: messages.laps(board))
            self._engine_c = None
        if (drive.earlier is not None and drive.earlier.engine_c is None
                and told.get("engine") != (board.lap_changes, drive.earlier)):
            told["engine"] = board.lap_changes, drive.earlier
            self._engine_c = board.usual_engine_c()
        earlier = self._earlier(drive)
        if told.get("drive") != (about := (board.drive_changes, earlier)):
            told["drive"] = about
            self._make(new, "drive", lambda: messages.drive(engine, board, earlier))
        if told.get("log") != board.log_changes:
            told["log"] = board.log_changes
            self._make(new, "log", lambda: messages.log(board))
        self._tell_often(new, drive, now, {
            "fast": lambda: messages.fast(engine, board, now),
            "car": lambda: messages.car(engine, board),
            "race": lambda: messages.race(engine, board, now, earlier),
        })

    def _tell_ac(self, new: dict[str, bytes], drive: AcShown, now: float) -> None:
        drive.coach.turn()
        for kind, state in (("laps", ac_messages.laps_state), ("drive", ac_messages.about),
                            ("coach", ac_messages.coach_state)):
            if self._told.get(kind) != (of := state(drive)):
                self._told[kind] = of
                self._make(new, kind, lambda kind=kind: getattr(ac_messages, kind)(drive))
        self._tell_often(new, drive, now, {
            "fast": lambda: ac_messages.fast(drive),
            "car": lambda: ac_messages.car(drive),
            "race": lambda: ac_messages.race(drive),
        })

    def _tell_often(self, new: dict[str, bytes], drive: Drive | AcShown, now: float,
                    kinds: dict[str, Callable[[], Any]]) -> None:
        told = self._told
        for kind, make in kinds.items():
            # In silence there is nothing new to say.
            if told.get(kind) != drive.packets and now >= self._due[kind]:
                told[kind] = drive.packets
                self._due[kind] = now + RATES[kind]
                self._make(new, kind, make)

    def _make(self, new: dict[str, bytes], kind: str, make: Callable[[], Any]) -> None:
        try:
            new[kind] = to_json(make())
        except Exception as exc:
            self._trouble.note(f"making the message {kind}", exc)

    def _judge(self, now: float) -> tuple[tuple[str, bool, str | None], float | None]:
        """(state, reading, problem), and for how long there is silence (design 5.1 and 6)."""
        watched, drive = self._watched, self._shown
        reading = (self._catch_up is not None and not isinstance(drive, AcShown)) or (
            self._ac.reading and not isinstance(drive, Drive))
        no_service = watched.recorder_open and not watched.service_runs and (
            watched.since is None or time.time() - watched.since > SERVICE_STARTS_S)
        silent = drive is None or not drive.driving(now)
        if silent:
            if self._strangers >= STRANGERS and now - self._stranger_at <= SILENT_S:
                return ("waiting", reading, "unsupported"), None
        if drive is None:
            if self._sock is None:
                return ("no_recorder", reading, "port"), None
            if not watched.recorder_open:
                return ("no_recorder", reading, None), None
            return ("waiting", reading, "live_service" if no_service else None), None

        problem = "incomplete" if drive.incomplete else None
        if silent and not watched.recorder_open and not drive.over:
            drive.over = drive.closed = True
        if drive.over:
            return ("ended", reading, "recorder" if drive.closed else problem), None
        if silent:
            return (
                ("silent", reading, "live_service" if no_service else problem),
                round(drive.quiet_s(now), 1),
            )
        if now - self._trouble.last_at <= FAILED_S:
            problem = "error"
        return ("live", reading, problem), None


def to_json(message: Any) -> bytes:
    try:
        text = json.dumps(message, separators=(",", ":"), allow_nan=False)
    except ValueError:  # the game sent a number that isn't one: "not known"
        text = json.dumps(_clean(message), separators=(",", ":"), allow_nan=False)
    return text.encode()


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value
