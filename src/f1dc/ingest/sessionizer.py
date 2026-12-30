"""T049 -- one pass over raw logs, producing per-session accumulations.

Two rules from the spec are enforced here:

* ``sessionUID == 0`` is discarded entirely (FR-007). Without it, menu navigation appears
  in the library as a phantom session -- the reference capture contains exactly such a
  block, 14 Event packets belonging to no session.
* A session that reached its natural end is distinguished from one abandoned or
  interrupted (FR-014), using the CHQF/SEND events and the FinalClassification packet.

A session whose recorder was restarted lies in several raw logs (feature 006). They are fed
in capture order, with ``start_recording`` called before each one after the first. The game
keeps its own session clock and lap numbers across them; only what belongs to a file -- its
wall clock and its loss -- is kept per file, in :class:`RecordingPart`.

Accumulation is incremental rather than buffering every packet: an hour of driving at
60 Hz is ~216 000 LapData samples, and only per-lap aggregates are actually needed.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timedelta

from f1dc.capture.loss import LossMeter
from f1dc.capture.rawlog import Record
from f1dc.ingest.car import OFF_TRACK, CarDataBuilder
from f1dc.ingest.traces import RestartWatch, TraceBuilder
from f1dc.wire.f1_2023 import UNDECODED_PACKET_IDS
from f1dc.wire.f1_2023.car_damage import CarDamageCodec, CarDamageData
from f1dc.wire.f1_2023.car_setups import CarSetupData, CarSetupsCodec
from f1dc.wire.f1_2023.car_status import CarStatusCodec, CarStatusData
from f1dc.wire.f1_2023.car_telemetry import CarTelemetryCodec
from f1dc.wire.f1_2023.event import EventCodec
from f1dc.wire.f1_2023.final_classification import (
    FinalClassificationCodec,
    FinalClassificationData,
)
from f1dc.wire.f1_2023.lap_data import LapData, LapDataCodec
from f1dc.wire.f1_2023.motion import MotionCodec
from f1dc.wire.f1_2023.participants import ParticipantsCodec
from f1dc.wire.f1_2023.session import SessionCodec, SessionData
from f1dc.wire.f1_2023.session_history import SessionHistoryCodec, SessionHistoryData
from f1dc.wire.f1_2023.tyre_sets import TyreSetsCodec
from f1dc.wire.header import decode_header
from f1dc.wire.registry import Registry, default_registry

LATE_START_LAP = 1
LATE_START_SECONDS = 30.0

SAFETY_CAR_OUT = (1, 2)
"""Full and virtual. Status 3, the formation lap, isn't a safety car."""

NO_SETUP = CarSetupData(*[0] * len(fields(CarSetupData)))
"""Every value 0: not a setup, so it isn't counted (design 008, 4.4)."""


class SetupCounter:
    """The setups sent during one lap.

    The game sends a wrong setup briefly, mostly at the start and at pit stops, so the lap's
    setup is the one sent most often (feature 008). The fuel load doesn't make a setup
    another one.
    """

    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        self._first: dict[CarSetupData, CarSetupData] = {}
        """Setup without its fuel load -> the first one received, which has it."""
        self._count: Counter[CarSetupData] = Counter()
        self._received_at: dict[CarSetupData, int] = {}

    def add(self, setup: CarSetupData) -> None:
        key = replace(setup, fuel_load=0.0)
        if key == NO_SETUP:
            return
        self._first.setdefault(key, setup)
        self._count[key] += 1
        self._received_at[key] = self._count.total()

    def most_frequent(self) -> CarSetupData | None:
        """The setup sent most often. Of two sent equally often, the one received last."""
        if not self._count:
            return None
        key = max(self._count, key=lambda k: (self._count[k], self._received_at[k]))
        return self._first[key]


