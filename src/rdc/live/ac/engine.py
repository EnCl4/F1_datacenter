"""Live state of a drive in Assetto Corsa for the wheel (feature 013, design 4.2 and 5.4).

Fed the records of the recorder as they arrive. The laps come from ``AcDrive``, the class that
the library uses, so both always agree (D1). This engine only adds what is wanted while driving:
the difference to the reference lap, the fuel in laps, and whether the lap counts so far.

* **Values of the car** are those of the newest copy, also after the finish of a race.
* **Values of the lap** come from ``AcDrive``. They aren't available while it can't know them:
  before the start of the recording was read, and after the finish of a race.

Like the engine of F1 23, it has no clock of its own: every call takes ``now``.
"""

from __future__ import annotations

import logging
import math
import re
import struct
import unicodedata
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from statistics import median

import numpy as np

from rdc.analysis.compare import context_of, differing_fields
from rdc.capture.rawlog import Record, iter_records
from rdc.config import Paths
from rdc.ingest.ac.builder import rows_now
from rdc.ingest.ac.drive import HOLE_MS, AcDrive, DrivenLap
from rdc.ingest.ac.names import car_number, track_name, track_number
from rdc.ingest.ac.sessions import SESSION_RACE, session_category
from rdc.ingest.compress import open_raw
from rdc.ingest.traces import TraceBuilder
from rdc.ingest.validity import evaluate_ac
from rdc.live.ac.reference import AcReferenceProvider
from rdc.live.engine import (
    REF_NONE,
    REF_SESSION,
    SESSION_TIMEOUT_S,
    LiveEngine,
    ReferenceLap,
    times_by_metre,
)
from rdc.live.frames import CarFrame, FastFrame, SessionFrame, WheelData
from rdc.models import Lap, Session
from rdc.store import catalog, layout
from rdc.wire.ac import Copy, CopyCodec, Physics
from rdc.wire.ac.graphics import STATUS_LIVE
from rdc.wire.ac.settings import ASSISTS_INI, RACE_INI, UI_CAR, UI_TRACK
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_FORMAT,
    AC_STATE,
    decode_header,
)
from rdc.wire.registry import default_registry

log = logging.getLogger("rdc.live.ac.engine")

#: The game's type of session -> the number of F1 23, from which today's firmware chooses its page.
SESSION_TYPES = {0: 1, 1: 5, SESSION_RACE: 10, 3: 13, 4: 13}

#: The lights begin at this share of the highest engine speed in %, and are all on at the other.
REV_FROM, REV_TO = 80, 98
REV_LEDS = 15

FUEL_LAPS = 3
"""The use per lap is the middle one of so many laps."""

#: What the recorder saves at the start of a drive, besides the state.
FILES = frozenset({RACE_INI, ASSISTS_INI, UI_CAR, UI_TRACK})
#: How long copies wait for the start of their recording, and how often it is looked for.
MAX_HELD = 625
LOOK_AGAIN_S = 5.0

#: ``AcDrive`` wants to know when a recording began. Nothing here depends on it.
_NO_TIME = datetime.fromtimestamp(0, UTC)

FirstRecords = Callable[[int], list[bytes]]


def first_records(paths: Paths, uid: int) -> list[bytes]:
    """The state and the files at the start of each recording of a drive, oldest first."""
    found: list[bytes] = []
    for path in layout.raw_logs(paths):
        if not path.name.split(".f1raw")[0].endswith(f"_{uid}"):
            continue
        with open_raw(path) as handle:
            for record in iter_records(handle):
                if decode_header(record.payload).packet_id == AC_COPY:
                    break
                found.append(record.payload)
    return found


@cache
def _prepare() -> None:
    """The first trace of a process takes about 100 ms longer, which would delay the wheel at the
    first finish line. So an empty one is made before."""
    samples = TraceBuilder()
    for frame, metre in enumerate((0.0, 5.0, 10.0), 1):
        samples.on_lap_data(frame, 1, metre, metre * 20, 0)
        samples.on_telemetry(frame, *(0.0,) * 7)
    trace = samples.build(1, 10, 200)
    times_by_metre(trace["distance_m"], trace["time_ms"])


# ---------------------------------------------------------------------------- what differs

