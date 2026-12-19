"""The live wheel feed on real recordings (feature 004).

The committed fixture (every 10th frame of the reference race) checks behaviour that does
not depend on frame density; the full capture (``--raw``) checks precision: the delta at
each lap's end against the official lap times (SC-004) and the frame rate (SC-002).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from f1dc.capture.rawlog import iter_records
from f1dc.ingest.compress import open_raw
from f1dc.live.engine import REF_NONE, REF_PAST, REF_SESSION, LiveEngine, ReferenceLap
from f1dc.live.frames import (
    TYPE_CAR,
    TYPE_FAST,
    TYPE_SESSION,
    FastFrame,
    StreamDecoder,
)
from f1dc.live.replay import replay
from f1dc.live.service import FrameScheduler
from tests.conftest import REFERENCE, REFERENCE_LAPS


def run(log: Path, engine: LiveEngine | None = None) -> list[tuple[float, int, object, dict]]:
    """Every frame sent, decoded back from its bytes, with the engine state at that moment."""
    engine = engine or LiveEngine()
    out: list = []
    decoder = StreamDecoder()
    clock = {"now": 0.0}

    def sink(data: bytes) -> None:
        for type_, _seq, frame in decoder.feed(data):
            lap = engine.lap
            out.append((clock["now"], type_, frame, {
                "lap": lap.current_lap_num if lap else None,
                "pit": lap.pit_status if lap else None,
                "position": lap.car_position if lap else None,
            }))

    scheduler = FrameScheduler(engine, sink)
    with open_raw(log) as fh:
        for record in iter_records(fh):
            clock["now"] = record.timestamp
            scheduler.on_packet(record.payload, record.timestamp)
    assert decoder.frames_bad_crc == 0
    return out


# ------------------------------------------------------------------ committed fixture


@pytest.fixture(scope="module")
def fixture_frames(fixture_path: Path):
    return run(fixture_path)


def test_every_frame_decodes_and_all_three_types_are_sent(fixture_frames) -> None:
    kinds = Counter(t for _, t, _, _ in fixture_frames)
    assert kinds[TYPE_FAST] > 100 and kinds[TYPE_CAR] > 10 and kinds[TYPE_SESSION] >= 1


def test_session_frame_names_the_circuit(fixture_frames) -> None:
    sessions = [f for _, t, f, _ in fixture_frames if t == TYPE_SESSION and f.session_active]
    assert sessions
    assert sessions[0].track_id == REFERENCE["track_id"]
    assert sessions[0].track_name == REFERENCE["track_name"]


def test_unknown_values_are_never_sent_as_zero(fixture_frames) -> None:
    """FR-008: before the line on lap 1 the distance is unknown, not 0."""
    fast = [f for _, t, f, _ in fixture_frames if t == TYPE_FAST and f.session_active]
    assert fast
    assert all(f.lap_distance_m is None or f.lap_distance_m >= 0 for f in fast)
    no_ref = [f for f in fast if f.reference == REF_NONE]
    assert no_ref and all(f.delta_ms is None and f.predicted_ms is None for f in no_ref)


def test_replay_is_deterministic(fixture_path: Path) -> None:
    """SC-006: the same recording always produces the same bytes."""
    a, b = bytearray(), bytearray()
    replay(fixture_path, a.extend, speed=0)
    replay(fixture_path, b.extend, speed=0)
    assert a and a == b


def test_no_session_frames_follow_the_end_of_data(fixture_path: Path) -> None:
    out: list = []
    decoder = StreamDecoder()
    engine = LiveEngine()
    scheduler = FrameScheduler(engine, lambda d: out.extend(decoder.feed(d)))
    last = 0.0
    with open_raw(fixture_path) as fh:
        for record in iter_records(fh):
            scheduler.on_packet(record.payload, record.timestamp)
            last = record.timestamp
    out.clear()
    for i in range(1, 30):
        scheduler.tick(last + i * 0.1)  # three seconds of silence
    idle = [f for t, _, f in out if t == TYPE_FAST]
    assert idle and not idle[-1].session_active and idle[-1].speed_kph is None
    assert 10 <= len(idle) <= 16  # 5 per second once the 2 s timeout passes
    assert any(t == TYPE_SESSION and not f.session_active for t, _, f in out)


def test_past_reference_is_used_until_a_lap_counts(fixture_path: Path) -> None:
    import numpy as np

    asked = []

    def provider(track_id, summary, family, exclude):
        asked.append((track_id, summary, family))
        return ReferenceLap(REF_PAST, 70000, np.arange(0, 4295, dtype=float) * (70000 / 4294))

    frames = run(fixture_path, LiveEngine(past_reference=provider))
    kinds = {f.reference for _, t, f, s in frames if t == TYPE_FAST and f.session_active
             and f.lap_distance_m is not None}
    assert REF_PAST in kinds
    assert asked[0] == (REFERENCE["track_id"], "TC full, ABS, manual gearbox", "dry")


# ------------------------------------------------------------------ full capture


@pytest.fixture(scope="module")
def full_frames(request):
    raw = request.config.getoption("--raw")
    if not raw or not Path(raw).exists():
        pytest.skip("no --raw capture supplied")
    return run(Path(raw))


@pytest.mark.needs_full_capture
@pytest.mark.slow
def test_delta_at_each_lap_end_matches_the_official_times(full_frames) -> None:
    """SC-004: within 50 ms of (lap time - reference lap time) at the line."""
    best = REFERENCE_LAPS[2]  # the only counting lap
    last_fast: dict[int, FastFrame] = {}
    for _, t, f, _state in full_frames:
        if t == TYPE_FAST and f.session_active and f.lap is not None:
            last_fast[f.lap] = f
    for lap in (3, 4):
        f = last_fast[lap]
        assert f.reference == REF_SESSION
        assert f.delta_ms is not None
        assert abs(f.delta_ms - (REFERENCE_LAPS[lap] - best)) <= 50, (lap, f.delta_ms)
        assert abs(f.predicted_ms - REFERENCE_LAPS[lap]) <= 50
    for lap in (1, 2):  # nothing counted yet and no library: no reference, no delta
        assert last_fast[lap].reference == REF_NONE and last_fast[lap].delta_ms is None


@pytest.mark.needs_full_capture
@pytest.mark.slow
def test_fast_frames_arrive_at_least_30_per_second(full_frames) -> None:
    """SC-002."""
    times = [now for now, t, f, _ in full_frames if t == TYPE_FAST and f.session_active]
    per_second = Counter(int(x) for x in times)
    busy = sorted(per_second.values())[len(per_second) // 10:]  # ignore the sparsest 10%
    assert min(busy) >= 30


@pytest.mark.needs_full_capture
@pytest.mark.slow
def test_car_frames_carry_plausible_tyres_fuel_and_gaps(full_frames) -> None:
    cars = [(f, s) for _, t, f, s in full_frames if t == TYPE_CAR and f.session_active]
    lap3 = [f for f, s in cars if s["lap"] == 3]
    assert lap3
    cores = [w.inner_c for f in lap3 for w in f.wheels]
    assert all(60 <= c <= 130 for c in cores)
    assert all(0 <= f.battery_pct <= 100 for f in lap3)
    assert all(f.tyre_compound == 0 for f in lap3)  # softs
    assert all(f.race for f, _ in cars)
    # Gaps: never shown from the pit lane, always shown on track when not leading.
    assert all(f.gap_ahead_ms is None for f, s in cars if s["pit"])
    # Laps 3-4 hold the pit stop; the game reports a 0 ms gap around it even where
    # pit_status is still 0, and the wheel shows that as unavailable, not as 0.
    on_track = [f for f, s in cars if s["lap"] in (2, 5) and not s["pit"]
                and s["position"] and s["position"] > 1]
    assert on_track
    assert sum(f.gap_ahead_ms is not None for f in on_track) > 0.95 * len(on_track)
    assert any(f.gap_ahead_trend in (1, 2, 3) for f in on_track)



def test_a_slow_library_lookup_never_stalls_the_feed(fixture_path: Path) -> None:
    """SC-001: the past-best lookup (0.2-1.3 s measured) runs off the packet loop."""
    import threading
    import time

    import numpy as np

    release = threading.Event()

    def slow_provider(*_key):
        release.wait(5)
        return ReferenceLap(REF_PAST, 70000, np.arange(0, 4295, dtype=float) * (70000 / 4294))

    engine = LiveEngine(slow_provider, lookup_in_background=True)
    scheduler = FrameScheduler(engine, lambda _d: None)
    worst = 0.0
    with open_raw(fixture_path) as fh:
        for i, record in enumerate(iter_records(fh)):
            start = time.perf_counter()
            scheduler.on_packet(record.payload, record.timestamp)
            worst = max(worst, time.perf_counter() - start)
            if i == 3000:
                release.set()
    assert worst < 0.1
    assert engine.reference is not None and engine.reference.kind in (REF_PAST, REF_SESSION)


def test_race_control_counters_brake_bias_and_engine_temp(fixture_frames) -> None:
    """FR-023 on real bytes. The reference race's two corner-cutting warnings (laps 1 and
    4, found in feature 001) reach the wheel as counters. The recording starts mid-lap-1
    after one earlier warning, so the game's total runs 1 -> 2 -> 3 while the
    corner-cutting count runs 0 -> 1 -> 2, each step at the moment of its PENA event."""
    cars = [f for _, t, f, _ in fixture_frames if t == TYPE_CAR and f.session_active]
    warnings = [c.warnings for c in cars if c.warnings is not None]
    corner = [c.corner_cutting_warnings for c in cars if c.corner_cutting_warnings is not None]
    assert warnings == sorted(warnings) and warnings[0] == 1 and warnings[-1] == 3
    assert corner == sorted(corner) and corner[0] == 0 and corner[-1] == 2
    assert {c.penalties_s for c in cars} <= {None, 0}
    assert {c.unserved_drive_through for c in cars} <= {None, 0}
    temps = [c.engine_temp_c for c in cars if c.engine_temp_c is not None]
    assert temps and 90 <= min(temps) and max(temps) <= 140
    fast = [f for _, t, f, _ in fixture_frames if t == TYPE_FAST and f.session_active]
    assert all(f.brake_bias_pct is None or 50 <= f.brake_bias_pct <= 70 for f in fast)
    assert any(f.brake_bias_pct is not None for f in fast)
