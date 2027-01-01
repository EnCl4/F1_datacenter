"""Live state for the wheel feed (feature 004, research R3-R8).

Fed raw datagrams as they arrive, it keeps the current picture of the player's car and
session and produces wheel frames on demand. It deliberately reuses ingest's own rules --
the codecs, lap validity (``ingest.validity.evaluate``) and per-metre resampling
(``ingest.traces.TraceBuilder``) -- so a lap counts live by exactly the rule it counts by
afterwards (constitution principle VI), and the live delta is measured on the same
one-metre grid as the Compare page (principle V).

The engine has no clock of its own: every call takes ``now``. Live, that is wall time;
in replay it is the recording's own timestamps, which is what makes a replay
deterministic (SC-006).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from types import SimpleNamespace

import numpy as np

from rdc.analysis.compare import differing_fields
from rdc.ingest.laps import assists_summary
from rdc.ingest.traces import GAP_THRESHOLD_M, TraceBuilder
from rdc.ingest.validity import evaluate
from rdc.live.frames import CarFrame, FastFrame, SessionFrame, WheelData
from rdc.wire.f1_2023.car_damage import CarDamageCodec
from rdc.wire.f1_2023.car_status import CarStatusCodec
from rdc.wire.f1_2023.car_telemetry import CarTelemetryCodec
from rdc.wire.f1_2023.enums import visual_compound_name
from rdc.wire.f1_2023.lap_data import LapDataCodec
from rdc.wire.f1_2023.session import SessionCodec, decode_marshal_zones
from rdc.wire.header import HEADER_SIZE, MAX_CARS, decode_header

REF_NONE, REF_SESSION, REF_PAST = 0, 1, 2
TREND_UNKNOWN, TREND_CLOSING, TREND_STABLE, TREND_GROWING = 0, 1, 2, 3

#: Data older than this means no session is running (menus, paused, game closed).
SESSION_TIMEOUT_S = 2.0
TREND_WINDOW_S = 5.0
TREND_DEADBAND_MS = 50.0
ERS_CAPACITY_J = 4_000_000.0

#: Visual compound id -> (frame code, tyre family used for windows and references).
COMPOUNDS = {16: (0, "dry"), 17: (1, "dry"), 18: (2, "dry"), 7: (3, "inter"), 8: (4, "wet")}
WHEELS = ("fl", "fr", "rl", "rr")

YELLOW = 3
_ONLY_TIMES = (math.nan,) * 7


def yellow_ahead_m(
    zones: tuple[tuple[float, int], ...], distance: float, track_length: int
) -> int | None:
    """Metres to the start of the next yellow marshal zone ahead, 0 inside one, None if no
    zone is yellow (or position is unknown). Blue zone flags concern other cars and are
    ignored here; the player's own blue flag comes from CarStatus."""
    if not zones or track_length <= 0 or distance < 0:
        return None
    here = (distance % track_length) / track_length
    current = max((i for i, (start, _) in enumerate(zones) if start <= here),
                  default=len(zones) - 1)  # before the first zone start = the last zone
    if zones[current][1] == YELLOW:
        return 0
    ahead = [((start - here) % 1.0) * track_length for start, flag in zones if flag == YELLOW]
    return round(min(ahead)) if ahead else None


#: Default core-temperature windows, °C (research R8). Starting points, not published by
#: the game -- override them in wheel.json.
DEFAULT_TYRE_WINDOWS = {"dry": (85.0, 110.0), "inter": (60.0, 95.0), "wet": (45.0, 80.0)}


def times_by_metre(distance_m, time_ms) -> np.ndarray:
    """A trace's times with metre ``i`` at index ``i``; NaN where the time isn't known.

    A row of a trace isn't its metre: many laps have no row for the metre or two just before
    the line. Such a short hole is filled from the rows on both sides, as the trace itself is
    between two samples, or the delta would vanish right before the line. A recording gap
    stays a gap.
    """
    metres = np.asarray(distance_m, dtype=float).astype(int)
    times = np.asarray(time_ms, dtype=float)
    by_metre = np.full(int(metres[-1]) + 1, np.nan)
    by_metre[metres] = times
    for i in np.flatnonzero(np.diff(metres) > 1):
        a, b = metres[i], metres[i + 1]
        if b - a <= GAP_THRESHOLD_M:
            by_metre[a + 1 : b] = np.linspace(times[i], times[i + 1], b - a + 1)[1:-1]
    return by_metre


