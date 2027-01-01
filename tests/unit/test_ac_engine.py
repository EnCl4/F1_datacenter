"""Feature 013, T5 -- the wheel in Assetto Corsa: design 5.4, and wheel-interface.md, sections 4
and 5. Every drive here is made up; real ones aren't in the repository."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.capture.rawlog import Record, iter_records
from rdc.config import Paths
from rdc.ingest.pipeline import EXIT_OK, run_ingest
from rdc.ingest.validity import evaluate_ac
from rdc.live.ac import reference as ac_reference
from rdc.live.ac.engine import AcEngine, differences, first_records, rev_lights, tyre_code
from rdc.live.ac.reference import make_provider
from rdc.live.engine import REF_NONE, REF_PAST, REF_SESSION, LiveEngine
from rdc.live.frames import (
    TYPE_CAR,
    TYPE_FAST,
    TYPE_SESSION,
    CarFrame,
    FastFrame,
    StreamDecoder,
    WheelData,
)
from rdc.live.service import FrameScheduler
from rdc.live.switch import F1_FORMAT, GameSwitch, all_games
from rdc.store import catalog
from rdc.wire.ac import CopyCodec
from rdc.wire.ac.copy import SIZES
from rdc.wire.ac.graphics import STATUS_LIVE
from rdc.wire.header import (
    AC_COPY,
    AC_FORMAT,
    AC_LAYOUT_UNKNOWN,
    HEADER_SIZE,
    decode_header,
    pack_ac_header,
)
from tests import live_packets as make
from tests.ac_recording import STEP_S, AcRecording, race_ini, settings

LAP_MS, LENGTH = 15_000, 1000
RACE = {"session": 2, "number_of_laps": 5, "position": 7}
FUEL_ON = {"aid_fuel_rate": 1.0, "fuel": 30.0}


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


class Drive(AcRecording):
    """A made-up drive whose place on the circuit and use of fuel can be set."""

    place: float | None = None
    """Shown instead of that of the drive."""
    fuel_per_lap = 0.0

    def copy(self) -> None:
        g = self.game.graphics
        if self.place is not None:
            g.normalized_position = self.place
        if g.status == STATUS_LIVE:
            self.game.physics.fuel -= self.fuel_per_lap * STEP_S * 1000 / self.made_up.lap_ms
        super().copy()

    def take_time(self, *sectors_ms: int) -> None:
        """The next laps take so long."""
        self.made_up.sectors_ms, self.made_up.lap_ms = sectors_ms, sum(sectors_ms)


class Wheel:
    """An engine, and the wheel that gets its frames."""

    def __init__(self, engine: AcEngine | None = None) -> None:
        self.engine = engine or AcEngine()
        self.switch = GameSwitch({F1_FORMAT: LiveEngine(), AC_FORMAT: self.engine})
        self.now = 0.0
        self.frames: list[tuple[float, int, object]] = []
        decoder = StreamDecoder()
        self.scheduler = FrameScheduler(
            self.switch,
            lambda data: self.frames.extend((self.now, k, f) for k, _, f in decoder.feed(data)),
        )

    def get(self, record: Record) -> None:
        self.now = record.timestamp
        self.scheduler.on_packet(record.payload, record.timestamp)

    def play(
        self, records: list[Record], after: Callable[[Record], None] = lambda _r: None
    ) -> Wheel:
        for record in records:
            self.get(record)
            after(record)
        return self

    def wait(self, seconds: float) -> None:
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            self.scheduler.tick(self.now)

    def active(self, kind: int) -> list:
        return [frame for _, k, frame in self.frames if k == kind and frame.session_active]

    @property
    def fast(self) -> FastFrame:
        return self.engine.fast_frame(self.now)

    @property
    def car(self) -> CarFrame:
        return self.engine.car_frame(self.now)


def records_of(recording: AcRecording) -> list[Record]:
    recording._log.flush()
    return [record for log in recording.logs for record in iter_records(log)]


def ingest(paths: Paths) -> None:
    assert run_ingest(paths, compress_logs=False) == EXIT_OK


# ---------------------------------------------------------------- shift lights and names


def test_the_lights_begin_at_80_and_are_all_on_at_98_percent() -> None:
    """R2.6."""
    last = (0, 0)
    for top in (6_300, 7_000, 8_600, 18_000):
        last = (0, 0)
        for rpm in range(top * 110 // 100 + 1):
            pct, lights = rev_lights(rpm, top)
            if 100 * rpm <= 80 * top:
                assert (pct, lights) == (0, 0)
            elif 100 * rpm >= 98 * top:
                assert (pct, lights) == (100, 0x7FFF)
            else:
                assert lights < 0x7FFF
            assert pct >= last[0] and lights >= last[1]
            assert lights & (lights + 1) == 0, "not from the left"
            last = pct, lights
    assert rev_lights(7_000 * 89 // 100, 7_000) == (50, 0x7F)
    assert rev_lights(5_000, 0) == (None, None)


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Slick Medium (M)", "M"),
        ("Street 90S (ST) ", "ST"),
        ("Test (old) tyre (V2)", "V2"),
        ("Medium", None),
        ("", None),
        ("Long (ABCDE)", None),
        ("Other (Ä)", None),
        ("Open (M", None),
        ("Empty ()", None),
    ],
)
def test_the_short_name_of_a_tyre(name: str, code: str | None) -> None:
    assert tyre_code(name) == code


# ---------------------------------------------------------------- the values


VALUES = {
    "gear": 4, "rpm": 6_230, "speed_kmh": 187.6, "pit_limiter": 1, "brake_bias": 0.634,
    "tyre_core_temp": [81.4, 82.6, 83.4, 84.6], "tyre_temp_middle": [91.4, 92.6, 93.4, 94.6],
    "tyre_temp_inner": [71.0, 72.0, 73.0, 74.0], "tyre_temp_outer": [61.0, 62.0, 63.0, 64.0],
    "tyre_pressure": [24.61, 25.07, 26.5, 27.94], "tyre_wear": [99.4, 97.6, 88.0, 100.0],
    "fuel": 41.26, "air_temp": 25.6, "road_temp": 33.7, "surface_grip": 0.964,
    "tyre_compound": "Slick Medium (M)", "max_rpm": 7_000,
}  # fmt: skip


def test_the_values_are_those_of_the_copy(paths: Paths) -> None:
    """R2.3 and R2.4. The frames are read back from their bytes."""
    with Drive(paths, shows=VALUES) as recording:
        recording.drive(6)
        wheel = Wheel().play(records_of(recording))
        g = recording.game.graphics
        clock, place = g.current_time_ms, g.normalized_position
    fast = wheel.active(TYPE_FAST)[-1]
    assert fast == FastFrame(
        session_active=True, drs_open=False, drs_available=False, pit_limiter=True, in_pit=False,
        lap_counts=True, delta_valid=False, data_age_ms=0, gear=3, speed_kph=188, rpm=6_230,
        rev_pct=50, rev_leds=0x7F, position=None, lap=1, total_laps=0, lap_time_ms=clock,
        delta_ms=None, predicted_ms=None, reference=REF_NONE,
        lap_distance_m=round(place * LENGTH), sector=1, fia_flag=None, safety_car=None,
        yellow_ahead_m=None, brake_bias_pct=63,
    )  # fmt: skip
    assert wheel.active(TYPE_CAR)[-1] == CarFrame(
        session_active=True, race=False,
        wheels=(
            WheelData(81, 91, None, 1, None, 24.6), WheelData(83, 93, None, 2, None, 25.1),
            WheelData(83, 93, None, 12, None, 26.5), WheelData(85, 95, None, 0, None, 27.9),
        ),
        fuel_laps=None, fuel_kg=None, battery_pct=None, ers_mode=None, gap_ahead_ms=None,
        gap_ahead_trend=0, gap_behind_ms=None, gap_behind_trend=0, tyre_compound=None,
        tyre_age_laps=0, game=1, fuel_l=41.3, fuel_range_laps=None, grip_pct=96,
        surfaces_c=((71, 91, 61), (72, 93, 62), (73, 93, 63), (74, 95, 64)), tyre_code="M",
        air_c=26, track_c=34, car_has=0,
    )  # fmt: skip
    session = wheel.active(TYPE_SESSION)[-1]
    assert (session.track_id, session.session_type, session.game) == (None, 1, 1)
    assert session.track_name == "Test circuit"


@pytest.mark.parametrize(
    ("has", "bits"),
    [
        ({"has_drs": 1}, 1),
        ({"has_ers": 1}, 2),
        ({"has_kers": 1}, 2),
        ({"has_drs": 1, "has_ers": 1}, 3),
    ],
)
def test_what_the_car_has(paths: Paths, has: dict, bits: int) -> None:
    with Drive(paths, shows=has) as recording:
        recording.drive(0.5)
        wheel = Wheel().play(records_of(recording))
    assert wheel.car.car_has == bits and wheel.car.battery_pct is None
    assert not wheel.fast.drs_open and not wheel.fast.drs_available


@pytest.mark.parametrize(
    ("session", "number"), [(0, 1), (1, 5), (2, 10), (3, 13), (4, 13), (5, None), (6, None)]
)
def test_the_type_of_session_has_the_number_of_f1_23(
    paths: Paths, session: int, number: int | None
) -> None:
    with Drive(paths, shows={"session": session, "number_of_laps": 3}) as recording:
        recording.drive(0.5)
        wheel = Wheel().play(records_of(recording))
    assert wheel.active(TYPE_SESSION)[-1].session_type == number
    assert wheel.fast.total_laps == (3 if session == 2 else 0)
    assert wheel.car.race == (session == 2)


def test_the_name_of_the_circuit_in_letters_that_the_wheel_has(paths: Paths) -> None:
    files = settings(track='{"name": "Nürburgring - Sprint São B"}'.encode())
    with Drive(paths, files=files) as recording:
        recording.drive(0.5)
        wheel = Wheel().play(records_of(recording))
    assert wheel.active(TYPE_SESSION)[-1].track_name == "Nurburgring - Sprint Sao"
    assert wheel.engine.session.track_name == "Nürburgring - Sprint São B"


def test_without_a_car_its_values_are_not_available(paths: Paths) -> None:
    """The first 0.23 s of a real drive."""
    with Drive(paths, shows={"tyre_pressure": [0.0] * 4, "fuel": 0.0}) as recording:
        recording.drive(0.5)
        wheel = Wheel().play(records_of(recording))
    fast, car = wheel.active(TYPE_FAST)[-1], wheel.active(TYPE_CAR)[-1]
    assert (fast.gear, fast.speed_kph, fast.rpm, fast.rev_pct) == (None,) * 4
    assert fast.lap == 1 and fast.lap_time_ms is not None
    assert set(car.wheels) == {WheelData(None, None, None, None, None, None)}
    assert (car.fuel_l, car.surfaces_c, car.air_c) == (None, None, None)


def test_a_value_that_is_not_a_number_is_not_available(paths: Paths) -> None:
    shows = {"tyre_core_temp": [float("nan")] * 4, "speed_kmh": float("inf"), "fuel": float("nan"),
             "tyre_wear": [float("nan")] * 4, "surface_grip": float("nan")}  # fmt: skip
    with Drive(paths, shows=shows) as recording:
        recording.drive(0.5)
        wheel = Wheel().play(records_of(recording))
    car = wheel.active(TYPE_CAR)[-1]
    assert wheel.fast.speed_kph is None and car.fuel_l is None and car.grip_pct is None
    assert all(w.inner_c is None and w.wear_pct is None for w in car.wheels)


# ---------------------------------------------------------------- laps


def test_the_laps_are_those_of_the_library(paths: Paths) -> None:
    """R3.9: after each lap, of a practice and of a race."""
    for uid, shows in (("7001", {}), ("7002", RACE)):
        with Drive(paths, uid, pit_lane_ms=1000, shows=shows) as recording:
            recording.drive_lap()
            recording.drive_lap()
            recording.drive(3)
            recording.game.set(tyres_out=4)
            recording.drive(1)
            recording.game.set(tyres_out=0)
            recording.drive_lap()
            recording.drive(2)
            recording.drive(2, record=False)
            recording.drive_lap()
            recording.pause(3)
            recording.drive_lap()
            recording.drive(3)
            records = records_of(recording)
        ingest(paths)
        wheel = Wheel().play(records)
        kept = [lap for lap in catalog.get_laps(paths, uid) if lap["lap_time_ms"]]
        assert len(kept) == len(wheel.engine.laps) == 5
        assert {lap["exclusion_reason"] for lap in kept} >= {"pit", "off_track", "incomplete", None}
        for lap, row in zip(wheel.engine.laps, kept, strict=True):
            for name in ("lap_number", "lap_time_ms", "sectors_ms", "counts", "exclusion_reason"):
                assert getattr(lap, name) == row[name], (uid, name)


def test_whether_the_lap_counts_so_far(paths: Paths) -> None:
    with Drive(paths, shows=RACE) as recording:
        wheel = Wheel()
        fed = 0

        def now() -> tuple[bool, str | None]:
            nonlocal fed
            records = records_of(recording)
            wheel.play(records[fed:])
            fed = len(records)
            assert wheel.fast.lap_counts == wheel.engine.lap_now()[0]
            return wheel.engine.lap_now()

        recording.drive(2)
        assert now() == (False, "first_lap")
        recording.drive_lap()
        recording.drive(2)
        assert now() == (True, None)
        recording.game.set(tyres_out=4)
        recording.drive(1)
        recording.game.set(tyres_out=0)
        recording.drive(1)
        assert now() == (False, "off_track")
        recording.drive_lap()
        recording.drive(1)
        assert now() == (True, None)
        recording.pit = (False, True)
        recording.drive(1)
        recording.pit = (False, False)
        recording.drive(1)
        assert now() == (False, "pit")
        assert evaluate_ac(
            session_category="race", lap_number=3, lap_time_ms=1, recorded=True, in_pit=True,
            off_track_ms=0,
        ) == (False, "pit")  # fmt: skip


def test_after_the_finish_only_the_car_goes_on(paths: Paths) -> None:
    """Design 5.4: every copy after the finish is ignored by the laps, but the car still drives."""
    with Drive(paths, shows=RACE | FUEL_ON | {"number_of_laps": 3}) as recording:
        recording.fuel_per_lap = 2.0
        for _ in range(3):
            recording.drive_lap()
        recording.game.set(gear=2, speed_kmh=55.0, tyre_core_temp=[66.0] * 4)
        recording.drive(20)
        records = records_of(recording)
        litres = recording.game.physics.fuel
    finished = next(
        i
        for i, r in enumerate(records)
        if decode_header(r.payload).packet_id == AC_COPY
        and CopyCodec.decode(r.payload).graphics.completed_laps == 3
    )
    wheel = Wheel().play(records[:finished])
    assert (wheel.fast.lap, wheel.fast.delta_valid) == (3, True)
    assert wheel.car.fuel_range_laps == pytest.approx(12, abs=0.02)
    for record in records[finished:]:
        wheel.get(record)
        fast = wheel.fast
        assert (fast.lap, fast.total_laps, fast.lap_time_ms, fast.sector) == (3, 3, None, None)
        assert (fast.delta_valid, fast.delta_ms, fast.predicted_ms) == (False, None, None)
        assert (fast.lap_counts, fast.lap_distance_m, fast.data_age_ms) == (False, None, 0)
        car = wheel.car
        assert (car.fuel_laps, car.fuel_range_laps, car.tyre_age_laps) == (None, None, None)
    assert (wheel.fast.gear, wheel.fast.speed_kph, wheel.car.wheels[0].inner_c) == (1, 55, 66)
    assert wheel.car.fuel_l == pytest.approx(litres, abs=0.01)
    assert len(wheel.engine.laps) == 3


def test_a_new_drive_keeps_nothing_of_the_last_one(paths: Paths) -> None:
    with Drive(paths, "1", shows=FUEL_ON) as recording:
        recording.fuel_per_lap = 2.0
        recording.drive_lap()
        recording.drive_lap()
        recording.drive(2)
        wheel = Wheel().play(records_of(recording))
    assert wheel.fast.delta_valid and wheel.car.fuel_range_laps is not None
    until = wheel.now
    with Drive(paths, "2", shows=FUEL_ON) as recording:
        recording.drive(2)
        records = [Record(until + r.timestamp, r.payload) for r in records_of(recording)]
    sent = len(wheel.frames)
    wheel.play(records)
    assert (wheel.fast.lap, wheel.fast.reference, wheel.fast.delta_ms) == (1, REF_NONE, None)
    assert wheel.car.fuel_range_laps is None and wheel.engine.laps == []
    new = [(k, f) for at, k, f in wheel.frames[sent:] if at > until and f.session_active]
    assert new[0][0] == TYPE_SESSION


# ---------------------------------------------------------------- fuel


def test_fuel_in_laps_comes_from_full_laps(paths: Paths) -> None:
    """R2.5: nothing before the first one, then the middle of the last three without the pits."""
    per_lap = [2.0, 3.0, 2.2, 5.0, 2.4]
    with Drive(paths, shows=FUEL_ON) as recording:
        wheel, fed = Wheel(), 0
        used: list[float] = []
        for number, litres in enumerate(per_lap):
            recording.fuel_per_lap = litres
            if number == 3:  # a lap through the pit lane doesn't count here
                recording.pit = (False, True)
                recording.drive(5)
                recording.pit = (False, False)
            recording.drive_lap()
            records = records_of(recording)
            before = wheel.play(records[fed:-2]).car.fuel_range_laps
            wheel.play(records[-2:])
            fed = len(records)
            if number != 3:
                used.append(litres)
            middle = sorted(used[-3:])
            use = middle[1] if len(middle) == 3 else sum(middle) / len(middle)
            fuel = wheel.engine.fuel()
            assert (before is None) == (number == 0)
            assert fuel.litres == pytest.approx(recording.game.physics.fuel)
            assert fuel.laps == pytest.approx(fuel.litres / use, abs=0.01)
            assert (fuel.spare, fuel.off) == (None, False)
    assert all(car.fuel_laps is None for car in wheel.active(TYPE_CAR))


@pytest.mark.parametrize("start", [30.0, 8.0])
def test_fuel_to_spare_at_the_finish(paths: Paths, start: float) -> None:
    """R3.4: with too much and with too little. 2 litres per lap and 5 laps."""
    with Drive(paths, shows=RACE | FUEL_ON | {"fuel": start}) as recording:
        recording.fuel_per_lap = 2.0
        recording.drive_lap()
        recording.drive_lap()
        recording.drive(7.5)
        wheel = Wheel().play(records_of(recording))
    # Whatever was driven, the use is even, so the forecast never changes.
    shown = [car for car in wheel.active(TYPE_CAR) if car.fuel_laps is not None]
    assert len(shown) > 100
    assert all(car.fuel_laps == pytest.approx(start / 2 - 5, abs=0.02) for car in shown)
    assert wheel.car.fuel_range_laps == pytest.approx(start / 2 - 2.5, abs=0.02)


def test_before_the_line_the_position_counts_below_zero(paths: Paths) -> None:
    with Drive(paths, shows=RACE | FUEL_ON) as recording:
        recording.place = 0.99
        recording.drive(3)
        wheel = Wheel().play(records_of(recording))
        assert wheel.engine._driven_laps == pytest.approx(-0.01)
        assert wheel.fast.lap_distance_m is None
        recording.place = 0.02
        recording.drive(2)
        wheel = Wheel().play(records_of(recording))
    assert wheel.engine._driven_laps == pytest.approx(0.02)
    assert wheel.fast.lap_distance_m == 20


def test_without_the_use_of_fuel_nothing_is_forecast(paths: Paths) -> None:
    with Drive(paths, shows=RACE | {"aid_fuel_rate": 0.0}) as recording:
        recording.fuel_per_lap = 1.0  # even if it fell
        for _ in range(2):
            recording.drive_lap()
        recording.drive(2)
        wheel = Wheel().play(records_of(recording))
    assert wheel.engine.fuel().off is True
    assert all((c.fuel_laps, c.fuel_range_laps) == (None, None) for c in wheel.active(TYPE_CAR))
    assert wheel.car.fuel_l is not None


# ---------------------------------------------------------------- pause and end


def test_in_a_pause_the_values_get_old(paths: Paths) -> None:
    """R2.9."""
    with Drive(paths) as recording:
        recording.drive(3)
        recording.pause(6)
        recording.drive(1)
        records = records_of(recording)
    wheel = Wheel()
    for record in records:
        while record.timestamp - wheel.now > 0.05:
            wheel.wait(0.05)
        wheel.get(record)
    paused_at = 3.0  # then the last copy while driving was taken
    ages = [
        (at - paused_at, f.data_age_ms)
        for at, kind, f in wheel.frames
        if kind == TYPE_FAST and 0 <= at - paused_at < 6
    ]
    assert min(at for at, age in ages if age > 200) <= 0.3 + 0.05
    assert all(b >= a for (_, a), (_, b) in pairwise(ages)) and ages[-1][1] > 5_500
    assert all(f.session_active for at, _, f in wheel.frames if 0 < at - paused_at < 7)
    assert wheel.fast.data_age_ms == 0

    ended = wheel.now
    wheel.wait(5)
    assert max(at for at, _, f in wheel.frames if f.session_active) - ended <= 2.5


def test_driving_is_over_two_seconds_after_the_last_copy_while_driving(paths: Paths) -> None:
    with Drive(paths) as recording:
        recording.drive(1)
        recording.pause(5)
        wheel = Wheel().play(records_of(recording))
    engine = wheel.engine
    assert engine.active(wheel.now) and not engine.driving(wheel.now)
    assert engine.driving(engine.driven_at + 2) and not engine.driving(engine.driven_at + 2.01)
    assert engine.active(wheel.now + 2) and not engine.active(wheel.now + 2.01)


def test_a_drive_that_is_first_seen_in_a_pause_isnt_driven(paths: Paths) -> None:
    with Drive(paths) as recording:
        recording.drive(1)
        driven = len(records_of(recording))
        recording.pause(3)
        records = records_of(recording)
    engine = AcEngine()
    for record in records[:5] + records[driven:]:
        if decode_header(record.payload).packet_id != AC_COPY or record in records[driven:]:
            assert not engine.feed(record.payload, record.timestamp)
    now = records[-1].timestamp
    assert engine.active(now) and not engine.driving(now)
    assert engine.fast_frame(now).data_age_ms == pytest.approx(2000)


# ---------------------------------------------------------------- the reference lap


def test_the_difference_is_taken_at_the_same_metre(paths: Paths) -> None:
    """R3.6: at all places of a lap against the two traces, which here are straight lines."""
    with Drive(paths) as recording:
        recording.drive_lap()
        recording.take_time(4_100, 5_200, 6_300)
        recording.drive_lap()
        records = records_of(recording)
    wheel, seen = Wheel(), []

    def look(_record: Record) -> None:
        fast = wheel.fast
        if fast.session_active and fast.lap == 2:
            seen.append((wheel.engine.drive.distance, fast))

    wheel.play(records, look)
    assert len(seen) > 900
    for distance, fast in seen:
        assert fast.delta_ms == pytest.approx(600 * distance / LENGTH, abs=5)
        assert fast.predicted_ms == LAP_MS + fast.delta_ms
        assert fast.reference == REF_SESSION
    assert wheel.engine.reference.label == "lap 1 of this drive"


def test_the_best_counting_lap_of_the_drive_is_the_reference(paths: Paths) -> None:
    with Drive(paths) as recording:
        recording.take_time(4_100, 5_200, 6_300)
        recording.drive_lap()
        recording.take_time(4_000, 5_000, 6_000)
        recording.drive_lap()
        recording.take_time(3_000, 5_000, 6_000)
        recording.game.set(tyres_out=4)
        recording.drive_lap()
        recording.game.set(tyres_out=0)
        recording.take_time(4_200, 5_200, 6_300)
        recording.drive_lap()
        labels = []
        wheel = Wheel()
        wheel.play(
            records_of(recording),
            lambda _r: labels.append(wheel.engine.reference and wheel.engine.reference.label),
        )
    assert list(dict.fromkeys(labels)) == [None, "lap 1 of this drive", "lap 2 of this drive"]


def test_no_difference_in_the_pits_before_the_line_and_in_a_gap(paths: Paths) -> None:
    with Drive(paths, "1") as recording:
        recording.drive_lap()
        recording.drive(5)
        recording.drive(0.9, record=False)  # 60 m: still a full lap, but with a gap in its trace
        recording.drive_lap()
        recording.drive(1)
    ingest(paths)
    # Only the lap with the gap counts as the reference here.
    full, gap = make_provider(paths)(*_place(paths), "0"), None
    for row in catalog.get_laps(paths, "1")[:2]:
        trace = catalog.get_trace(paths, "1", row["lap_number"])
        if None in trace["time_ms"]:
            gap = [
                m for m, t in zip(trace["distance_m"], trace["time_ms"], strict=True) if t is None
            ]
    assert full is not None and gap and 20 < len(gap) < 100

    from rdc.live.engine import ReferenceLap, times_by_metre

    trace = catalog.get_trace(paths, "1", 2)
    times = [float("nan") if t is None else t for t in trace["time_ms"]]
    lap = ReferenceLap(REF_PAST, LAP_MS, times_by_metre(trace["distance_m"], times), "a lap")
    with Drive(paths, "2", shows=RACE) as recording:
        recording.place = 0.97
        recording.drive(2)
        recording.place = None
        recording.drive_lap()
        recording.drive(2)
        recording.pit = (False, True)
        recording.drive(1)
        recording.pit = (True, False)
        recording.drive(1)
        recording.pit = None
        recording.game.set(is_in_pit=0, is_in_pit_lane=0)
        recording.drive_lap()
        records = records_of(recording)
    wheel = Wheel(AcEngine(lambda *_key: lap))
    shown = {"grid": set(), "pit": set(), "gap": set(), "else": set()}

    def look(_record: Record) -> None:
        engine = wheel.engine
        if engine.copy is None:
            return
        g, metre = engine.copy.graphics, engine.drive.distance
        where = (
            "grid" if g.normalized_position == pytest.approx(0.97) and g.completed_laps == 0
            and g.current_time_ms <= 2000 else
            "pit" if g.is_in_pit or g.is_in_pit_lane else
            "gap" if gap[0] < metre < gap[-1] else
            "else" if metre < gap[0] - 1 or metre > gap[-1] + 1 else None
        )  # fmt: skip
        if where:
            shown[where].add(wheel.fast.delta_ms is not None)

    wheel.play(records, look)
    assert (shown["grid"], shown["pit"], shown["gap"]) == ({False}, {False}, {False})
    assert True in shown["else"]


def _place(paths: Paths, uid: str = "1") -> tuple[int, int]:
    session = catalog.get_session(paths, uid)
    return session["track_id"], session["formula"]


def test_at_the_line_no_copy_shows_a_wrong_difference(paths: Paths) -> None:
    """The position goes back to 0 one copy before the lap clock, in the real game."""
    with Drive(paths) as recording:
        recording.drive_lap()
        recording.drive(15.0 - 0.1)
        recording.place = 0.0
        recording.drive(STEP_S)
        wheel = Wheel().play(records_of(recording))
        assert wheel.engine.drive.at_the_line
        assert (wheel.fast.lap, wheel.fast.delta_ms) == (2, None)
        recording.place = None
        recording.drive_lap()
        recording.drive(1)
        wheel = Wheel().play(records_of(recording))
    shown = [f.delta_ms for f in wheel.active(TYPE_FAST) if f.delta_ms is not None]
    assert len(shown) > 900 and max(map(abs, shown)) <= 20


def library(paths: Paths, uid: str = "1", lap_ms: tuple[int, ...] = (4, 5, 6), **drive) -> None:
    """An earlier drive with one counting lap."""
    with Drive(paths, uid, **drive) as recording:
        recording.take_time(*(1000 * s for s in lap_ms))
        recording.drive_lap()
        recording.drive(1)
    ingest(paths)


def first_moments(paths: Paths, uid: str = "9", **drive) -> Wheel:
    with Drive(paths, uid, **drive) as recording:
        recording.drive(3)
        records = records_of(recording)
    return Wheel(AcEngine(make_provider(paths))).play(records)


def test_until_a_lap_counts_an_earlier_drive_is_the_reference(paths: Paths) -> None:
    """R3.5. Whatever its tyres and assists, and what differs is named."""
    library(paths, "1", (5, 5, 6))
    library(
        paths, "2", (4, 5, 5), shows={"tyre_compound": "Slick Soft (S)", "fuel": 41.26},
        files=settings(assists=b"[ASSISTS]\r\nABS=2\r\nTRACTION_CONTROL=1\r\n"
                       b"STABILITY_CONTROL=50\r\nAUTO_SHIFTER=1\r\nAUTO_CLUTCH=0\r\nAUTO_BLIP=1\r\n"
                       b"AUTO_BRAKE=0\r\nIDEAL_LINE=1\r\n"),
    )  # fmt: skip
    wheel = first_moments(paths, shows={"air_temp": 24.0, "surface_grip": 0.98})
    ref = wheel.engine.reference
    assert (ref.kind, ref.session_uid, ref.lap_number) == (REF_PAST, "2", 1)
    assert sum(ref.sectors_ms) == ref.lap_time_ms
    assert ref.label == "lap 1 on 2 January 2026"
    assert ref.differs == (
        "assists: ABS on, now ABS off",
        "tyre: Slick Soft (S), now Test tyre (TT)",
        "fuel at the start: 41.3 L, now 30.0 L",
        "air: 26 °C, now 24 °C",
        "grip: 100 %, now 98 %",
    )
    assert wheel.fast.reference == REF_PAST
    assert wheel.fast.delta_ms == pytest.approx(3000 - 14_000 * 3 / 15, abs=5)


@pytest.mark.parametrize(
    "other",
    [
        {"layout": "other"},
        {"car": "rdc_other_car", "files": settings(race=race_ini(car="rdc_other_car"))},
        {"pit_lane_ms": 1000},
    ],
)
def test_a_lap_of_another_car_or_layout_or_one_that_doesnt_count_is_no_reference(
    paths: Paths, other: dict
) -> None:
    library(paths, **other)
    wheel = first_moments(paths)
    assert wheel.engine.reference is None and wheel.fast.reference == REF_NONE


def test_the_drive_itself_is_no_earlier_drive(paths: Paths) -> None:
    library(paths, "9")
    assert make_provider(paths)(*_place(paths, "9"), "0") is not None
    assert make_provider(paths)(*_place(paths, "9"), "9") is None


def test_an_error_in_the_library_stays_there(paths: Paths, monkeypatch) -> None:
    library(paths)
    monkeypatch.setattr(ac_reference.catalog, "get_trace", lambda *_a: 1 / 0)
    wheel = first_moments(paths)
    assert wheel.engine.reference is None and wheel.fast.speed_kph is not None


def test_what_isnt_known_of_one_lap_is_said() -> None:
    now = dict.fromkeys(
        ("session_type_name", "formula", "assists_summary", "tyre", "tyre_age_laps",
         "tyre_wear_start_pct", "fuel_in_tank_start", "weather_name", "air_temp_c",
         "track_temp_c", "grip", "ai_difficulty")
    ) | {"game": "assetto_corsa", "assists_summary": "a on, b off"}  # fmt: skip
    then = now | {
        "tyre_age_laps": 1, "weather_name": "mid clear", "ai_difficulty": 90,
        "assists_summary": "not known",
    }  # fmt: skip
    assert differences(now, then) == (
        "assists: not known, now a on, b off",
        "tyre age: 1 lap, now not known",
        "weather: mid clear, now not known",
    )


# ---------------------------------------------------------------- started during the drive


def test_started_during_a_drive_it_reads_the_start_of_the_recording(paths: Paths) -> None:
    """Design 4.1: in a second thread, and until then the values are not available."""
    with Drive(paths) as recording:
        recording.drive(5)
        late = len(records_of(recording))
        recording.drive_lap()
        recording.drive_lap()
        recording.drive(1)
        records = records_of(recording)
    may_read = threading.Event()

    def slowly(uid: int) -> list[bytes]:
        assert may_read.wait(10)
        return first_records(paths, uid)

    wheel = Wheel(AcEngine(first_records=slowly, lookup_in_background=True))
    wheel.play(records[late : late + 100])
    fast, car = wheel.fast, wheel.car
    assert fast.session_active and fast.speed_kph is not None and fast.gear is not None
    assert (fast.lap, fast.lap_time_ms, fast.rev_pct, fast.lap_distance_m) == (None,) * 4
    assert (car.car_has, car.tyre_age_laps) == (None, None) and car.fuel_l is not None
    assert wheel.active(TYPE_SESSION)[-1].track_name == ""
    may_read.set()
    wheel.engine._start_lookup.exception(10)
    wheel.play(records[late + 100 :])
    assert wheel.active(TYPE_SESSION)[-1].track_name == "Test circuit"
    assert (wheel.fast.lap, wheel.fast.rev_pct, wheel.car.car_has) == (3, 0, 0)
    assert [(lap.lap_number, lap.counts, lap.exclusion_reason) for lap in wheel.engine.laps] == [
        (1, False, "incomplete"),
        (2, True, None),
    ]
    # The copies that came meanwhile aren't lost: the lap began where the first one was.
    assert wheel.engine.drive.parts[0].loss.copies == len(records) - late


def test_only_the_files_are_missing(paths: Paths) -> None:
    with Drive(paths) as recording:
        recording.drive(1)
        records = records_of(recording)
    wheel = Wheel(AcEngine(first_records=lambda uid: first_records(paths, uid)))
    wheel.play(records[:1] + records[5:])
    assert wheel.engine.session.track_name == "Test circuit" and wheel.fast.lap == 1


def test_if_the_start_is_nowhere_the_car_still_shows(paths: Paths, caplog) -> None:
    with Drive(paths) as recording:
        recording.drive(12)
        records = records_of(recording)[5:]
    asked = []
    for answer in (lambda uid: asked.append(uid) or [], lambda _uid: 1 / 0, None):
        wheel = Wheel(AcEngine(first_records=answer)).play(records)
        assert (wheel.fast.speed_kph, wheel.fast.lap) == (240, None)
        assert len(wheel.engine._held) == 625
    assert asked == [7001] * 3  # every 5 s, not with each copy
    assert all(record.levelno <= logging.WARNING for record in caplog.records)


# ---------------------------------------------------------------- what can't be read


def test_an_unknown_version_of_the_memory_shows_nothing(paths: Paths, caplog) -> None:
    with Drive(paths, memory_layout=AC_LAYOUT_UNKNOWN) as recording:
        recording.drive(2)
        records = records_of(recording)
    wheel = Wheel(AcEngine(first_records=lambda uid: first_records(paths, uid))).play(records)
    wheel.wait(1)
    assert wheel.frames and not any(frame.session_active for _, _, frame in wheel.frames)
    assert not caplog.records


def test_a_copy_that_cant_be_read_is_left_out_and_said_once(paths: Paths, caplog) -> None:
    with Drive(paths) as recording:
        recording.drive(3)
        records = records_of(recording)
    broken = pack_ac_header(AC_COPY, 7001, 0.0, 9) + SIZES.pack(592, 303) + bytes(895)
    engine = AcEngine()
    for record in records:
        engine.feed(record.payload, record.timestamp)
        assert not engine.feed(broken, record.timestamp)
        assert not engine.feed(broken[:HEADER_SIZE], record.timestamp)
    assert engine.fast_frame(records[-1].timestamp).lap == 1
    assert len(caplog.records) == 1
    for short in (b"", b"\1", records[0].payload[:20]):
        assert not engine.feed(short, 1.0)


def test_if_the_finished_laps_fall_the_lap_isnt_known(paths: Paths, caplog) -> None:
    """The library can't process such a drive either."""
    with Drive(paths) as recording:
        recording.drive_lap()
        recording.drive(2)
        recording.game.set(completed_laps=0)
        recording.drive(2)
        wheel = Wheel().play(records_of(recording))
    assert (wheel.fast.lap, wheel.fast.delta_ms, wheel.fast.lap_counts) == (None, None, False)
    assert wheel.fast.speed_kph == 240 and len(caplog.records) == 1


