"""The live service: game packets in, wheel frames out (feature 004).

``FrameScheduler`` decides *when* each frame is sent (research R6):

* FAST on every player telemetry packet during a session (the game's own rate, 60/s at
  the owner's setting), and 5/s with "no session" when nothing is running;
* CAR 5/s during a session;
* SESSION when the session or circuit changes, and every 2 s.

Two rules are only for the games after F1 23 (feature 013), whose frames stay as they are:
SESSION, which names the game, goes out before the first active FAST of a drive; and in a pause
FAST goes on 5/s, so that the wheel sees the age of the values grow. Which game is shown is
decided in ``live.switch``.

It is driven only by the ``now`` it is given, so the live service (wall clock) and replay
(the recording's timestamps) share it exactly (SC-006).

``LiveService`` binds the loopback port the recorder forwards to, feeds the scheduler and
writes ``live-status.json`` for the launcher once a second. After the wheel has been served,
it passes each packet on to the library, for the live page (feature 010, design 4.1).
"""

from __future__ import annotations

import json
import logging
import os
import socket
import time
from collections.abc import Callable
from pathlib import Path

from rdc.config import Paths
from rdc.live.config import STATUS_FILE, WheelConfig
from rdc.live.engine import LiveEngine
from rdc.live.frames import TYPE_CAR, TYPE_FAST, TYPE_SESSION, encode
from rdc.live.switch import Engine, GameSwitch, all_games

log = logging.getLogger("rdc.live.service")

IDLE_FAST_S = 0.2
CAR_S = 0.2
SESSION_S = 2.0
STATUS_S = 1.0
#: The files of Assetto Corsa are longer than any packet of F1 23.
RECV_BUFFER = 65536

Sink = Callable[[bytes], object]


class FrameScheduler:
    def __init__(self, engine: Engine, sink: Sink) -> None:
        self.engine = engine
        self.sink = sink
        self._seq = {TYPE_FAST: 0, TYPE_CAR: 0, TYPE_SESSION: 0}
        self._last = {TYPE_FAST: -1e9, TYPE_CAR: -1e9, TYPE_SESSION: -1e9}
        self.sent = {TYPE_FAST: 0, TYPE_CAR: 0, TYPE_SESSION: 0}
        self._was_active = False

    def _emit(self, type_: int, frame: object, now: float) -> None:
        data = encode(frame, self._seq[type_])
        self._seq[type_] = (self._seq[type_] + 1) & 0xFFFF
        self._last[type_] = now
        self.sent[type_] += 1
        self.sink(data)

    def on_packet(self, payload: bytes, now: float) -> None:
        if self.engine.feed(payload, now) and self._look(now):
            self._emit(TYPE_FAST, self.engine.fast_frame(now), now)
        self.tick(now)

    def _look(self, now: float) -> bool:
        """Whether a drive runs. Of a game after F1 23, the wheel is told first which one."""
        e = self.engine
        active = e.active(now)
        if active != self._was_active:
            self._was_active = active
            e.session_changed = True
        if active and e.game and e.session_changed:
            self._emit(TYPE_SESSION, e.session_frame(now), now)
        return active

    def tick(self, now: float) -> None:
        e = self.engine
        active = self._look(now)
        if (not active or e.game) and now - self._last[TYPE_FAST] >= IDLE_FAST_S:
            self._emit(TYPE_FAST, e.fast_frame(now), now)
        if active and now - self._last[TYPE_CAR] >= CAR_S:
            self._emit(TYPE_CAR, e.car_frame(now), now)
        if e.session_changed or now - self._last[TYPE_SESSION] >= SESSION_S:
            self._emit(TYPE_SESSION, e.session_frame(now), now)


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        log.debug("could not write %s", path, exc_info=True)


class PassOn:
    """Sends each packet on to the library. It never waits, and no failure gets out: the wheel
    comes first (Q3, Q5). Nobody has to listen."""

    def __init__(self, port: int, own_port: int) -> None:
        self.sent = 0
        self.errors = 0
        self._sock: socket.socket | None = None
        if not port or port == own_port:  # to itself, each packet would go round for ever
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setblocking(False)
            self._sock = sock
        except OSError:
            log.warning("packets can't be passed on to the live page", exc_info=True)
        self._to = ("127.0.0.1", port)

    def __call__(self, payload: bytes) -> None:
        if self._sock is None:
            return
        try:
            self._sock.sendto(payload, self._to)
            self.sent += 1
        except Exception:  # not only OSError: a port above 65535 is an OverflowError
            self.errors += 1

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()


class LiveService:
    def __init__(
        self, data_dir: Path, config: WheelConfig, engine: LiveEngine | GameSwitch, link
    ) -> None:
        self.status_path = Path(data_dir) / STATUS_FILE
        self.config = config
        self.engine = all_games(engine, Paths(Path(data_dir)), lookup_in_background=True)
        self.link = link
        self.scheduler = FrameScheduler(self.engine, link.send)
        self.pass_on = PassOn(config.page_port, config.listen_port)
        self.packets = 0
        self._stopping = False

    def stop(self) -> None:
        self._stopping = True

    def status(self, now: float) -> dict:
        active = self.engine.active(now)
        e = self.engine.shown
        # What an engine doesn't have isn't known: this must never end the service.
        ref = getattr(e, "reference", None) or getattr(e, "session_best", None)
        session = getattr(e, "session", None)
        return {
            "pid": os.getpid(),
            "updated_at": time.time(),
            "listen_port": self.config.listen_port,
            "packets": self.packets,
            "session_active": active,
            "track": session.track_name if active and session else None,
            "reference": ref.label if ref else None,
            "frames": {"fast": self.scheduler.sent[TYPE_FAST], "car": self.scheduler.sent[TYPE_CAR],
                       "session": self.scheduler.sent[TYPE_SESSION]},
            "wheel": self.link.status(),
            "page": {"port": self.config.page_port, "sent": self.pass_on.sent,
                     "errors": self.pass_on.errors},
        }

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock.bind(("127.0.0.1", self.config.listen_port))
        sock.settimeout(0.05)
        self.link.start()
        log.info("live service listening on 127.0.0.1:%d", self.config.listen_port)
        last_status = 0.0
        try:
            while not self._stopping:
                try:
                    payload = sock.recv(RECV_BUFFER)
                except TimeoutError:
                    payload = None
                except OSError:
                    payload = None  # e.g. WSAECONNRESET; nothing to do but carry on
                now = time.monotonic()
                if payload:
                    self.packets += 1
                    try:
                        self.scheduler.on_packet(payload, now)
                    except Exception:
                        # One bad packet must not stop the wheel.
                        log.exception("failed to process a packet")
                    self.pass_on(payload)
                else:
                    self.scheduler.tick(now)
                if now - last_status >= STATUS_S:
                    last_status = now
                    write_json_atomic(self.status_path, self.status(now))
        finally:
            sock.close()
            self.pass_on.close()
            self.link.stop()
            try:
                self.status_path.unlink(missing_ok=True)
            except OSError:
                pass