@dataclass(frozen=True)
class ReferenceLap:
    """A lap the delta is measured against: elapsed time at each whole metre."""

    kind: int
    lap_time_ms: int
    time_ms: np.ndarray  # index = metre; NaN inside recording gaps
    label: str = ""
    date: str = ""  # YYYY-MM-DD, on this computer's calendar; empty for this drive
    session_uid: str = ""
    lap_number: int | None = None
    context: dict | None = None  # the fields of ``compare.CONTEXT_FIELDS``
    differs: tuple[str, ...] = ()  # what isn't as on the lap now, in plain words
    sectors_ms: list[int | None] | None = None  # only Assetto Corsa: each sector of the circuit

    def time_at(self, distance: float) -> float | None:
        if distance < 0 or len(self.time_ms) < 2:
            return None
        i = int(distance)
        if i >= len(self.time_ms) - 1:
            # Only a trace that reaches the line ends with the lap time. After the end of a
            # shorter one the time isn't known.
            finished = abs(self.time_ms[-1] - self.lap_time_ms) < 1
            return float(self.lap_time_ms) if finished else None
        a, b = self.time_ms[i], self.time_ms[i + 1]
        if math.isnan(a) or math.isnan(b):
            return None
        return float(a + (b - a) * (distance - i))


#: The game's short names of session types, as the library pages write them.
SESSION_TYPE_WORDS = {
    "P1": "practice 1", "P2": "practice 2", "P3": "practice 3", "Short P": "short practice",
    "Q1": "qualifying 1", "Q2": "qualifying 2", "Q3": "qualifying 3",
    "Short Q": "short qualifying", "OSQ": "one-shot qualifying",
    "Race": "race", "Race 2": "race 2", "Race 3": "race 3", "Time Trial": "time trial",
}
#: Context field -> what it is called, and how its value is written.
_DIFFERENCES: dict[str, tuple[str, Callable[[object], str]]] = {
    "session_type_name": ("type of session", lambda v: SESSION_TYPE_WORDS.get(v, str(v))),
    "formula": ("car type", str),
    "assists_summary": ("assists", str),
    "tyre": ("tyre", lambda v: str(v).lower()),
    "tyre_age_laps": ("tyre age", lambda v: f"{v} lap" if v == 1 else f"{v} laps"),
    "fuel_in_tank_start": ("fuel at the start", lambda v: f"{v:.1f} kg"),
    "weather_name": ("weather", str),
    "track_temp_c": ("track", lambda v: f"{v} °C"),
    "ai_difficulty": ("AI difficulty", str),
}


def differences(now: dict, then: dict) -> tuple[str, ...]:
    """What isn't the same on both laps, such as "tyre: medium, now soft". The rule is the one
    of the Compare page (constitution principle VI)."""
    found = []
    for name in differing_fields(now, then):
        if name == "ai_difficulty" and not (now.get(name) and then.get(name)):
            continue  # a time trial has no AI cars, which its type of session already says
        what, words = _DIFFERENCES[name]
        old, new = (words(c[name]) if c.get(name) is not None else "not known"
                    for c in (then, now))
        found.append(f"{what}: {old}, now {new}")
    return tuple(found)


#: (track_id, car type, assists_summary, tyre family, session_uid to exclude) -> past best lap
#: or None
PastReferenceProvider = Callable[[int, int, str, str, str], ReferenceLap | None]


@dataclass
class _LapFlags:
    number: int
    invalid: bool = False
    in_lap: bool = False
    out_lap: bool = False
    pit: bool = False
    safety_car: bool = False
    tyre_age: int | None = None  # at its start, as is the fuel
    fuel: float | None = None


