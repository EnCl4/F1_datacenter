"""The race around the driver: every car's place, gap, laps, tyres and stops (feature 010).

``LiveEngine`` keeps the driver's own car; the ``Board`` keeps what needs a memory of the
drive. Like the engine it is fed raw datagrams, has no network and no clock of its own: its
time is the game's session time, so a flashback is simply time that goes back.

Where the library already has a rule, the board runs that rule instead of a second one: the
driver's laps come from ingest's ``Sessionizer`` and ``build_laps``, so a lap has the same
times, and counts for the same reasons, as after the drive (R7.3, R7.4).

A value that isn't known is None. It is never guessed.
"""

from __future__ import annotations

import math
import struct
from bisect import bisect_left, bisect_right
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise
from statistics import median

import numpy as np

from f1dc.capture.rawlog import Record
from f1dc.ingest.laps import build_laps
from f1dc.ingest.sessionizer import SAFETY_CAR_OUT, Sessionizer
from f1dc.ingest.traces import GAP_THRESHOLD_M, REWIND_THRESHOLD_M
from f1dc.ingest.validity import evaluate
from f1dc.models import Lap
from f1dc.wire.f1_2023.car_damage import CarDamageCodec
from f1dc.wire.f1_2023.car_status import CarStatusCodec
from f1dc.wire.f1_2023.car_telemetry import CarTelemetryCodec
from f1dc.wire.f1_2023.enums import RACE
from f1dc.wire.f1_2023.event import EventCodec
from f1dc.wire.f1_2023.lap_data import LapData, LapDataCodec
from f1dc.wire.f1_2023.motion import MotionCodec
from f1dc.wire.f1_2023.participants import ParticipantsCodec
from f1dc.wire.f1_2023.session import (
    ForecastSample,
    SessionCodec,
    SessionData,
    decode_forecast,
    decode_marshal_zones,
)
from f1dc.wire.f1_2023.session_history import SessionHistoryCodec
from f1dc.wire.f1_2023.tyre_sets import TyreSetsCodec, TyreSetsData
from f1dc.wire.header import HEADER_SIZE, MAX_CARS, decode_header

#: Cars are looked at 20 times per second: every third packet at 60 per second. As all looks, at
#: fixed moments of the game's clock, so that it doesn't matter when the board began.
SAMPLE_S = 0.05
#: Tyres of the other cars.
TYRES_S = 0.5
KEEP_LAPS = 3
LINE_EVERY_S = 3.0
LINE_SAMPLES = 61  # 3 minutes
PACE_LAPS = 4
#: A lap this much slower than the best of them had a stop, a mistake or a safety car in it.
PACE_SLOWER_MS = 4_000
NORMAL_LAPS = 3
#: Laps that count before the usual engine temperature comes from this drive.
ENGINE_LAPS = 3
#: The engine's temperature in the telemetry of one car.
ENGINE_C = struct.Struct("<38xH")
#: Overtakes of cars at most this many places from the driver are "near" (R3.10).
NEAR_PLACES = 2
SHAPE_STEP_M = 8
#: A lap whose clock is above this when it is first seen was joined on the way.
JOINED_MS = 2_000

ACTIVE, FINISHED = 2, 3
OUT = frozenset({4, 5, 6, 7})  # did not finish, disqualified, not classified, retired

#: Types of penalty. Measured in real races: 1 is a stop-and-go that is then served, 4 is
#: followed by its seconds, 5 comes with each track-limit warning, and 16 with every car that
#: retires. By the game's documentation 0 is a drive-through.
SECONDS_OR_PITS = frozenset({0, 1, 4})
WARNING, RETIRED = 5, 16

_PITS, _SAFETY_CAR = "pits", "safety_car"


def moment_of(t: float, every: float) -> int:
    """The first packet with another number is looked at. Rounded, so that packets sent just as
    often don't lie on the limit between two."""
    return round(t / every)


