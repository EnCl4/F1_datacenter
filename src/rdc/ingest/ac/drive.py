"""One pass over the recordings of an Assetto Corsa drive (feature 012, design 5.2 and 5.3;
races: feature 013, design 5.1).

The game shows its current values and nothing else: no list of laps and no events. So a lap,
its sectors and a tyre change are found where a value changes. Four things measured on the
test drive decide how:

* **The finish comes in steps.** The position goes back to 0 first, then the lap time and the
  lap clock change, and about 6 ms later the number of finished laps. A copy in between shows
  a car that is past the line in a lap that isn't finished, so it belongs to no lap.
* **Old values at the start.** After a restart, the lap clock, the position and the car's
  values are those of the drive before for about 40 ms. The lap clock then falls without a
  finished lap, and the lap begins again with that copy.
* **No car yet.** For the first 0.23 s all values of the car are 0. A tyre without pressure
  shows such a copy, and none of its values is used.
* **A pause** stops the lap clock and the car, so its copies change nothing.

Measured on the first race:

* **The time left** is infinite until 10 s before the start.
* **The finish** is the copy in which the finished laps reach the laps of the race. The game goes
  on afterwards, also into the pits, but nothing of that belongs to the race.
* **The place** changed at the line, in the copy with the new number of finished laps.
* **Tyre wear** also gets better while driving: on a new slick from 0.5 % to 0 during the first
  laps. So better wear doesn't show a change of tyres. A new set does: its four values are the
  same. The name of the tyre follows one copy later.

A drive can have several recordings, because the recorder was started again. They are fed in
order. The number of the copy and the seconds of driving begin again in each, so only the
game's own values connect them: the finished laps, the lap clock and the time left.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from rdc.capture.loss import CopyMeter
from rdc.capture.rawlog import Record
from rdc.ingest.ac.sessions import session_category
from rdc.ingest.car import MERGE_GAP_M, WHEELS
from rdc.ingest.sessionizer import LATE_START_SECONDS, RecordingPart
from rdc.ingest.traces import GAP_THRESHOLD_M, TraceBuilder
from rdc.wire.ac import Copy, FileCodec, Graphics, Physics, SavedFile, StateCodec, Static
from rdc.wire.f1_2023.enums import RACE
from rdc.wire.header import AC_COPY, AC_FILE, AC_FORMAT, AC_STATE, decode_header
from rdc.wire.registry import Registry, default_registry

HOLE_MS = 1000
"""A stretch of a lap this long without a copy counts as not recorded. The shortest time off
the track that was measured is 2 s, so a shorter one hardly hides anything."""

ALL_WHEELS = 4

SAME_WEAR = 0.002
"""The four wear values of a new set are no further apart than this."""
WEAR_JUMP = 0.01
"""More than wear changes from one copy to the next while driving: at most 0.0017."""
WEAR_RISE = 0.5
"""How much better the wear of one set got while driving, at most. A rise above it while nothing
was recorded is another set."""

#: Values that move whenever a car drives, one for each wheel. One that stays the same during
#: the whole drive isn't simulated for this car (R5.6). Measured: the brake temperature.
MOVING = {
    "surface": "tyre_temp_middle",
    "inner": "tyre_core_temp",
    "brake": "brake_temp",
    "pressure": "tyre_pressure",
    "surface_in": "tyre_temp_inner",
    "surface_out": "tyre_temp_outer",
}
#: Those that are in a trace before ``off_track``, and those after it: the order of
#: ``rdc.ingest.traces.EXTRA``.
_BEFORE = ("surface", "inner", "brake", "pressure")
_AFTER = ("surface_in", "surface_out")


class Mean:
    """The average and the highest of a value, without keeping them all."""

    __slots__ = ("count", "highest", "total")

    def __init__(self) -> None:
        self.count = 0
        self.total = 0.0
        self.highest = -math.inf

    def add(self, value: float) -> None:
        self.count += 1
        self.total += value
        self.highest = max(self.highest, value)


@dataclass
class OffTrack:
    """One stretch with all four wheels off the track."""

    start_m: float
    end_m: float
    driven_s: float


@dataclass
class DrivenLap:
    """What was seen of one lap. Where a value is None, it wasn't."""

    number: int
    time_ms: int | None = None
    clock_ms: int = 0
    """The lap clock in the last copy."""

    from_start: bool = False
    to_end: bool = False
    hole: bool = False
    """Whether a stretch in between is missing."""

    pit_box: bool = False
    pit_lane: bool = False
    pit_stops: int = 0
    """Of the whole drive, up to the end of this lap."""
    pit_box_ms: int | None = None
    """In a race: the time in the pit box, of the stops that began on this lap."""

    off_track_ms: int = 0
    off_track: list[OffTrack] = field(default_factory=list)

    sector: int = 0
    sectors: dict[int, int] = field(default_factory=dict)
    """Sector, from 0 -> its time."""
    sector_starts: dict[int, float] = field(default_factory=dict)

    position: int | None = None
    grip: float | None = None
    compound: str | None = None

    has_car: bool = False
    """Whether there was a copy with values of the car. Those below come from it."""
    tyre_age: int | None = None
    """At the start of the lap."""
    tyre_change: bool = False
    """During this lap."""
    new_tyres: bool = False
    """Changed while nothing was recorded, and already there when this lap was first seen."""
    wear_start: list[float] | None = None
    wear_end: list[float] | None = None
    fuel_start: float | None = None
    fuel_end: float | None = None
    fuel_used: float = 0.0
    brake_bias: set[float] = field(default_factory=set)
    damage: list[float] | None = None
    """The game's five values, the highest of the lap."""
    damaged: bool = False
    values: dict[str, list[Mean]] = field(
        default_factory=lambda: {name: [Mean() for _ in WHEELS] for name in MOVING}
    )

    furthest_m: float = 0.0
    past_line_ms: int | None = None
    """The lap clock when the position went back to the start of the circuit."""
    samples: TraceBuilder | None = field(default_factory=TraceBuilder)
    trace: dict[str, np.ndarray] | None = None

    @property
    def recorded(self) -> bool:
        """All of it, from line to line."""
        return self.from_start and self.to_end and not self.hole


