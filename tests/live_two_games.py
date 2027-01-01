"""Two made-up games for the tests of the choice between them (spec 013, design 5.3).

F1 23 is the real engine with made-up packets. ``MadeUpAc`` stands in for the engine of Assetto
Corsa: it only knows whether the car is driven, and all its frames have values that no frame of
``live_packets`` has. So a frame says by itself which game it is from.
"""

from __future__ import annotations

from rdc.live.engine import LiveEngine
from rdc.live.frames import (
    TYPE_CAR,
    TYPE_FAST,
    TYPE_SESSION,
    CarFrame,
    FastFrame,
    SessionFrame,
    StreamDecoder,
    WheelData,
)
from rdc.live.service import FrameScheduler
from rdc.live.switch import F1_FORMAT, GameSwitch
from rdc.wire.ac import CopyCodec, Graphics, Physics, Static
from rdc.wire.ac.copy import SIZES
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_PAUSE
from rdc.wire.header import AC_COPY, AC_FORMAT, AC_STATE, decode_header, pack_ac_header
from tests import live_packets as make

AC_SPEED, AC_FUEL, AC_CIRCUIT = 111, 1.11, "Mugello"
F1_SPEED, F1_TRACK = 200, 3  # as in live_packets
AC_STEP_S, F1_STEP_S, TICK_S = 0.016, 0.05, 0.05


class MadeUpAc:
    game = 1

    def __init__(self) -> None:
        self.session_changed = True
        self.uid: int | None = None
        self.heard_at = self.driven_at = -1e9

    def feed(self, payload: bytes, now: float) -> bool:
        head = decode_header(payload)
        assert head.packet_format == AC_FORMAT, "a record of another game"
        self.heard_at = now
        if head.session_uid != self.uid:
            self.uid, self.session_changed = head.session_uid, True
        if head.packet_id != AC_COPY:
            return False
        if CopyCodec.decode(payload).graphics.status != STATUS_LIVE:
            return False
        self.driven_at = now
        return True

    def active(self, now: float) -> bool:
        return now - self.heard_at <= 2

    def driving(self, now: float) -> bool:
        return now - self.driven_at <= 2

    def fast_frame(self, now: float) -> FastFrame:
        on = self.active(now)
        return FastFrame(
            session_active=on,
            drs_open=False,
            drs_available=False,
            pit_limiter=False,
            in_pit=False,
            lap_counts=False,
            delta_valid=False,
            data_age_ms=round(1000 * (now - self.driven_at)) if on else None,
            gear=None,
            speed_kph=AC_SPEED if on else None,
            rpm=None,
            rev_pct=None,
            rev_leds=None,
            position=None,
            lap=None,
            total_laps=None,
            lap_time_ms=None,
            delta_ms=None,
            predicted_ms=None,
            reference=0,
            lap_distance_m=None,
            sector=None,
        )

    def car_frame(self, now: float) -> CarFrame:
        return CarFrame(
            session_active=self.active(now),
            race=False,
            wheels=(WheelData(None, None, None, None, None, None),) * 4,
            fuel_laps=AC_FUEL,
            fuel_kg=None,
            battery_pct=None,
            ers_mode=None,
            gap_ahead_ms=None,
            gap_ahead_trend=0,
            gap_behind_ms=None,
            gap_behind_trend=0,
            tyre_compound=None,
            tyre_age_laps=None,
        )

    def session_frame(self, now: float) -> SessionFrame:
        self.session_changed = False
        on = self.active(now)
        return SessionFrame(on, None, 10 if on else None, AC_CIRCUIT if on else "")


def ac_state(uid: int = 1) -> bytes:
    return pack_ac_header(AC_STATE, uid, 0.0, 0) + bytes(Static())


def ac_copy(number: int, status: int = STATUS_LIVE, uid: int = 1) -> bytes:
    physics, graphics = bytes(Physics()), bytes(Graphics(status=status))
    sizes = SIZES.pack(len(physics), len(graphics))
    return pack_ac_header(AC_COPY, uid, number * AC_STEP_S, number) + sizes + physics + graphics