@dataclass
class Trace:
    """Where a car was when. Distance is the one since the start, and only grows."""

    at: list[float] = field(default_factory=list)
    metres: list[float] = field(default_factory=list)

    def add(self, t: float, distance: float) -> None:
        if self.metres and distance <= self.metres[-1]:
            return  # standing still, or a little backwards
        self.at.append(t)
        self.metres.append(distance)

    def clear(self) -> None:
        self.at.clear()
        self.metres.clear()

    def forget_before(self, distance: float) -> None:
        """In blocks, because removing from the start of a list costs its whole length."""
        if len(self.metres) > 400 and self.metres[200] < distance:
            del self.at[:200], self.metres[:200]

    def back_to(self, t: float) -> None:
        keep = bisect_right(self.at, t)
        del self.at[keep:], self.metres[keep:]

    def time_at(self, distance: float) -> float | None:
        return _between(self.metres, self.at, distance, self.metres)

    def distance_at(self, t: float) -> float | None:
        return _between(self.at, self.metres, t, self.metres)


def _between(xs: list[float], ys: list[float], x: float, metres: list[float]) -> float | None:
    """``y`` at ``x``. None outside, and inside a hole in the data."""
    i = bisect_left(xs, x)
    if i == len(xs):
        # Two cars don't stop at exactly the same metre of the finish line.
        return ys[-1] if xs is metres and xs and x - xs[-1] < 1.0 else None
    if xs[i] == x:
        return ys[i]
    if i == 0 or metres[i] - metres[i - 1] > GAP_THRESHOLD_M:
        return None
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1])


@dataclass
class Visit:
    """One time through the pits."""

    t: float
    lap: int
    """The lap in."""
    stops: int
    tyre: int | None
    age: int | None
    """Stops made and tyres fitted before it."""
    out: float | None = None
    """When the car was back on the circuit."""
    new_tyre: int | None = None
    """What was fitted. None: no new tyres, or not seen yet."""


class Car:
    def __init__(self) -> None:
        self.seen = False
        self.trace = Trace()
        self.t = 0.0
        """Time and distance of the newest sample. They stop at the finish line."""
        self.distance = 0.0
        self.pos = 0
        self.lap = 0
        self.metre = 0.0
        self.pit = 0
        self.stops = 0
        self.penalty_s = 0
        self.result = 0
        self.tyre: int | None = None
        self.age: int | None = None
        self.times: dict[int, int] = {}
        """Lap number -> time in ms, of finished laps."""
        self.valid: set[int] = set()
        self.what: dict[int, dict[str, float]] = {}
        """Lap number -> what happened in it, and when that was first seen."""
        self.whole_from = 0
        """The first lap that was seen from its start."""
        self.visits: list[Visit] = []

    @property
    def out(self) -> bool:
        return self.result in OUT

    def best_ms(self, only_valid: bool) -> int | None:
        times = (ms for n, ms in self.times.items() if not only_valid or n in self.valid)
        return min(times, default=None)

    def pace_ms(self) -> int | None:
        """Mean of the last laps, without those with a stop, a mistake or a safety car."""
        last = [self.times[n] for n in sorted(self.times)[-PACE_LAPS:]]
        if not last:
            return None
        usual = [ms for ms in last if ms <= min(last) + PACE_SLOWER_MS]
        return round(sum(usual) / len(usual))

    def in_pits_since(self, t: float) -> bool:
        return bool(self.visits) and (self.visits[-1].out is None or self.visits[-1].out >= t)

    def is_normal(self, n: int) -> bool:
        """A lap that counts, without a stop or a safety car. Only for races."""
        what = self.what.get(n, {})
        return n >= self.whole_from and evaluate(
            session_category=RACE, lap_number=n, lap_time_ms=self.times.get(n), valid=True,
            is_in_lap=False, is_out_lap=False, pit_status=int(_PITS in what),
            under_safety_car=_SAFETY_CAR in what,
        )[0]

    def stop_loss_ms(self, visit: Visit) -> int | None:
        """Lap in + lap out - 2 x the middle of the 3 normal laps before (design 5.3).

        Not known until the lap out is finished, behind a safety car, or without 3 normal
        laps since the last time in the pits.
        """
        into, out = visit.lap, visit.lap + 1
        if visit.new_tyre is None or into not in self.times or out not in self.times:
            return None
        if any(_SAFETY_CAR in self.what.get(n, {}) for n in (into, out)):
            return None
        others = [v.lap for v in self.visits if v is not visit]
        if out in others or into in others:
            return None
        since = max((n for n in others if n < into), default=0)
        normal = [self.times[n] for n in range(since + 1, into) if self.is_normal(n)]
        if len(normal) < NORMAL_LAPS:
            return None
        return self.times[into] + self.times[out] - 2 * round(median(normal[-NORMAL_LAPS:]))