@dataclass
class LapContext:
    """Everything observed about one lap while it was being driven."""

    lap_number: int
    first_seen: float
    last_seen: float

    pit_status: int = 0
    num_pit_stops: int = 0
    invalid: bool = False
    saw_in_lap: bool = False
    saw_out_lap: bool = False
    under_safety_car: bool = False
    car_position: int = 0
    penalties_s: int = 0
    corner_cutting_warnings: int = 0

    lap_time_from_lapdata: int | None = None
    """Captured at the transition to the next lap -- ``m_lastLapTimeInMS`` reported then
    belongs to THIS lap, not the one reporting it."""

    sector1_from_lapdata: int | None = None
    sector2_from_lapdata: int | None = None

    tyre_actual: int = 0
    tyre_visual: int = 0
    tyre_age: int = 0
    """Tyre age at the START of this lap. A drop against the previous lap is a pit stop,
    and is the evidence stints are derived from -- see laps.build_stints."""

    tyre_age_end: int = 0
    fuel_in_tank: float | None = None
    fuel_remaining_laps: float | None = None
    _status_seen: bool = False

    wear_rl: float | None = None
    wear_rr: float | None = None
    wear_fl: float | None = None
    wear_fr: float | None = None

    setups: SetupCounter = field(default_factory=SetupCounter)

    restarts: RestartWatch = field(default_factory=RestartWatch)
    _status_before_restart: bool = False

    def start_again(self) -> None:
        """Drop what belongs to an abandoned try of this lap (``RestartWatch``).

        Kept: what the game counts over the whole session (pit stops, penalties, warnings),
        and what the next packet replaces (position, tyres, fuel, wear), so that nothing is
        missing if that packet was lost.
        """
        self.pit_status = 0
        self.invalid = False
        self.saw_in_lap = False
        self.saw_out_lap = False
        self.under_safety_car = False
        self.sector1_from_lapdata = None
        self.sector2_from_lapdata = None
        self._status_before_restart = True
        self.setups.clear()


@dataclass
class RecordingPart:
    """What one raw log contributed to a session."""

    index: int
    """Position of the log in the order it was fed."""

    captured_at: datetime
    packets: int = 0
    last_offset: float = 0.0
    """Seconds from the log's first record to the last one of this session."""

    loss: LossMeter = field(default_factory=LossMeter)
    """One meter per log: a single one would read the time between logs as a burst of loss."""


@dataclass
class RawSession:
    """One session's worth of accumulated observations, ready to be turned into rows."""

    session_uid: int
    player_index: int

    session_data: SessionData | None = None
    history: SessionHistoryData | None = None
    classification: FinalClassificationData | None = None

    laps: dict[int, LapContext] = field(default_factory=dict)
    events: list[str] = field(default_factory=list)

    first_time: float | None = None
    last_time: float | None = None
    captured_at: datetime | None = None
    first_offset: float = 0.0
    """Seconds from the log's first record to the first one of this session."""


    parts: list[RecordingPart] = field(default_factory=list)
    """One per raw log this session appears in, in capture order."""

    started_late: bool = False
    menu_records: int = 0

    traction_control: int = 0
    anti_lock_brakes: int = 0

    game_version: str = ""
    packet_format: int = 0

    traces: TraceBuilder = field(default_factory=TraceBuilder)
    """Per-metre lap traces (feature 002), fed frame by frame."""

    car: CarDataBuilder = field(default_factory=CarDataBuilder)
    """Per-lap car data, excursions, field, timeline and events (feature 003)."""

    @property
    def loss_pct(self) -> float:
        """Loss over all recordings. The time between them is not loss: nothing recorded it."""
        lost = sum(part.loss.frames_lost for part in self.parts)
        expected = sum(
            part.loss.frames_seen + part.loss.burst_frames * part.loss.send_ratio
            for part in self.parts
        )
        return 100.0 * lost / expected if expected > 0 else 0.0

    @property
    def duration_s(self) -> float:
        if self.first_time is None or self.last_time is None:
            return 0.0
        return max(0.0, self.last_time - self.first_time)

    @property
    def ended_naturally(self) -> bool:
        return self.end_reason in ("chequered", "session_end")

    @property
    def end_reason(self) -> str:
        if self.classification is not None or "CHQF" in self.events:
            return "chequered"
        if "SEND" in self.events:
            return "session_end"
        if self.laps:
            return "abandoned"
        return "interrupted"

    def started_at(self) -> datetime | None:
        if self.captured_at is None:
            return None
        return self.captured_at + timedelta(seconds=self.first_offset)

    def ended_at(self) -> datetime | None:
        if not self.parts:
            return None
        last = self.parts[-1]
        return last.captured_at + timedelta(seconds=last.last_offset)