class _Trend:
    def __init__(self) -> None:
        self.samples: deque[tuple[float, float]] = deque()

    def add(self, now: float, gap_ms: int | None) -> int:
        if gap_ms is None:
            self.samples.clear()
            return TREND_UNKNOWN
        self.samples.append((now, float(gap_ms)))
        while self.samples and now - self.samples[0][0] > TREND_WINDOW_S:
            self.samples.popleft()
        if now - self.samples[0][0] < TREND_WINDOW_S * 0.5:
            return TREND_UNKNOWN  # not enough history yet
        change = self.samples[-1][1] - self.samples[0][1]
        if change < -TREND_DEADBAND_MS:
            return TREND_CLOSING
        if change > TREND_DEADBAND_MS:
            return TREND_GROWING
        return TREND_STABLE


class LiveEngine:
    game = 0
    """The number of F1 23 on the wheel (spec 013, wheel-interface.md, section 3)."""

    def __init__(
        self,
        past_reference: PastReferenceProvider | None = None,
        tyre_windows: dict[str, tuple[float, float]] | None = None,
        *,
        lookup_in_background: bool = False,
    ) -> None:
        self.past_reference = past_reference
        # The library lookup takes 0.2-1.3 s (measured); live, it must not stall the wheel.
        # Replay and tests look up synchronously so their output stays deterministic.
        self._lookups = (ThreadPoolExecutor(1, thread_name_prefix="past-ref")
                         if lookup_in_background and past_reference else None)
        self.tyre_windows = {**DEFAULT_TYRE_WINDOWS, **(tyre_windows or {})}
        self._reset(None)
        self.last_packet_at: float | None = None

    def _reset(self, session_uid: int | None) -> None:
        self.session_uid = session_uid
        self.player = 0
        self.session = None          # SessionData
        self.lap = None              # LapData, player
        self._lap_packet: bytes | None = None
        self.telemetry = None        # CarTelemetryData
        self.status = None           # CarStatusData
        self.damage = None           # CarDamageData
        self.safety_car = 0
        self.zones: tuple[tuple[float, int], ...] = ()
        self.traces = TraceBuilder()
        self.flags: _LapFlags | None = None
        self.reference: ReferenceLap | None = None
        self.session_best: ReferenceLap | None = None
        self._past_key: tuple | None = None
        self._past: ReferenceLap | None = None
        self.trend_ahead, self.trend_behind = _Trend(), _Trend()
        self.session_changed = True
        self.laps_completed: list[tuple[int, int, bool]] = []  # (lap, time ms, counts)

    # ------------------------------------------------------------------ input

    def feed(self, payload: bytes, now: float) -> bool:
        """Consume one datagram. Returns True when a telemetry frame for the player arrived,
        which is the moment to send a FAST frame."""
        if len(payload) < HEADER_SIZE:
            return False
        try:
            h = decode_header(payload)
        except Exception:
            return False
        if h.session_uid == 0:
            return False  # menus
        if h.session_uid != self.session_uid:
            self._reset(h.session_uid)
        self.last_packet_at = now
        self.player = h.player_car_index
        pid, frame = h.packet_id, h.frame_identifier
        live_frame = h.has_frame_counter

        if pid == 1 and len(payload) == SessionCodec.wire_size:
            data = SessionCodec.decode(payload)
            if self.session is None or data.track_id != self.session.track_id:
                self.session_changed = True
            self.session = data
            self.safety_car = data.safety_car_status
            self.zones = decode_marshal_zones(payload)
            self.reference = self._compared(self.reference)  # weather or tyres may be new
        elif pid == 2 and len(payload) == LapDataCodec.wire_size:
            self._on_lap_data(payload, frame, live_frame)
        elif pid == 6 and len(payload) == CarTelemetryCodec.wire_size:
            t = CarTelemetryCodec.decode_car(payload, self.player)
            self.telemetry = t
            if live_frame:
                self.traces.on_telemetry(frame, t.speed_kph, t.throttle, t.brake, t.steer,
                                         t.gear, t.engine_rpm, t.drs)
            return True
        elif pid == 7 and len(payload) == CarStatusCodec.wire_size:
            self.status = CarStatusCodec.decode_car(payload, self.player)
            if self.flags is not None and self.flags.fuel is None:
                self.flags.tyre_age = self.status.tyres_age_laps
                self.flags.fuel = self.status.fuel_in_tank
            self._drop_other_assists()
        elif pid == 10 and len(payload) == CarDamageCodec.wire_size:
            self.damage = CarDamageCodec.decode_car(payload, self.player)
        return False

    def sample(self, frame: int, lap: int, metre: float, clock_ms: int, sector: int) -> None:
        """Only for the times of the reference lap, from a LapData that isn't fed whole."""
        self.traces.on_lap_data(frame, lap, metre, clock_ms, sector)
        self.traces.on_telemetry(frame, *_ONLY_TIMES)

    def _on_lap_data(self, payload: bytes, frame: int, live_frame: bool) -> None:
        self._lap_packet = payload  # the other cars are read when somebody asks
        lap = LapDataCodec.decode_car(payload, self.player)
        previous = self.lap
        self.lap = lap
        number = lap.current_lap_num
        if number <= 0:
            return

        if self.flags is None or number != self.flags.number:
            if previous is not None and self.flags is not None and number == self.flags.number + 1:
                self._close_lap(self.flags, lap.last_lap_time_ms)
            self.flags = _LapFlags(number)
            self.reference = self._compared(self.session_best or self._past_reference())

        f = self.flags
        f.invalid |= bool(lap.current_lap_invalid)
        f.in_lap |= lap.is_in_lap
        f.out_lap |= lap.is_out_lap
        f.pit |= lap.pit_status != 0
        f.safety_car |= self.safety_car != 0
        if live_frame:
            self.traces.on_lap_data(frame, number, lap.lap_distance, lap.current_lap_time_ms,
                                    lap.sector)

    def _counts(self, f: _LapFlags, lap_time_ms: int | None) -> bool:
        category = self.session.session_category if self.session else "unknown"
        counts, _reason = evaluate(
            session_category=category, lap_number=f.number, lap_time_ms=lap_time_ms,
            valid=not f.invalid, is_in_lap=f.in_lap, is_out_lap=f.out_lap,
            pit_status=1 if f.pit else 0, under_safety_car=f.safety_car,
        )
        return counts

    def _close_lap(self, f: _LapFlags, lap_time_ms: int) -> None:
        """Lap ``f.number`` just ended. ``m_lastLapTimeInMS`` reported now is ITS time."""
        counts = lap_time_ms > 0 and self._counts(f, lap_time_ms)
        self.laps_completed.append((f.number, lap_time_ms, counts))
        if counts and (self.session_best is None or lap_time_ms < self.session_best.lap_time_ms):
            length = self.session.track_length if self.session else 0
            trace = self.traces.build(f.number, length, lap_time_ms)
            if trace is not None:
                self.session_best = ReferenceLap(
                    REF_SESSION, lap_time_ms,
                    times_by_metre(trace["distance_m"], trace["time_ms"]),
                    f"lap {f.number} of this drive",
                    session_uid=str(self.session_uid), lap_number=f.number,
                    context=self._context(f),
                )
        self.traces.discard(f.number)

    def _assists(self) -> str:
        return assists_summary(SimpleNamespace(
            session_data=self.session,
            traction_control=self.status.traction_control,
            anti_lock_brakes=self.status.anti_lock_brakes,
        ))

    def _context(self, f: _LapFlags | None) -> dict | None:
        """The conditions of a lap of this drive, named as in ``compare.CONTEXT_FIELDS``."""
        if f is None or self.session is None or self.status is None:
            return None
        s, st = self.session, self.status
        return {
            "session_type_name": s.session_type_name,
            "formula": s.formula,
            "assists_summary": self._assists(),
            "tyre": visual_compound_name(st.visual_tyre_compound),
            "tyre_age_laps": st.tyres_age_laps if f.tyre_age is None else f.tyre_age,
            "fuel_in_tank_start": st.fuel_in_tank if f.fuel is None else f.fuel,
            "weather_name": s.weather_name,
            "track_temp_c": s.track_temperature,
            "ai_difficulty": s.ai_difficulty,
        }

    def _compared(self, ref: ReferenceLap | None) -> ReferenceLap | None:
        """The same lap, with what differs from the lap now."""
        if ref is None or ref.context is None or (now := self._context(self.flags)) is None:
            return ref
        return replace(ref, differs=differences(now, ref.context))

    def _past_reference(self) -> ReferenceLap | None:
        if self.past_reference is None or self.session is None or self.status is None:
            return None
        family = COMPOUNDS.get(self.status.visual_tyre_compound, (None, "dry"))[1]
        key = (self.session.track_id, self.session.formula, self._assists(), family,
               str(self.session_uid))
        if key != self._past_key:
            self._past_key, self._past = key, None
            if self._lookups is None:
                self._past = self.past_reference(*key)
            else:
                future = self._lookups.submit(self.past_reference, *key)
                future.add_done_callback(lambda f, k=key: self._past_found(k, f))
        return self._past

    def _drop_other_assists(self) -> None:
        """The first CarStatus of a drive can name no assists although they are on (seen in a
        real race), and that search would stay for the whole lap. So a past lap goes as soon
        as the game names other assists, and ``fast_frame`` searches again."""
        if (self.reference is not None and self.reference.kind == REF_PAST
                and self.session is not None and self._past_key is not None
                and self._past_key[2] != self._assists()):
            self.reference = None

    def _past_found(self, key: tuple, future: Future) -> None:
        if future.exception() is None and key == self._past_key:
            self._past = future.result()

    # ------------------------------------------------------------------ state

    def active(self, now: float) -> bool:
        return (self.session is not None and self.last_packet_at is not None
                and now - self.last_packet_at <= SESSION_TIMEOUT_S)

    def driving(self, now: float) -> bool:
        """For F1 23 the same as ``active`` (spec 013, design 5.3)."""
        return self.active(now)

    def _gap(self, car) -> int | None:
        if car is None or not self.session or self.session.session_category != "race":
            return None
        gap = car.delta_to_car_in_front_ms
        return None if car.car_position <= 1 or gap == 0 or car.pit_status != 0 else gap

    def _car_behind(self):
        if self.lap is None:
            return None
        target = self.lap.car_position + 1
        cars = (LapDataCodec.decode_car(self._lap_packet, i) for i in range(MAX_CARS))
        return next((c for c in cars if c.car_position == target and c.result_status == 2), None)

    # ------------------------------------------------------------------ frames

    def fast_frame(self, now: float) -> FastFrame:
        if not self.active(now) or self.lap is None or self.telemetry is None:
            return FastFrame(
                session_active=False, drs_open=False, drs_available=False,
                pit_limiter=False, in_pit=False, lap_counts=False, delta_valid=False,
                data_age_ms=None, gear=None, speed_kph=None, rpm=None, rev_pct=None,
                rev_leds=None, position=None, lap=None, total_laps=None,
                lap_time_ms=None, delta_ms=None, predicted_ms=None, reference=REF_NONE,
                lap_distance_m=None, sector=None,
            )
        lap, t, st = self.lap, self.telemetry, self.status
        distance = lap.lap_distance
        delta = predicted = None
        if self.reference is None and self.session_best is None:
            # Tyre and assist data may arrive just after the lap starts; the lookup is
            # cached per (circuit, car type, assists, tyre family), so retrying here is cheap.
            self.reference = self._compared(self._past_reference())
        ref = self.reference
        if ref is not None and distance >= 0:
            ref_time = ref.time_at(distance)
            if ref_time is not None:
                delta = round(lap.current_lap_time_ms - ref_time)
                predicted = ref.lap_time_ms + delta
        counting = self.flags is not None and self._counts(self.flags, 1)
        return FastFrame(
            session_active=True,
            drs_open=bool(t.drs),
            drs_available=bool(st.drs_allowed) if st else False,
            pit_limiter=bool(st.pit_limiter_status) if st else False,
            in_pit=lap.pit_status != 0,
            lap_counts=counting,
            delta_valid=delta is not None,
            data_age_ms=round((now - self.last_packet_at) * 1000),
            gear=t.gear, speed_kph=t.speed_kph, rpm=t.engine_rpm,
            rev_pct=t.rev_lights_percent, rev_leds=t.rev_lights_bit_value,
            position=lap.car_position, lap=lap.current_lap_num,
            total_laps=self.session.total_laps if self.session else None,
            lap_time_ms=lap.current_lap_time_ms,
            delta_ms=delta, predicted_ms=predicted,
            reference=ref.kind if ref else REF_NONE,
            lap_distance_m=round(distance) if distance >= 0 else None,
            sector=lap.sector,
            fia_flag=st.vehicle_fia_flags if st and st.vehicle_fia_flags >= 0 else None,
            safety_car=self.safety_car if self.session else None,
            yellow_ahead_m=yellow_ahead_m(self.zones, distance,
                                          self.session.track_length if self.session else 0),
            brake_bias_pct=st.front_brake_bias if st else None,
        )

    def _wheel(self, w: str, family: str) -> WheelData:
        t, d = self.telemetry, self.damage
        inner = getattr(t, f"tyre_inner_temp_{w}") if t else None
        status = None
        if inner is not None:
            low, high = self.tyre_windows.get(family, DEFAULT_TYRE_WINDOWS["dry"])
            status = 0 if inner < low else 2 if inner > high else 1
        return WheelData(
            inner_c=inner,
            surface_c=getattr(t, f"tyre_surface_temp_{w}") if t else None,
            brake_c=getattr(t, f"brake_temp_{w}") if t else None,
            wear_pct=round(getattr(d, f"tyre_wear_{w}")) if d else None,
            status=status,
            pressure_psi=getattr(t, f"tyre_pressure_{w}") if t else None,
        )

    def car_frame(self, now: float) -> CarFrame:
        active = self.active(now)
        st = self.status if active else None
        code, family = COMPOUNDS.get(st.visual_tyre_compound, (None, "dry")) if st else (None, "dry")
        race = bool(active and self.session and self.session.session_category == "race")
        ahead = self._gap(self.lap) if active else None
        behind = self._gap(self._car_behind()) if active else None
        lap = self.lap if active else None
        wheels = tuple(self._wheel(w, family) if active else WheelData(None, None, None, None, None, None)
                       for w in WHEELS)
        return CarFrame(
            session_active=active, race=race, wheels=wheels,
            fuel_laps=st.fuel_remaining_laps if st else None,
            fuel_kg=st.fuel_in_tank if st else None,
            battery_pct=round(100 * st.ers_store_energy / ERS_CAPACITY_J) if st else None,
            ers_mode=st.ers_deploy_mode if st else None,
            gap_ahead_ms=ahead, gap_ahead_trend=self.trend_ahead.add(now, ahead),
            gap_behind_ms=behind, gap_behind_trend=self.trend_behind.add(now, behind),
            tyre_compound=code, tyre_age_laps=st.tyres_age_laps if st else None,
            engine_temp_c=self.telemetry.engine_temperature if active and self.telemetry else None,
            warnings=lap.total_warnings if lap else None,
            corner_cutting_warnings=lap.corner_cutting_warnings if lap else None,
            penalties_s=lap.penalties if lap else None,
            unserved_drive_through=lap.num_unserved_drive_through_pens if lap else None,
            unserved_stop_go=lap.num_unserved_stop_go_pens if lap else None,
        )

    def session_frame(self, now: float) -> SessionFrame:
        active = self.active(now)
        s = self.session if active else None
        self.session_changed = False
        return SessionFrame(
            session_active=active,
            track_id=s.track_id if s else None,
            session_type=s.session_type if s else None,
            track_name=s.track_name if s else "",
        )