@dataclass(frozen=True)
class Event:
    t: float
    kind: str
    """``overtake``, ``penalty``, ``warning``, ``fastest``, ``retired``, ``winner``, ``stop``,
    ``safety_car`` or ``lap``."""
    a: int | None = None
    b: int | None = None
    value: float | None = None


class Board:
    def __init__(self) -> None:
        self._reset(None)

    def _reset(self, session_uid: int | None) -> None:
        self.session_uid = session_uid
        self.me = 0
        self.t: float | None = None
        """Session time of the newest packet."""
        self.session: SessionData | None = None
        self.zones: tuple[tuple[float, int], ...] = ()
        self.forecast: tuple[ForecastSample, ...] = ()
        self.names: dict[int, tuple[str, int]] = {}
        """Car -> driver's name and race number."""
        self.cars = [Car() for _ in range(MAX_CARS)]
        self.sets: TyreSetsData | None = None
        self.shape: list[list[float]] | None = None
        """The circuit, a point every 8 m from the line on, once a full lap was driven."""
        self.events: list[Event] = []
        self._hottest: dict[int, int] = {}
        """Lap of the driver -> the highest temperature of the engine in it."""

        self.drive_changes = 0
        """These three go up when ``messages.drive``, ``laps`` or ``log`` has something new."""
        self.lap_changes = 0
        self.log_changes = 0

        self._rule = Sessionizer(datetime.min)  # the time of day isn't used
        self._sampled = self._tyres_seen = self._line_seen = -1
        self._lines: deque[tuple[float, list[float | None]]] = deque(maxlen=LINE_SAMPLES)
        self._motion: bytes | None = None
        self._road: list[tuple[float, float, float]] = []
        """Metre, x and z of the driver's lap, until the shape is known."""

    # ------------------------------------------------------------------ input

    def feed(self, payload: bytes, now: float) -> None:
        """Consume one datagram. ``now`` changes nothing: the board goes by the game's time."""
        if len(payload) < HEADER_SIZE:
            return
        h = decode_header(payload)
        size, handler = _HANDLERS.get(h.dispatch_key, (0, None))
        if handler is None or h.session_uid == 0 or len(payload) != size:
            return
        if h.session_uid != self.session_uid:
            self._reset(h.session_uid)
        # The packets at the end of a session have no time (see ``has_frame_counter``).
        if h.has_frame_counter and math.isfinite(h.session_time):
            if h.player_car_index != self.me:
                self.me = h.player_car_index
                self.drive_changes += 1
            if self.t is not None and h.session_time < self.t:
                self._back_to(h.session_time)
            self.t = h.session_time
        handler(self, payload, now)

    def _by_the_rule(self, payload: bytes, now: float) -> None:
        self._rule.feed((Record(now, payload),))

    def _on_motion(self, payload: bytes, now: float) -> None:
        self._motion = payload  # read when somebody asks

    def _on_session(self, payload: bytes, now: float) -> None:
        self._by_the_rule(payload, now)
        data = SessionCodec.decode(payload)
        old, self.session = self.session, data
        if old is None or (old.track_id, old.session_type) != (data.track_id, data.session_type):
            self.drive_changes += 1
        self.zones = decode_marshal_zones(payload)
        self.forecast = decode_forecast(payload)
        before = old.safety_car_status if old and old.safety_car_status in SAFETY_CAR_OUT else 0
        if self.safety_car_out != bool(before) or (before and before != data.safety_car_status):
            self._happened(
                "safety_car", value=data.safety_car_status if self.safety_car_out else 0)

    def _on_lap_data(self, payload: bytes, now: float) -> None:
        self._by_the_rule(payload, now)
        if self.t is None or (moment := moment_of(self.t, SAMPLE_S)) == self._sampled:
            return
        self._sampled = moment
        for i, car in enumerate(self.cars):
            lap = LapDataCodec.decode_car(payload, i)
            if lap.result_status >= ACTIVE:
                self._sample(i, car, lap)
        if self.shape is None:
            self._draw_road()
        if (moment := moment_of(self.t, LINE_EVERY_S)) != self._line_seen:
            self._line_seen = moment
            self._lines.append((self.t, [self.gap(i) for i in range(MAX_CARS)]))

    def _on_participants(self, payload: bytes, now: float) -> None:
        # The game counts only the cars that still drive, but keeps every car in its place.
        for i in range(MAX_CARS):
            if i >= ParticipantsCodec.num_active(payload) and not self.cars[i].seen:
                continue
            p = ParticipantsCodec.decode_car(payload, i)
            if not p.name and not p.race_number:
                continue  # an empty place
            name = (p.name.strip() or f"Driver #{p.race_number}", p.race_number)
            if self.names.get(i) != name:
                self.names[i] = name
                self.drive_changes += 1

    def _on_status(self, payload: bytes, now: float) -> None:
        self._by_the_rule(payload, now)
        if self.t is None or (moment := moment_of(self.t, TYRES_S)) == self._tyres_seen:
            return
        self._tyres_seen = moment
        for i, car in enumerate(self.cars):
            if car.seen:
                status = CarStatusCodec.decode_car(payload, i)
                # Type 0 is "not received", as for a player who hides these data.
                car.tyre = status.visual_tyre_compound or None
                car.age = status.tyres_age_laps if car.tyre else None
                self._look_at_stop(i, car)

    def _look_at_stop(self, i: int, car: Car) -> None:
        visit = car.visits[-1] if car.visits else None
        if visit is None or visit.out is None or visit.new_tyre or car.tyre is None:
            return
        # With the same tyres it was a penalty. The age tells it when the type is the same.
        same = car.tyre == visit.tyre and visit.age is not None and car.age >= visit.age
        if car.stops <= visit.stops or same:
            return
        visit.new_tyre = car.tyre
        self._happened("stop", i, value=car.tyre)
        if i == self.me:
            self.lap_changes += 1

    def heat(self, payload: bytes, now: float = 0.0) -> None:
        """All that is needed of the telemetry. Whoever thins the packets out can call it for
        each one: it costs a microsecond."""
        me = self.cars[self.me]
        if me.lap and me.result == ACTIVE:
            (engine_c,) = ENGINE_C.unpack_from(
                payload, HEADER_SIZE + self.me * CarTelemetryCodec.ITEM.size)
            if engine_c > self._hottest.get(me.lap, 0):
                self._hottest[me.lap] = engine_c

    def _on_history(self, payload: bytes, now: float) -> None:
        i = payload[HEADER_SIZE]  # the car
        if i >= MAX_CARS:
            return
        if i == self.me:
            self._by_the_rule(payload, now)
        history = SessionHistoryCodec.decode(payload)
        car = self.cars[i]
        times = {n: lap.lap_time_ms for n, lap in enumerate(history.laps, 1) if lap.is_recorded}
        valid = {n for n in times if history.laps[n - 1].is_valid}
        if i == self.me and (times, valid) != (car.times, car.valid):
            self.lap_changes += 1
        car.times, car.valid = times, valid

    def _on_tyre_sets(self, payload: bytes, now: float) -> None:
        if payload[HEADER_SIZE] == self.me:
            self.sets = TyreSetsCodec.decode(payload)

    def _on_event(self, payload: bytes, now: float) -> None:
        event = EventCodec.decode(payload)
        d = event.parsed()
        car, other = d.vehicle_idx, d.other_vehicle_idx
        if event.code == "OVTK" and self._near(car, other):
            self._happened("overtake", car, other)
        elif event.code == "FTLP":
            self._happened("fastest", car, value=round(d.value * 1000))
        elif event.code == "RCWN":
            self._happened("winner", car)
        elif event.code == "RTMT":
            self._retired(car)
        elif event.code == "PENA":
            kind = d.extra["penalty_type"]
            if kind in SECONDS_OR_PITS:
                self._happened("penalty", car, other, d.value)
            elif kind == WARNING and car == self.me:
                self._happened("warning", car, other)
            elif kind == RETIRED:
                self._retired(car)

    def _near(self, *cars: int) -> bool:
        me = self.cars[self.me].pos
        return bool(me) and any(
            i < MAX_CARS and abs(self.cars[i].pos - me) <= NEAR_PLACES for i in cars)

    def _retired(self, i: int) -> None:
        # The game says it in one or two ways.
        if not any(event.kind == "retired" and event.a == i for event in self.events):
            self._happened("retired", i)

    def _happened(self, kind: str, a: int | None = None, b: int | None = None,
                  value: float | None = None) -> None:
        self.events.append(Event(self.t or 0.0, kind, a, b, value))
        self.log_changes += 1

    # ------------------------------------------------------------------ one car

    def _sample(self, i: int, car: Car, lap: LapData) -> None:
        t = self.t
        ended = car.result > ACTIVE and lap.result_status > ACTIVE
        if not car.seen:
            car.seen = True
            car.whole_from = lap.current_lap_num + (lap.current_lap_time_ms > JOINED_MS)
            self.drive_changes += 1
        if lap.current_lap_num != car.lap:
            self._new_lap(i, car, lap)
        car.pos, car.lap, car.metre = lap.car_position, lap.current_lap_num, lap.lap_distance
        car.stops, car.penalty_s, car.result = (
            lap.num_pit_stops, lap.penalties, lap.result_status)
        if ended:
            return  # the lap after the flag isn't part of the race

        total = lap.total_distance
        if lap.result_status == FINISHED:
            # The line was crossed since the last sample. The car stays there.
            line = total - lap.lap_distance
            if car.distance < line < total:
                t = car.t + (t - car.t) * (line - car.distance) / (total - car.distance)
                total = line
        if total < car.distance - REWIND_THRESHOLD_M:
            car.trace.clear()  # put back, as when a time trial lap is started again
            if i == self.me:
                self._road.clear()
        car.t, car.distance = t, total
        car.trace.add(t, total)
        if self.session is not None:
            car.trace.forget_before(total - KEEP_LAPS * self.session.track_length)

        what = car.what.setdefault(car.lap, {})
        if self.safety_car_out:
            what.setdefault(_SAFETY_CAR, t)
        in_pits = bool(car.visits) and car.visits[-1].out is None
        car.pit = lap.pit_status
        if car.pit:
            what.setdefault(_PITS, t)
            if not in_pits:
                car.visits.append(Visit(t, car.lap, car.stops, car.tyre, car.age))
        elif in_pits:
            car.visits[-1].out = t

    def _new_lap(self, i: int, car: Car, lap: LapData) -> None:
        number = lap.current_lap_num
        if number < car.lap:
            car.times = {n: ms for n, ms in car.times.items() if n < number}
            if i == self.me:
                self._hottest = {n: c for n, c in self._hottest.items() if n <= number}
        elif car.lap and number == car.lap + 1 and lap.last_lap_time_ms:
            # The game's own list has it up to a second later.
            car.times[car.lap] = lap.last_lap_time_ms
            if i == self.me:
                self._happened("lap", i, value=lap.last_lap_time_ms)
        if i == self.me:
            self.lap_changes += 1

    def _back_to(self, t: float) -> None:
        """A flashback: what is newer than ``t`` never happened."""
        for car in self.cars:
            car.trace.back_to(t)
            if car.trace.at:
                car.t, car.distance = car.trace.at[-1], car.trace.metres[-1]
            car.what = {n: {k: at for k, at in what.items() if at <= t}
                        for n, what in car.what.items()}
            car.visits = [visit for visit in car.visits if visit.t <= t]
            if car.visits and (car.visits[-1].out or 0) > t:
                car.visits[-1].out = car.visits[-1].new_tyre = None
        self.events = [event for event in self.events if event.t <= t]
        self._lines = deque((x for x in self._lines if x[0] <= t), maxlen=LINE_SAMPLES)
        self._road.clear()
        self._sampled = self._tyres_seen = self._line_seen = -1
        self.lap_changes += 1
        self.log_changes += 1

    def _draw_road(self) -> None:
        """The driver's first full lap, for a circuit that no earlier drive shows (D14)."""
        me, length = self.cars[self.me], self.session.track_length if self.session else 0
        if self._road and me.metre < self._road[-1][0] - REWIND_THRESHOLD_M:
            self.shape = _shape(self._road, length)
            self._road.clear()
            self.drive_changes += self.shape is not None
        if me.pit or me.metre < 0 or self._motion is None:
            self._road.clear()  # the pit lane isn't the circuit
        elif not self._road or me.metre > self._road[-1][0]:
            self._road.append((me.metre, *self.place(self.me)))

    # ------------------------------------------------------------------ answers

    @property
    def is_race(self) -> bool:
        return self.session is not None and self.session.session_category == RACE

    @property
    def safety_car_out(self) -> bool:
        return self.session is not None and self.session.safety_car_status in SAFETY_CAR_OUT

    @property
    def count(self) -> int:
        """How many cars there are, with those that are out."""
        return max((i + 1 for i, car in enumerate(self.cars) if car.seen or i in self.names),
                   default=0)

    def place(self, i: int) -> tuple[float, float] | None:
        """x and z in the world."""
        if self._motion is None:
            return None
        x, _y, z, *_ = MotionCodec.unpack_car(self._motion, i)
        return x, z

    def gap(self, i: int) -> float | None:
        """Seconds to car ``i``: how long ago the one in front passed the place where the one
        behind is now. Above 0 when ``i`` is ahead of the driver. Only races have gaps."""
        me, car = self.cars[self.me], self.cars[i]
        if i == self.me or not self.is_race or not (me.seen and car.seen) or me.out or car.out:
            return None
        if car.distance >= me.distance:
            then = car.trace.time_at(me.distance)
            return None if then is None else me.t - then
        then = me.trace.time_at(car.distance)
        return None if then is None else then - car.t

    def change(self, i: int) -> float | None:
        """How much the size of the gap to car ``i`` grew since the driver was at the same
        metre one lap before. Below 0 is closer."""
        gap = self.gap(i)
        if gap is None or not self.session or not self.session.track_length:
            return None
        me, car = self.cars[self.me], self.cars[i]
        metre = me.distance - self.session.track_length
        t = me.trace.time_at(metre)
        there = None if t is None else car.trace.distance_at(t)
        if there is None or me.in_pits_since(t) or car.in_pits_since(t):
            return None
        if (there >= metre) != (gap >= 0):
            return None  # they changed places
        then = car.trace.time_at(metre) if gap >= 0 else me.trace.time_at(there)
        return None if then is None else abs(gap) - (t - then)

    def next_to_me(self, places: int) -> int | None:
        """The car this many places behind the driver, or ahead when below 0."""
        me = self.cars[self.me]
        if not self.is_race or not me.pos or me.out:
            return None
        return next((i for i, car in enumerate(self.cars)
                     if car.seen and not car.out and car.pos == me.pos + places), None)

    def line(self, i: int) -> list[float | None]:
        """The size of the gap to car ``i`` every 3 s, for up to 3 minutes."""
        return [None if gaps[i] is None else abs(gaps[i]) for _, gaps in self._lines]

    def stop_losses_ms(self) -> list[tuple[int, Visit, int]]:
        """Car, visit and time lost, for every stop of this race that can be measured."""
        if not self.is_race:
            return []
        return [(i, visit, loss) for i, car in enumerate(self.cars) for visit in car.visits
                if (loss := car.stop_loss_ms(visit)) is not None]

    def laps(self) -> list[Lap]:
        """The driver's finished laps, as the library will have them."""
        raw = self._rule.sessions.get(self.session_uid)
        if raw is None:
            return []
        me = self.cars[self.me]
        # The last lap of a race ends without a next one: then the game's list has its time.
        return [lap for lap in build_laps(raw, str(self.session_uid), [])
                if lap.lap_time_ms and (lap.lap_number < me.lap or lap.lap_number in me.times)]

    def usual_engine_c(self) -> float | None:
        """The middle of the highest temperature of each lap that counts, as ``live.earlier``
        has it for earlier drives. For a circuit without one (design 6)."""
        highest = [self._hottest[lap.lap_number] for lap in self.laps()
                   if lap.counts and lap.lap_number in self._hottest]
        return float(median(highest)) if len(highest) >= ENGINE_LAPS else None

    def was_seen(self, lap: int) -> bool:
        """Whether anything of this lap of the driver was received while it was driven."""
        raw = self._rule.sessions.get(self.session_uid)
        return raw is not None and lap in raw.laps

    @property
    def is_over(self) -> bool:
        """The driver took the flag. The game keeps the number of the last lap and starts its
        clock again, so what it sends now doesn't belong to that lap."""
        raw = self._rule.sessions.get(self.session_uid)
        lap = raw.car.laps.get(self.cars[self.me].lap) if raw else None
        return lap is not None and lap.closed

    def lap_now(self) -> tuple[bool | None, str | None]:
        """Whether the driver's lap counts so far, by the rule of the library, and why not."""
        raw = self._rule.sessions.get(self.session_uid)
        lap = raw.laps.get(self.cars[self.me].lap) if raw else None
        if lap is None or self.session is None or self.is_over:
            return None, None
        return evaluate(
            session_category=self.session.session_category, lap_number=lap.lap_number,
            lap_time_ms=1, valid=not lap.invalid, is_in_lap=lap.saw_in_lap,
            is_out_lap=lap.saw_out_lap, pit_status=lap.pit_status,
            under_safety_car=lap.under_safety_car,
        )