class Sessionizer:
    """Scans records and accumulates one :class:`RawSession` per real session."""

    def __init__(self, captured_at: datetime, registry: Registry | None = None) -> None:
        self.captured_at = captured_at
        self.registry = registry or default_registry
        self.sessions: dict[int, RawSession] = {}
        self.order: list[int] = []
        self.unknown: Counter = Counter()
        self.declared_undecoded: Counter = Counter()
        self.menu_records = 0
        self._safety_car = 0
        self._recording = 0
        self._recording_began: float | None = None

    def start_recording(self, captured_at: datetime) -> None:
        """The records that follow come from the next raw log, captured from this moment."""
        self.captured_at = captured_at
        self._recording += 1
        self._recording_began = None

    # ------------------------------------------------------------------ scanning

    def feed(self, records) -> list[RawSession]:
        for record in records:
            self._feed_one(record)
        return self.result()

    def result(self) -> list[RawSession]:
        return [self.sessions[uid] for uid in self.order]

    def _feed_one(self, record: Record) -> None:
        payload = record.payload
        # Timestamps count from the recorder's start, but `captured_at` is when this log was
        # opened, at its first record. A recorder left open for hours makes them differ.
        if self._recording_began is None:
            self._recording_began = record.timestamp
        offset = record.timestamp - self._recording_began
        try:
            header = decode_header(payload)
        except Exception:
            return

        if header.session_uid == 0:
            # Menu state. Never a library entry (FR-007).
            self.menu_records += 1
            return

        codec = self.registry.get(header.dispatch_key)
        if codec is None:
            # Packet types this build deliberately does not decode -- Motion, Participants,
            # CarTelemetry, MotionEx -- are not "unrecognised". They are declared, their
            # bytes are preserved, and a later feature will read them. Only a genuinely
            # unknown format or id is reportable under FR-017.
            if header.packet_id not in UNDECODED_PACKET_IDS or header.packet_format != 2023:
                self.unknown[header.dispatch_key] += 1
            else:
                self.declared_undecoded[header.packet_id] += 1
            return

        session = self.sessions.get(header.session_uid)
        if session is None:
            session = RawSession(
                session_uid=header.session_uid,
                player_index=header.player_car_index,
                captured_at=self.captured_at,
                first_offset=offset,
                packet_format=header.packet_format,
                game_version=header.game_version,
            )
            self.sessions[header.session_uid] = session
            self.order.append(header.session_uid)
            self._safety_car = 0

        if not session.parts or session.parts[-1].index != self._recording:
            session.parts.append(RecordingPart(self._recording, self.captured_at))
        part = session.parts[-1]
        part.packets += 1
        part.last_offset = offset
        # The session clock is read only from packets that carry a frame counter. The packets
        # the game sends as a session closes have zeroed counters, and in One-Shot Qualifying
        # they also report sessionTime as FLT_MAX (3.4e38) -- the owner's three OSQ sessions
        # showed durations of 3.4e38 seconds until this guard existed.
        if header.has_frame_counter and math.isfinite(header.session_time):
            if session.first_time is None:
                session.first_time = header.session_time
            session.last_time = max(session.last_time or 0.0, header.session_time)

        pid = header.packet_id
        if header.has_frame_counter:
            part.loss.observe(pid, header.frame_identifier)
        if pid == 2:
            self._on_lap_data(session, payload, header)
        elif pid == 0:
            self._on_motion(session, payload, header)
        elif pid == 6:
            self._on_telemetry(session, payload, header)
        elif pid == 1:
            self._on_session(session, payload, header)
        elif pid == 7:
            self._on_car_status(session, payload)
        elif pid == 10:
            self._on_car_damage(session, payload)
        elif pid == 5:
            self._on_setup(session, payload)
        elif pid == 11:
            self._on_history(session, payload)
        elif pid == 8:
            self._on_classification(session, payload)
        elif pid == 3:
            self._on_event(session, payload, header)
        elif pid == 4:
            session.car.participants = ParticipantsCodec.decode_active(payload)
        elif pid == 12:
            sets = TyreSetsCodec.decode(payload)
            if sets.car_idx == session.player_index:
                session.car.tyre_sets = sets

    # ------------------------------------------------------------------ handlers

    def _on_session(self, session: RawSession, payload: bytes, header) -> None:
        data = SessionCodec.decode(payload)
        session.car.on_session(data, header.session_time)
        if session.session_data is None:
            # Conditions at the start of the session are what the library reports.
            session.session_data = data
        self._safety_car = data.safety_car_status

    def _on_lap_data(self, session: RawSession, payload: bytes, header) -> None:
        has_frame = header.has_frame_counter

        lap = LapDataCodec.decode_car(payload, session.player_index)
        session.car.on_lap_data(lap, header.session_time)
        number = lap.current_lap_num
        if number <= 0:
            return
        if has_frame:
            session.traces.on_lap_data(
                header.frame_identifier, number, lap.lap_distance,
                lap.current_lap_time_ms, lap.sector,
                gap_ahead_ms=math.nan if lap.car_position == 1 else lap.delta_to_car_in_front_ms,
            )

        if not session.laps:
            session.started_late = (
                number > LATE_START_LAP or header.session_time > LATE_START_SECONDS
            )

        ctx = session.laps.get(number)
        if ctx is None:
            ctx = LapContext(
                lap_number=number,
                first_seen=header.session_time,
                last_seen=header.session_time,
            )
            session.laps[number] = ctx
            self._close_previous_lap(session, number, lap)

        self._accumulate_lap(ctx, lap, header.session_time)

    def _close_previous_lap(self, session: RawSession, number: int, lap: LapData) -> None:
        """Attribute ``m_lastLapTimeInMS`` to the lap it actually belongs to.

        The value reported during lap N is lap N-1's time. Getting this wrong produces a
        plausible, entirely wrong lap table -- it did, on the first analysis pass during
        design.
        """
        previous = session.laps.get(number - 1)
        if previous is None:
            return
        if lap.last_lap_time_ms > 0:
            previous.lap_time_from_lapdata = lap.last_lap_time_ms

    def _accumulate_lap(self, ctx: LapContext, lap: LapData, session_time: float) -> None:
        ctx.last_seen = session_time
        if ctx.restarts.drops(lap.current_lap_time_ms, lap.total_distance):
            ctx.start_again()
        ctx.pit_status = max(ctx.pit_status, lap.pit_status)
        ctx.num_pit_stops = max(ctx.num_pit_stops, lap.num_pit_stops)
        ctx.invalid = ctx.invalid or lap.is_invalid
        ctx.saw_in_lap = ctx.saw_in_lap or lap.is_in_lap
        ctx.saw_out_lap = ctx.saw_out_lap or lap.is_out_lap
        ctx.under_safety_car = ctx.under_safety_car or self._safety_car in SAFETY_CAR_OUT
        ctx.car_position = lap.car_position or ctx.car_position
        ctx.penalties_s = max(ctx.penalties_s, lap.penalties)
        ctx.corner_cutting_warnings = max(
            ctx.corner_cutting_warnings, lap.corner_cutting_warnings
        )
        if lap.sector1_ms:
            ctx.sector1_from_lapdata = lap.sector1_ms
        if lap.sector2_ms:
            ctx.sector2_from_lapdata = lap.sector2_ms

    def _on_motion(self, session: RawSession, payload: bytes, header) -> None:
        if not header.has_frame_counter:
            return
        m = MotionCodec.decode_car(payload, session.player_index)
        session.traces.on_motion(
            header.frame_identifier, m.g_force_lateral, m.g_force_longitudinal,
            m.world_position_x, m.world_position_z,
        )

    def _on_telemetry(self, session: RawSession, payload: bytes, header) -> None:
        if not header.has_frame_counter:
            return
        t = CarTelemetryCodec.decode_car(payload, session.player_index)
        session.car.on_telemetry(t)
        wheels = ("fl", "fr", "rl", "rr")
        extra = (
            *(getattr(t, f"tyre_surface_temp_{w}") for w in wheels),
            *(getattr(t, f"tyre_inner_temp_{w}") for w in wheels),
            *(getattr(t, f"brake_temp_{w}") for w in wheels),
            *(getattr(t, f"tyre_pressure_{w}") for w in wheels),
            1.0 if any(getattr(t, f"surface_type_{w}") in OFF_TRACK for w in wheels) else 0.0,
        )
        session.traces.on_telemetry(
            header.frame_identifier, t.speed_kph, t.throttle, t.brake, t.steer,
            t.gear, t.engine_rpm, t.drs, extra=extra,
        )

    def _on_car_status(self, session: RawSession, payload: bytes) -> None:
        status: CarStatusData = CarStatusCodec.decode_car(payload, session.player_index)
        # Traction control and ABS live only here, not in the Session packet.
        session.traction_control = status.traction_control
        session.anti_lock_brakes = status.anti_lock_brakes
        session.car.on_status(status)

        ctx = self._current_lap(session)
        if ctx is None:
            return
        if not ctx._status_seen or ctx._status_before_restart:
            ctx._status_seen = True
            ctx._status_before_restart = False
            ctx.tyre_actual = status.actual_tyre_compound
            ctx.tyre_visual = status.visual_tyre_compound
            ctx.tyre_age = status.tyres_age_laps
            ctx.fuel_in_tank = status.fuel_in_tank
            ctx.fuel_remaining_laps = status.fuel_remaining_laps
        ctx.tyre_age_end = status.tyres_age_laps

    def _on_car_damage(self, session: RawSession, payload: bytes) -> None:
        damage: CarDamageData = CarDamageCodec.decode_car(payload, session.player_index)
        session.car.on_damage(damage)
        ctx = self._current_lap(session)
        if ctx is None:
            return
        ctx.wear_rl = damage.tyre_wear_rl
        ctx.wear_rr = damage.tyre_wear_rr
        ctx.wear_fl = damage.tyre_wear_fl
        ctx.wear_fr = damage.tyre_wear_fr

    def _on_setup(self, session: RawSession, payload: bytes) -> None:
        ctx = self._current_lap(session)
        if ctx is not None:
            ctx.setups.add(CarSetupsCodec.decode_car(payload, session.player_index))

    def _on_history(self, session: RawSession, payload: bytes) -> None:
        history: SessionHistoryData = SessionHistoryCodec.decode(payload)
        session.car.history[history.car_idx] = history  # every car, for the field
        if history.car_idx == session.player_index:
            # Cumulative: the latest packet supersedes every earlier one.
            session.history = history

    def _on_classification(self, session: RawSession, payload: bytes) -> None:
        results = FinalClassificationCodec.decode_classified(payload)
        session.car.classification = results
        if session.player_index < len(results):
            session.classification = results[session.player_index]
        elif results:
            session.classification = results[0]

    def _on_event(self, session: RawSession, payload: bytes, header) -> None:
        event = EventCodec.decode(payload)
        session.car.on_event(event, header.session_time, session.player_index)
        code = event.code
        if not session.events or session.events[-1] != code:
            session.events.append(code)

    @staticmethod
    def _current_lap(session: RawSession) -> LapContext | None:
        if not session.laps:
            return None
        return session.laps[max(session.laps)]


def scan(records, captured_at: datetime, registry: Registry | None = None) -> list[RawSession]:
    """Convenience wrapper: scan an iterable of records into sessions."""
    sessionizer = Sessionizer(captured_at, registry)
    sessions = sessionizer.feed(records)
    for session in sessions:
        session.menu_records = sessionizer.menu_records
    return sessions