class TwoGames:
    """Both games and the wheel. Time goes on only in ``run``."""

    def __init__(self, *, ac: bool = True) -> None:
        engines = {F1_FORMAT: LiveEngine()} | ({AC_FORMAT: MadeUpAc()} if ac else {})
        self.switch = GameSwitch(engines)
        self.now = 100.0
        self.frames: list[tuple[float, int, object]] = []
        self._decoder = StreamDecoder()
        self.scheduler = FrameScheduler(self.switch, self._sent)
        self._heard_at = self._f1_at = self._ac_at = self.now
        self._ac_status: int | None = None
        self._number = 0
        self.ac_uid = 1

    def _sent(self, data: bytes) -> None:
        self.frames.extend((self.now, kind, frame) for kind, _, frame in self._decoder.feed(data))

    def _send(self, *payloads: bytes) -> None:
        for payload in payloads:
            self.scheduler.on_packet(payload, self.now)
        self._heard_at = self.now

    def run(self, seconds: float, *, f1: bool = False, ac: int | None = None) -> list:
        """``f1``: it is driven; in a pause it sends nothing. ``ac``: its status, ``None`` if it
        doesn't run. Returns the frames of this time."""
        before = len(self.frames)
        end = self.now + seconds
        self._f1_at = self._ac_at = self.now
        while self.now < end:
            self.now = round(self.now + 0.002, 3)
            if f1 and self.now >= self._f1_at:
                self._f1_at += F1_STEP_S
                t = self.now
                self._send(
                    make.status(t, {0: (16, 1)}),
                    make.session(t),
                    make.lap_data(t, {0: {"lap": 1, "metre": 10.0}}),
                    make.telemetry(t),
                )
            if ac is not None and self.now >= self._ac_at:
                self._ac_at += 1.0 if ac == STATUS_PAUSE else AC_STEP_S
                if self._ac_status is None:
                    self._send(ac_state(self.ac_uid))
                self._number += ac == STATUS_LIVE
                self._send(ac_copy(self._number, ac, self.ac_uid))
            if self.now - self._heard_at >= TICK_S:  # as the live service, when nothing comes
                self.scheduler.tick(self.now)
                self._heard_at = self.now
            self._ac_status = ac
        return self.frames[before:]


def game_of(kind: int, frame: object) -> int | None:
    """0 or 1, or ``None`` without an active session. Fails for values of two games."""
    if not frame.session_active:
        if kind == TYPE_FAST:
            assert frame.speed_kph is None
        elif kind == TYPE_SESSION:
            assert (frame.track_id, frame.session_type, frame.track_name) == (None, None, "")
        return None
    if kind == TYPE_SESSION:
        seen = (frame.track_id, frame.track_name == AC_CIRCUIT)
        return {(F1_TRACK, False): 0, (None, True): 1}[seen]
    if kind == TYPE_CAR:
        seen = (frame.fuel_laps, frame.tyre_compound)
        return {(0, 0): 0, (AC_FUEL, None): 1}[seen]
    return {F1_SPEED: 0, AC_SPEED: 1}[frame.speed_kph]


def check_rules(frames: list[tuple[float, int, object]]) -> list[int]:
    """The rules for the PC in wheel-interface.md, section 6. Returns the games in their order."""
    games: list[int] = []
    since: set[int] = set()  # the kinds of frames without a session since the last active one
    for _, kind, frame in frames:
        game = game_of(kind, frame)
        if game is None:
            since.add(kind)
            continue
        if not games or game != games[-1]:
            if games:
                assert {TYPE_FAST, TYPE_SESSION} <= since, "nothing between two games"
            games.append(game)
            since.add(-1)
        if since and game:
            assert kind == TYPE_SESSION, "a drive of this game begins with SESSION"
        since.clear()
    return games