def _shape(road: list[tuple[float, float, float]], length: int) -> list[list[float]] | None:
    """A point every 8 m, or None if a part of the lap is missing."""
    metres = [0.0, *(m for m, _, _ in road), float(length)]
    if not length or max(b - a for a, b in pairwise(metres)) > GAP_THRESHOLD_M:
        return None
    at, xs, zs = zip(*road, strict=True)
    points = range(0, length, SHAPE_STEP_M)
    return [[round(float(x), 1), round(float(z), 1)] for x, z in
            zip(np.interp(points, at, xs), np.interp(points, at, zs), strict=True)]


#: Parsers are chosen by format, id and version (constitution principle III).
_HANDLERS = {
    key: (codec.wire_size, handler)
    for codec, handler in (
        (MotionCodec, Board._on_motion),
        (SessionCodec, Board._on_session),
        (LapDataCodec, Board._on_lap_data),
        (EventCodec, Board._on_event),
        (ParticipantsCodec, Board._on_participants),
        (CarStatusCodec, Board._on_status),
        (CarTelemetryCodec, Board.heat),
        (CarDamageCodec, Board._by_the_rule),
        (SessionHistoryCodec, Board._on_history),
        (TyreSetsCodec, Board._on_tyre_sets),
    )
    for key in codec.dispatch_keys()
}