@dataclass
class Conditions:
    """A row of the timeline, with the values as the game gave them."""

    driven_s: float
    lap_number: int
    air: float
    road: float


class AcDrive:
    """Everything seen during one drive. Built by feeding it records, then ``finish``."""

    def __init__(self, captured_at: datetime, registry: Registry | None = None) -> None:
        self.registry = registry or default_registry
        self.unknown: Counter = Counter()
        self.menu_records = 0

        self.session_uid = 0
        self.packet_format = AC_FORMAT
        self.captured_at = captured_at
        self.parts: list[RecordingPart] = []
        self._recording = 0
        self._recording_at = captured_at
        self._recording_began: float | None = None

        self.static: Static | None = None
        self.files: dict[str, bytes] = {}
        self.laps: dict[int, DrivenLap] = {}
        self.first: Graphics | None = None
        """The first copy. Only what isn't old in it is used: session, number of laps and wind."""
        self.finished = False
        """A race reached its last lap. Every copy after that was ignored."""
        self.start_position: int | None = None
        """In a race: the place before its first lap ended."""
        self.started_late = False
        self.driven_s = 0.0
        self.time_left_ms = 0.0
        self.conditions: list[Conditions] = []
        self.moves: set[str] = set()
        """Those of ``MOVING`` that did."""
        self.compound: str | None = None
        """The name of the tyres in the last copy with a car."""

        self._lap: DrivenLap | None = None
        self._aside: DrivenLap | None = None
        """The lap before the lap clock fell, until it's clear whether it was finished."""
        self._laps_done = 0
        self._distance: float | None = None
        self._was_off = False
        self._open: OffTrack | None = None
        self._in_box: bool | None = None
        self._pit_stops = 0
        self._stop: tuple[DrivenLap, float] | None = None
        """The lap on which the current stop began, and when in seconds of driving."""
        self._tyre_age: int | None = None
        self._car: Physics | None = None
        self._car_s = 0.0
        """The seconds of driving when it was seen."""
        self._left_at_start = math.inf
        self._first_values: dict[str, list[float]] = {}
        self._frame = 0

    # ------------------------------------------------------------------ records

    def start_recording(self, captured_at: datetime) -> None:
        """The records that follow come from the next recording of the drive."""
        self._recording += 1
        self._recording_at = captured_at
        self._recording_began = None

    def feed(self, records: Iterable[Record]) -> None:
        for record in records:
            self._feed_one(record)

    def _feed_one(self, record: Record) -> None:
        if self._recording_began is None:
            self._recording_began = record.timestamp
        try:
            header = decode_header(record.payload)
        except Exception:  # too short to be a record of ours
            return
        if header.session_uid == 0:
            self.menu_records += 1
            return
        codec = self.registry.get(header.dispatch_key)
        if codec is None or header.packet_format != AC_FORMAT:
            self.unknown[header.dispatch_key] += 1
            return
        self.session_uid = self.session_uid or header.session_uid
        if header.session_uid != self.session_uid:
            raise ValueError("the recordings hold more than one drive")

        if not self.parts or self.parts[-1].index != self._recording:
            self.parts.append(RecordingPart(self._recording, self._recording_at, loss=CopyMeter()))
        part = self.parts[-1]
        part.packets += 1
        part.last_offset = record.timestamp - self._recording_began
        if header.packet_id == AC_STATE:
            self.static = self.static or StateCodec.decode(record.payload)
        elif header.packet_id == AC_FILE:
            self._on_file(FileCodec.decode(record.payload))
        elif header.packet_id == AC_COPY:
            part.loss.observe(header.frame_identifier)
            self._on_copy(codec.decode(record.payload))

    def _on_file(self, file: SavedFile) -> None:
        """As it was when the drive started, or else when the recorder was started again."""
        self.files[file.name] = self.files.get(file.name) or file.content

    @property
    def track_length_m(self) -> int:
        """In whole metres, as the library keeps it. 0 if the game gave none."""
        length = self.static.track_length if self.static else 0.0
        return round(length) if math.isfinite(length) and length > 0 else 0

    # ------------------------------------------------------------------ how it is now

    @property
    def laps_done(self) -> int:
        return self._laps_done

    @property
    def current(self) -> DrivenLap | None:
        """The lap that is being driven. None before the first copy and after a race."""
        return None if self.finished else self._lap

    @property
    def distance(self) -> float | None:
        """Of the last copy, in metres. None if the game gave no place on the circuit."""
        return self._distance

    @property
    def at_the_line(self) -> bool:
        """The position or the lap clock is already that of the next lap, and the number of
        finished laps isn't. That is over after one or two copies, or after 1 s if the lap goes
        on, such as the first one from a pit box before the line."""
        lap = self._lap
        return lap is not None and (self._aside is not None or lap.past_line_ms is not None)

    @property
    def tyre_age(self) -> int | None:
        """Laps since the last change. Without tyre wear, a change can't be seen."""
        return self._tyre_age if self.static and self.static.aid_tyre_rate > 0 else None

    # ------------------------------------------------------------------ copies

    def _on_copy(self, copy: Copy) -> None:
        if self.finished:
            return
        physics, graphics = copy
        if self.first is None:
            self.first = graphics
            self._begin(graphics)
        elif graphics.completed_laps != self._laps_done:
            self._cross_the_line(graphics)
        elif graphics.current_time_ms < self._lap.clock_ms - HOLE_MS:
            self._start_lap_again(graphics)

        if not math.isfinite(self._left_at_start):  # before the start of a race
            self._left_at_start = graphics.session_time_left
        before_s, left = self.driven_s, self._left_at_start - graphics.session_time_left
        if math.isfinite(left):
            self.driven_s = left / 1000
            self.time_left_ms = graphics.session_time_left
        if self.finished:
            return

        # A car without pressure in any tyre isn't there yet.
        car = physics if any(physics.tyre_pressure) else None
        distance = graphics.normalized_position * self.track_length_m
        if not 0 <= distance <= self.track_length_m:  # also "not a number"
            distance = None
        self._on_clock(graphics)
        self._on_sector(graphics, distance)
        self._on_pit(graphics, unseen=self._is_hole(before_s))
        if car is not None:
            self._on_car(car, graphics)
        self._on_off_track(car is not None and car.tyres_out == ALL_WHEELS, distance)
        if car is not None and distance is not None and not self._past_the_line(distance):
            self._on_sample(car, graphics, distance)
        self._distance = distance
        if car is not None:
            self._car, self._car_s = car, self.driven_s

    def _is_hole(self, since_s: float) -> bool:
        return (self.driven_s - since_s) * 1000 > HOLE_MS

    @property
    def is_race(self) -> bool:
        return self.first is not None and session_category(self.first.session) == RACE

    def _begin(self, graphics: Graphics) -> None:
        """The drive starts with this copy."""
        self._laps_done = graphics.completed_laps
        self.started_late = (
            self._laps_done > 0 or graphics.current_time_ms > LATE_START_SECONDS * 1000
        )
        self._in_box, self._pit_stops, self._stop = None, 0, None
        self.start_position = None
        if self.is_race and self._laps_done == 0:  # later, it's the place after a lap
            self.start_position = graphics.position or None
        self._car, self._tyre_age = None, None
        self._distance, self._was_off, self._open = None, False, None
        self.conditions.clear()
        if self._laps_done > 0 and graphics.last_time_ms > 0:
            # The lap before the recording: the game still shows its time.
            self._finish(DrivenLap(self._laps_done), graphics)
        self._next_lap(graphics)

    def _next_lap(self, graphics: Graphics) -> None:
        """None follows the last one of a race."""
        self.finished = self.is_race and 0 < self.first.number_of_laps <= self._laps_done
        if not self.finished:
            self._new_lap(graphics)

    def _new_lap(self, graphics: Graphics) -> None:
        self._lap = DrivenLap(
            self._laps_done + 1,
            position=graphics.position or None,
            grip=graphics.surface_grip,
            compound=graphics.text("tyre_compound").strip() or None,
            from_start=0 <= graphics.current_time_ms <= HOLE_MS,
        )
        self.laps[self._lap.number] = self._lap
        self._open = None

    def _start_lap_again(self, graphics: Graphics) -> None:
        """The lap clock fell: what this lap has gathered isn't part of the time it will get.

        Or the lap is finished and only the number of laps is still missing, so it's kept
        until the next copies.
        """
        if self.driven_s * 1000 < HOLE_MS and not self._aside:
            self._begin(graphics)  # the values were those of the drive before
            return
        self._aside = self._lap
        self._was_off = False
        self._new_lap(graphics)

    def _cross_the_line(self, graphics: Graphics) -> None:
        """The number of finished laps has changed."""
        done = graphics.completed_laps
        if done < self._laps_done:
            raise ValueError(f"the finished laps fell from {self._laps_done} to {done}")
        lap = self._lap
        if self._aside is not None and lap.clock_ms < HOLE_MS:
            lap = self._aside
        self.laps[lap.number] = lap
        if lap.number != done:
            # Laps were finished while nothing was recorded. The game shows the time of the
            # last one only.
            self._release(lap)
            lap = DrivenLap(done)
        self._finish(lap, graphics)
        if self.is_race:
            lap.position = graphics.position or lap.position
        if self._tyre_age is not None:
            self._tyre_age += done - self._laps_done
        self._laps_done = done
        self._aside = None
        self._next_lap(graphics)

    def _finish(self, lap: DrivenLap, graphics: Graphics) -> None:
        """This lap ended at the line that was just crossed, so the last times are its own."""
        lap.time_ms = graphics.last_time_ms if graphics.last_time_ms > 0 else None
        count = self.static.sector_count if self.static else 0
        if graphics.current_sector == 0 and count > 0 and graphics.last_sector_time_ms > 0:
            lap.sectors[count - 1] = graphics.last_sector_time_ms
        if lap.time_ms is not None:
            missing = lap.time_ms - lap.clock_ms
            lap.to_end = abs(missing) <= HOLE_MS
            if self._was_off and lap.to_end:
                lap.off_track_ms += max(0, missing)
        self.laps[lap.number] = lap
        self._release(lap)

    def _release(self, lap: DrivenLap) -> None:
        """Nothing more is added to this lap, so its trace replaces its samples."""
        if lap.samples is not None and self.track_length_m:
            lap.trace = lap.samples.build(lap.number, self.track_length_m, lap.time_ms)
        lap.samples = None

    def finish(self) -> None:
        """All records were fed."""
        if self._lap is not None:
            self._release(self._lap)

    # ------------------------------------------------------------------ one lap

    def _on_clock(self, graphics: Graphics) -> None:
        lap = self._lap
        passed = graphics.current_time_ms - lap.clock_ms
        if passed > HOLE_MS:
            lap.hole = True
        elif self._was_off:
            lap.off_track_ms += max(0, passed)
        lap.clock_ms = graphics.current_time_ms
        if lap.clock_ms >= HOLE_MS:
            self._aside = None

    def _on_sector(self, graphics: Graphics, distance: float | None) -> None:
        lap, sector = self._lap, graphics.current_sector
        if sector == lap.sector:
            return
        if sector < lap.sector:
            lap.sectors.clear()
            lap.sector_starts.clear()
        else:
            # Of several sectors that began during a gap, only the last time is known.
            if graphics.last_sector_time_ms > 0:
                lap.sectors[sector - 1] = graphics.last_sector_time_ms
            if (
                distance is not None
                and self._distance is not None
                and 0 <= distance - self._distance <= GAP_THRESHOLD_M
            ):
                lap.sector_starts[sector] = round(distance, 1)
        lap.sector = sector

    def _on_pit(self, graphics: Graphics, *, unseen: bool) -> None:
        """``unseen``: nothing was recorded just before this copy, so a stop that began or ended
        meanwhile has no time."""
        lap = self._lap
        in_box = bool(graphics.is_in_pit)
        if in_box and self._in_box is False:
            self._pit_stops += 1
            self._stop = (lap, self.driven_s) if self.is_race and not unseen else None
        elif not in_box and self._stop is not None:
            began_on, since_s = self._stop
            self._stop = None
            if not unseen:
                stopped_ms = round(1000 * (self.driven_s - since_s))
                began_on.pit_box_ms = (began_on.pit_box_ms or 0) + stopped_ms
        self._in_box = in_box
        lap.pit_box |= in_box
        lap.pit_lane |= bool(graphics.is_in_pit_lane)
        lap.pit_stops = self._pit_stops
        lap.position = graphics.position or lap.position

    def _on_off_track(self, off: bool, distance: float | None) -> None:
        self._was_off = off
        if distance is None:
            return
        stretch = self._open
        if stretch is not None and not 0 <= distance - stretch.end_m <= MERGE_GAP_M:
            stretch = self._open = None
        if not off:
            return
        if stretch is None:
            stretch = self._open = OffTrack(distance, distance, self.driven_s)
            self._lap.off_track.append(stretch)
        stretch.end_m = distance

    def _on_car(self, car: Physics, graphics: Graphics) -> None:
        lap, before = self._lap, self._car
        wear = [100.0 - left for left in car.tyre_wear]
        compound = graphics.text("tyre_compound").strip() or self.compound
        changed = before is not None and self._other_tyres(car, before, compound, graphics)
        self.compound = compound
        if before is None and not self.started_late:
            self._tyre_age = 0
        if changed:
            lap.tyre_change |= lap.has_car
            # Changed while nothing was recorded: nobody knows on which lap.
            lap.new_tyres |= not lap.has_car
            self._tyre_age = 0 if lap.has_car else None

        if not lap.has_car:
            lap.has_car = True
            lap.tyre_age = self._tyre_age
            lap.wear_start, lap.fuel_start = wear, car.fuel
        elif car.fuel < lap.fuel_end:
            lap.fuel_used += lap.fuel_end - car.fuel
        lap.wear_end, lap.fuel_end = wear, car.fuel
        # Whole tenths of a percent: the game's number has 32 bits, so 0.64 isn't exact.
        lap.brake_bias.add(round(100 * car.brake_bias, 1))
        damage = car.car_damage[:]
        lap.damage = list(map(max, lap.damage, damage)) if lap.damage else damage
        if before is not None and any(
            now > then for now, then in zip(car.car_damage, before.car_damage, strict=True)
        ):
            lap.damaged = True

        for name, source in MOVING.items():
            values = getattr(car, source)[:]
            if name not in self.moves and self._first_values.setdefault(name, values) != values:
                self.moves.add(name)
            if not lap.tyre_change:  # as for F1 23: never mix two sets of tyres
                for mean, value in zip(lap.values[name], values, strict=True):
                    mean.add(value)

        last = self.conditions[-1] if self.conditions else None
        if last is None or max(abs(car.air_temp - last.air), abs(car.road_temp - last.road)) >= 1:
            self.conditions.append(
                Conditions(self.driven_s, lap.number, car.air_temp, car.road_temp)
            )

    def _other_tyres(
        self, car: Physics, before: Physics, compound: str | None, graphics: Graphics
    ) -> bool:
        """Tyres are changed in the pit box only (design 013, D5). If the change itself wasn't
        recorded, another name shows it, or wear that got better than it does while driving."""
        now, then = car.tyre_wear[:], before.tyre_wear[:]
        better = [new - old for new, old in zip(now, then, strict=True)]
        renamed = self.compound is not None and compound != self.compound
        if graphics.is_in_pit:
            new_set = max(now) - min(now) <= SAME_WEAR and max(map(abs, better)) > WEAR_JUMP
            if renamed or new_set:
                return True
        return self._is_hole(self._car_s) and (renamed or max(better) > WEAR_RISE + WEAR_JUMP)

    def _past_the_line(self, distance: float) -> bool:
        """True if this place belongs to the next lap, although this one isn't finished yet.

        If the lap still isn't finished a second later, the car only came from a pit box
        before the line, and the lap goes on from there.
        """
        lap = self._lap
        behind = lap.furthest_m - distance > self.track_length_m / 2
        if behind and lap.clock_ms > HOLE_MS:
            if lap.past_line_ms is None:
                lap.past_line_ms = lap.clock_ms
            if lap.clock_ms - lap.past_line_ms <= HOLE_MS:
                return True
        lap.furthest_m = distance if behind else max(lap.furthest_m, distance)
        lap.past_line_ms = None
        return False

    def _on_sample(self, car: Physics, graphics: Graphics, distance: float) -> None:
        """One copy holds every channel, so nothing has to be joined.

        Measured on corners and braking zones of both games: steering, both g-forces and the
        map have the same directions, so no sign changes. Only the gears count from another
        number.
        """
        self._frame += 1
        samples = self._lap.samples
        samples.on_lap_data(self._frame, self._lap.number, distance, graphics.current_time_ms, 0)
        samples.on_motion(
            self._frame,
            car.acc_g[0],
            car.acc_g[2],
            graphics.car_coordinates[0],
            graphics.car_coordinates[2],
        )
        samples.on_telemetry(
            self._frame,
            car.speed_kmh,
            car.gas,
            car.brake,
            car.steer,
            car.gear - 1,
            car.rpm,
            math.nan,  # DRS: no car that has it was measured
            extra=(
                *(value for name in _BEFORE for value in getattr(car, MOVING[name])),
                float(self._was_off),
                *(value for name in _AFTER for value in getattr(car, MOVING[name])),
            ),
        )

    # ------------------------------------------------------------------ the whole drive

    @property
    def game_version(self) -> str:
        return self.static.text("ac_version") if self.static else ""

    @property
    def loss_pct(self) -> float:
        """Over all recordings. The time between them isn't loss: nothing recorded it."""
        lost = sum(part.loss.frames_lost for part in self.parts)
        numbers = sum(part.loss.last_number for part in self.parts)
        return 100.0 * lost / numbers if numbers else 0.0

    @property
    def ended_naturally(self) -> bool:
        """A practice without a time limit has no end but the driver's. With one, the time left
        says whether it had run out. A race ends at its finish."""
        if self.is_race:
            return self.finished
        return self.time_left_ms <= 0

    def ended_at(self) -> datetime:
        last = self.parts[-1]
        return last.captured_at + timedelta(seconds=last.last_offset)