#: Field of ``compare.AC_CONTEXT_FIELDS`` -> what it is called, and how its value is written.
_DIFFERENCES: dict[str, tuple[str, Callable[[object], str]]] = {
    "session_type_name": ("type of session", lambda v: str(v).lower()),
    "formula": ("car", str),
    "assists_summary": ("assists", str),
    "tyre": ("tyre", str),
    "tyre_age_laps": ("tyre age", lambda v: f"{v} lap" if v == 1 else f"{v} laps"),
    "tyre_wear_start_pct": ("tyre wear at the start", lambda v: f"{v} %"),
    "fuel_in_tank_start": ("fuel at the start", lambda v: f"{v:.1f} L"),
    "weather_name": ("weather", str),
    "air_temp_c": ("air", lambda v: f"{v} °C"),
    "track_temp_c": ("track", lambda v: f"{v} °C"),
    "grip": ("grip", lambda v: f"{100 * v:.0f} %"),
    "ai_difficulty": ("AI level", str),
}


def differences(now: dict, then: dict) -> tuple[str, ...]:
    """What isn't the same on both laps, in plain words. The rule is the one of the Compare page,
    and the form the one of F1 23 (``rdc.live.engine.differences``)."""
    found = []
    for name in differing_fields(now, then):
        if name == "ai_difficulty" and not (now[name] and then[name]):
            continue  # without other cars there is none, which the type of session says
        old, new = then[name], now[name]
        if name == "assists_summary":
            old, new = _other_assists(old, new)
        what, words = _DIFFERENCES[name]
        old, new = ("not known" if value is None else words(value) for value in (old, new))
        found.append(f"{what}: {old}, now {new}")
    return tuple(found)


def _other_assists(old: str, new: str) -> tuple[str, str]:
    """Only those of the eight that aren't the same."""
    pairs = list(zip(old.split(", "), new.split(", "), strict=False))
    if old.count(", ") != new.count(", "):  # of one drive, they aren't known
        return old, new
    return tuple(", ".join(pair[side] for pair in pairs if pair[0] != pair[1]) for side in (0, 1))


# ---------------------------------------------------------------------------- values


@dataclass(frozen=True)
class Fuel:
    litres: float | None
    per_lap: float | None
    laps: float | None
    """For how many laps it lasts."""
    spare: float | None
    """In a race: laps more than needed to the finish. Below 0, so many are missing."""
    off: bool | None
    """Whether the use of fuel is switched off in the game."""


NO_FUEL = Fuel(None, None, None, None, None)


@dataclass(frozen=True)
class FinishedLap:
    """A lap that just ended, for the coach. The engine doesn't keep its trace."""

    drive: AcDrive
    session: Session
    row: Lap
    """As the library will have it."""
    lap: DrivenLap
    trace: dict[str, np.ndarray] | None
    reference: ReferenceLap | None
    """The one while the lap was driven, also if this lap is the best one now."""


@dataclass(frozen=True)
class SessionInfo:
    """For the window of the recorder."""

    track_name: str


def _whole(value: float) -> int | None:
    return round(value) if math.isfinite(value) else None


def rev_lights(rpm: int, max_rpm: int) -> tuple[int | None, int | None]:
    """The level in % and the lights, the first one on the left. The game's highest speed is the
    engine's, and it is passed by up to 10 %, so the lights are all on a little before."""
    if max_rpm <= 0:
        return None, None
    # In whole numbers, or the share would be a hair below 1 where all lights have to be on.
    share = (100 * rpm - REV_FROM * max_rpm) / ((REV_TO - REV_FROM) * max_rpm)
    share = min(max(share, 0.0), 1.0)
    return round(100 * share), (1 << int(REV_LEDS * share)) - 1


_TYRE_CODE = re.compile(r"\(([!-~]{1,4})\)\s*$")


def tyre_code(name: str) -> str | None:
    """ "Slick Medium (M)" -> "M". None if the name has none that fits into 4 characters."""
    found = _TYRE_CODE.search(name)
    return found[1] if found else None


def _ascii(name: str) -> str:
    """ "Nürburgring" -> "Nurburgring": the wheel has only these letters."""
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")


NO_WHEEL = WheelData(None, None, None, None, None, None)


# ---------------------------------------------------------------------------- the engine