# ---------------------------------------------------------------- registered


def test_the_engine_is_there_for_the_service_and_replay(paths: Paths) -> None:
    library(paths)
    with Drive(paths, "9") as recording:
        recording.drive(1)
        records = records_of(recording)
    for switch, kind in (
        (all_games(LiveEngine(), paths), REF_PAST),
        (all_games(LiveEngine()), REF_NONE),
    ):
        scheduler = FrameScheduler(switch, lambda _data: None)
        for record in records:
            scheduler.on_packet(record.payload, record.timestamp)
        assert switch.game == 1 and switch.fast_frame(records[-1].timestamp).reference == kind


def test_from_f1_23_and_back_ten_times(paths: Paths) -> None:
    """R2.10 and R2.12 with both real engines."""
    with Drive(paths) as recording:
        recording.drive(31)
        records = records_of(recording)
    start, copies = records[:5], records[5:]
    wheel = Wheel()
    for turn in range(10):
        for game in (0, 1):
            began, sent = wheel.now, len(wheel.frames)
            if game:
                part = start * (turn == 0) + copies[turn * 190 : (turn + 1) * 190]
                first = part[-1].timestamp - 3
                wheel.play([Record(began + max(0.0, r.timestamp - first), r.payload) for r in part])
            else:
                for i in range(60):
                    at = began + i / 20
                    for payload in (
                        make.status(at, {0: (16, 1)}), make.session(at),
                        make.lap_data(at, {0: {"lap": 1, "metre": 10.0}}), make.telemetry(at),
                    ):  # fmt: skip
                        wheel.get(Record(at, payload))
            new = wheel.frames[sent:]
            named = [(at, f.game) for at, k, f in new if k == TYPE_SESSION and f.session_active]
            assert min(at for at, number in named if number == game) - began <= 2.6
            quiet = {k for _, k, f in new if not f.session_active}
            assert quiet >= {TYPE_FAST, TYPE_SESSION}
            last = [f for _, k, f in new if k == TYPE_CAR][-1]
            assert (last.game, last.fuel_kg is None, last.fuel_l is None) == (
                game,
                game == 1,
                game == 0,
            )