class AcEngine:
    game = 1
    """The number of Assetto Corsa on the wheel (wheel-interface.md, section 3)."""

    def __init__(
        self,
        past_reference: AcReferenceProvider | None = None,
        first_records: FirstRecords | None = None,
        *,
        lookup_in_background: bool = False,
    ) -> None:
        self._past_reference = past_reference
        self._first_records = first_records
        # As for F1 23: live, nothing may stall the wheel; a replay stays deterministic.
        self._worker = (
            ThreadPoolExecutor(1, thread_name_prefix="ac-lookup") if lookup_in_background else None
        )
        self.on_lap: Callable[[FinishedLap], None] = lambda _done: None
        """Called at the end of each lap, by the thread that feeds. It has to be quick."""
        self._nobody = LiveEngine()  # never gets a packet, so all its frames are inactive
        self.session_changed = True
        self._reset(0)
        _prepare()

    def _reset(self, uid: int) -> None:
        """Another drive: nothing of the last one stays."""
        self.uid = uid
        self.drive = AcDrive(_NO_TIME)
        self.copy: Copy | None = None
        """The newest one."""
        self.heard_at: float | None = None
        self.driven_at: float | None = None
        """The last copy while driving. Before that, the first one of a pause: the values are at
        least as old."""
        self._driven = False
        self.session: SessionInfo | None = None
        self.laps: list[Lap] = []
        """The finished ones, as the library will have them."""
        self.driven_line: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
        """Metre, x and z of the first full lap without the pits, for a map (design 5.5)."""
        self.best: ReferenceLap | None = None
        self.reference: ReferenceLap | None = None
        self.past: ReferenceLap | None = None

        self._past_key: tuple[int, int, str] | None = None
        self._past_lookup: Future | None = None
        self._start_lookup: Future | None = None
        self._look_at = -math.inf
        self._held: deque[Record] = deque(maxlen=MAX_HELD)
        self._starting = True
        """The copies wait, because the start of the recording isn't there."""
        self._lost = False
        """The last copy had no place in the drive, so its lap isn't known."""
        self._warned = False

        self._lap: DrivenLap | None = None
        self._lap_had_car = False
        self._laps_done = 0
        self._before_line = False
        """The car starts behind the line and hasn't crossed it yet."""
        self._driven_laps = 0.0
        """Finished laps and the part of the one now. Below 0 before the line."""
        self._used: deque[float] = deque(maxlen=FUEL_LAPS)
        self.session_changed = True

    def _warn(self, what: str) -> None:
        """Once per drive: a copy comes 62 times per second."""
        if not self._warned:
            self._warned = True
            log.warning("%s (drive %s)", what, self.uid, exc_info=True)

    # ------------------------------------------------------------------ input

    def feed(self, payload: bytes, now: float) -> bool:
        """Take one record. True for a copy in which the car is driven."""
        try:
            header = decode_header(payload)
        except struct.error:
            return False
        if header.packet_format != AC_FORMAT or header.session_uid == 0:
            return False
        if default_registry.get(header.dispatch_key) is None:
            return False  # an unknown version of the memory, or a record of a newer recorder
        if header.session_uid != self.uid:
            self._reset(header.session_uid)
        try:
            if header.packet_id == AC_COPY:
                copy = CopyCodec.decode(payload)
            elif header.packet_id in (AC_STATE, AC_FILE):
                self.drive.feed([Record(now, payload)])
                self._on_start()
        except (ValueError, struct.error):
            self._warn("a record can't be read")
            return False
        self.heard_at = now
        if header.packet_id != AC_COPY:
            return False

        before, self.copy = self.copy, copy
        if before is None or before.graphics.session != copy.graphics.session:
            self.session_changed = True
        live = copy.graphics.status == STATUS_LIVE
        self._driven |= live
        if live or self.driven_at is None:
            self.driven_at = now
        self._look(now)
        if self._starting:
            self._held.append(Record(now, payload))
        else:
            self._follow(Record(now, payload))
        return live

    def _submit(self, work: Callable, *args: object) -> Future:
        if self._worker is not None:
            return self._worker.submit(work, *args)
        done: Future = Future()
        try:
            done.set_result(work(*args))
        except Exception as exc:
            done.set_exception(exc)
        return done

    def _look(self, now: float) -> None:
        """Finds the start of the recording if it isn't there, and lets the copies go on."""
        if not self._starting:
            return
        complete = self.drive.static is not None and self.drive.files.keys() >= FILES
        if not complete and self._first_records is not None:
            if self._start_lookup is None:
                if now < self._look_at:
                    return
                self._start_lookup = self._submit(self._first_records, self.uid)
            if not self._start_lookup.done():
                return
            lookup, self._start_lookup = self._start_lookup, None
            self._look_at = now + LOOK_AGAIN_S
            self._take_start(lookup, now)
        if self.drive.static is None:
            return
        self._starting = False
        while self._held:
            self._follow(self._held.popleft())

    def _take_start(self, lookup: Future, now: float) -> None:
        if (exc := lookup.exception()) is not None:
            log.warning("the start of the recording can't be read: %s", exc)
            return
        try:
            self.drive.feed(Record(now, payload) for payload in lookup.result())
        except (ValueError, struct.error):
            self._warn("the start of the recording can't be read")
        self._on_start()

    def _on_start(self) -> None:
        """A state or a file came: the circuit has a name, and earlier laps can be looked for."""
        static = self.drive.static
        if static is None:
            return
        track, track_layout = static.text("track"), static.text("track_configuration")
        session = SessionInfo(track_name(self.drive.files.get(UI_TRACK, b""), track, track_layout))
        if session != self.session:
            self.session, self.session_changed = session, True
        if self._past_key is None and self._past_reference is not None:
            try:
                car = car_number(static.text("car_model"))
                self._past_key = track_number(track, track_layout), car, str(self.uid)
            except Exception:  # two circuits or cars with the same number
                self._warn("no earlier lap can be looked for")
                return
            self._past_lookup = self._submit(self._past_reference, *self._past_key)

    # ------------------------------------------------------------------ laps

    def _follow(self, record: Record) -> None:
        try:
            self.drive.feed([record])
            self._lost = False
            self._after_copy()
        except Exception:
            self._lost = True
            self._warn("a copy has no place in the drive")

    def _after_copy(self) -> None:
        drive = self.drive
        if drive.laps_done != self._laps_done:
            self._laps_done = drive.laps_done
            self._on_finished_lap(drive.laps.get(drive.laps_done))
        lap = drive.current
        if lap is None:  # a race has reached its finish
            self._lap = self.reference = None
            return
        self._on_position(lap)
        if self._past_lookup is not None and self._past_lookup.done():
            lookup, self._past_lookup = self._past_lookup, None
            self.past = None if lookup.exception() else lookup.result()
            if self.reference is None:
                self.reference = self._compared(self.past, lap)
        if lap is not self._lap or lap.has_car != self._lap_had_car:
            self._lap, self._lap_had_car = lap, lap.has_car
            self.reference = self._compared(self.best or self.past, lap)

    def _on_position(self, lap: DrivenLap) -> None:
        drive = self.drive
        if drive.distance is None or not drive.track_length_m:
            return
        share = drive.distance / drive.track_length_m
        # The first copies can still have the position of the drive before, so it's looked at again.
        if lap is not self._lap or drive.driven_s * 1000 < HOLE_MS:
            self._before_line = share > 0.5 and (lap.from_start or lap.number == 1)
        elif share < 0.5:
            self._before_line = False
        if not drive.at_the_line:
            self._driven_laps = drive.laps_done + share - self._before_line

    def _on_finished_lap(self, lap: DrivenLap | None) -> None:
        if lap is None:
            return
        session, row = rows_now(self.drive, lap)
        self.laps.append(row)
        then = self.drive.current
        if lap.recorded and not (lap.pit_box or lap.pit_lane) and then and then.has_car:
            # From line to line. ``fuel_used`` leaves out what was used between the last copy of
            # a lap and the first one of the next, which adds up over the range.
            self._used.append(lap.fuel_start - then.fuel_start)
        trace, lap.trace = lap.trace, None  # several MB that nobody needs again
        self.on_lap(FinishedLap(self.drive, session, row, lap, trace, self.reference))
        if self.driven_line is None and trace is not None and lap.recorded and not (
            lap.pit_box or lap.pit_lane
        ):
            self.driven_line = trace["distance_m"], trace["x"], trace["z"]
        if not row.counts or trace is None:
            return
        if self.best is None or row.lap_time_ms < self.best.lap_time_ms:
            self.best = ReferenceLap(
                REF_SESSION,
                row.lap_time_ms,
                times_by_metre(trace["distance_m"], trace["time_ms"]),
                f"lap {lap.number} of this drive",
                session_uid=str(self.uid),
                lap_number=lap.number,
                context=self._context(lap),
                sectors_ms=row.sectors_ms,
            )

    def _context(self, lap: DrivenLap) -> dict:
        """The conditions of a lap of this drive, as the Compare page would have them."""
        session, row = (vars(part) for part in rows_now(self.drive, lap))
        words = {"car_type_name": session["car_name"]}
        if not session["assists_known"]:
            words["assists_summary"] = catalog.ASSISTS_NOT_KNOWN
        return context_of(session | words, row)

    def _compared(self, ref: ReferenceLap | None, lap: DrivenLap) -> ReferenceLap | None:
        """The same lap, with what differs from the lap now."""
        if ref is None or ref.context is None:
            return ref
        return replace(ref, differs=differences(self._context(lap), ref.context))

    # ------------------------------------------------------------------ state

    def active(self, now: float) -> bool:
        return self.copy is not None and now - self.heard_at <= SESSION_TIMEOUT_S

    def driving(self, now: float) -> bool:
        return self._driven and now - self.driven_at <= SESSION_TIMEOUT_S

    def _lap_now(self) -> DrivenLap | None:
        """The lap being driven, or None if it isn't known or the race is over."""
        return None if self._starting or self._lost else self.drive.current

    def _car(self) -> Physics | None:
        """For the first 0.23 s of a drive there is no car, and all its values are 0."""
        if self.copy is None or not any(self.copy.physics.tyre_pressure):
            return None
        return self.copy.physics

    @property
    def car_now(self) -> Physics | None:
        """The values of the car, or None as long as there is no car."""
        return self._car()

    @property
    def current_lap(self) -> DrivenLap | None:
        """The lap being driven, or None if it isn't known or the race is over."""
        return self._lap_now()

    @property
    def _in_pit(self) -> bool:
        graphics = self.copy.graphics
        return bool(graphics.is_in_pit or graphics.is_in_pit_lane)

    def lap_now(self) -> tuple[bool, str | None]:
        """Whether this lap still counts, or why not. (False, None): there is none."""
        lap = self._lap_now()
        if lap is None:
            return False, None
        return evaluate_ac(
            session_category=session_category(self.drive.first.session),
            lap_number=lap.number,
            lap_time_ms=1,  # it will get one
            recorded=lap.from_start and not lap.hole,
            in_pit=lap.pit_box or lap.pit_lane,
            off_track_ms=lap.off_track_ms,
        )

    def delta_ms(self) -> int | None:
        """Lap clock minus the time of the reference lap at the same metre."""
        lap, distance = self._lap_now(), self.drive.distance
        if lap is None or distance is None or self.reference is None:
            return None
        # At the line, for one copy, the position is new and the lap clock isn't.
        if self._in_pit or self._before_line or lap.past_line_ms is not None:
            return None
        then = self.reference.time_at(distance)
        return None if then is None else round(self.copy.graphics.current_time_ms - then)

    def fuel(self) -> Fuel:
        car, static = self._car(), self.drive.static
        litres = car.fuel if car is not None and math.isfinite(car.fuel) else None
        if static is None:
            return replace(NO_FUEL, litres=litres)
        off = static.aid_fuel_rate == 0
        per_lap = median(self._used) if self._used and not off else None
        if per_lap is not None and per_lap <= 0:
            per_lap = None
        if litres is None or per_lap is None or self._lap_now() is None:
            return Fuel(litres, per_lap, None, None, off)
        laps, spare = litres / per_lap, None
        if self.drive.is_race and self.drive.first.number_of_laps > 0:
            spare = laps - (self.drive.first.number_of_laps - self._driven_laps)
        return Fuel(litres, per_lap, laps, spare, off)

    # ------------------------------------------------------------------ frames

    def fast_frame(self, now: float) -> FastFrame:
        if not self.active(now):
            return self._nobody.fast_frame(now)
        graphics, car, drive = self.copy.graphics, self._car(), self.drive
        lap, ref, delta = self._lap_now(), self.reference, self.delta_ms()
        finished = drive.finished and not self._lost
        rev_pct = rev_leds = None
        if car is not None and drive.static is not None:
            rev_pct, rev_leds = rev_lights(car.rpm, drive.static.max_rpm)
        distance = drive.distance if lap is not None and not self._before_line else None
        race = graphics.session == SESSION_RACE
        return FastFrame(
            session_active=True,
            # What the game says about it was never seen in a car that has it (design 6).
            drs_open=False,
            drs_available=False,
            pit_limiter=car is not None and bool(car.pit_limiter),
            in_pit=self._in_pit,
            lap_counts=self.lap_now()[0],
            delta_valid=delta is not None,
            data_age_ms=round((now - self.driven_at) * 1000),
            gear=None if car is None else car.gear - 1,
            speed_kph=None if car is None else _whole(car.speed_kmh),
            rpm=None if car is None else car.rpm,
            rev_pct=rev_pct,
            rev_leds=rev_leds,
            position=None,  # the game changes it at the line only (decision 7)
            lap=lap.number if lap is not None else drive.laps_done if finished else None,
            # A race by time has no number of laps. 0 would say that it is a practice.
            total_laps=(graphics.number_of_laps or None) if race else 0,
            lap_time_ms=None if lap is None else graphics.current_time_ms,
            delta_ms=delta,
            predicted_ms=None if delta is None else ref.lap_time_ms + delta,
            reference=REF_NONE if ref is None else ref.kind,
            lap_distance_m=None if distance is None else round(distance),
            sector=None if lap is None else graphics.current_sector,
            brake_bias_pct=None if car is None else _whole(100 * car.brake_bias),
        )

    def car_frame(self, now: float) -> CarFrame:
        if not self.active(now):
            return self._nobody.car_frame(now)
        graphics, car, static = self.copy.graphics, self._car(), self.drive.static
        fuel = self.fuel()
        return CarFrame(
            session_active=True,
            race=graphics.session == SESSION_RACE,
            wheels=(NO_WHEEL,) * 4 if car is None else tuple(_wheel(car, i) for i in range(4)),
            fuel_laps=fuel.spare,
            fuel_kg=None,
            battery_pct=None,
            ers_mode=None,
            gap_ahead_ms=None,
            gap_ahead_trend=0,
            gap_behind_ms=None,
            gap_behind_trend=0,
            tyre_compound=None,
            tyre_age_laps=None if self._lap_now() is None else self.drive.tyre_age,
            game=self.game,
            fuel_l=fuel.litres,
            fuel_range_laps=fuel.laps,
            grip_pct=_whole(100 * graphics.surface_grip),
            surfaces_c=None if car is None else tuple(_surface(car, i) for i in range(4)),
            tyre_code=tyre_code(graphics.text("tyre_compound")),
            air_c=None if car is None else _whole(car.air_temp),
            track_c=None if car is None else _whole(car.road_temp),
            car_has=None
            if static is None
            else bool(static.has_drs) | bool(static.has_ers or static.has_kers) << 1,
        )

    def session_frame(self, now: float) -> SessionFrame:
        self.session_changed = False
        if not self.active(now):
            return self._nobody.session_frame(now)
        return SessionFrame(
            session_active=True,
            track_id=None,  # the numbers belong to F1 23
            session_type=SESSION_TYPES.get(self.copy.graphics.session),
            track_name=_ascii(self.session.track_name) if self.session else "",
            game=self.game,
        )


def _wheel(car: Physics, i: int) -> WheelData:
    pressure = car.tyre_pressure[i]
    return WheelData(
        inner_c=_whole(car.tyre_core_temp[i]),
        surface_c=_whole(car.tyre_temp_middle[i]),
        brake_c=None,  # the game doesn't simulate it
        wear_pct=_whole(100 - car.tyre_wear[i]),
        status=None,  # the right range isn't known
        pressure_psi=pressure if math.isfinite(pressure) else None,
    )


def _surface(car: Physics, i: int) -> tuple[int | None, int | None, int | None]:
    return (
        _whole(car.tyre_temp_inner[i]),
        _whole(car.tyre_temp_middle[i]),
        _whole(car.tyre_temp_outer[i]),
    )
