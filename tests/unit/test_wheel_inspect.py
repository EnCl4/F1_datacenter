"""`rdc wheel inspect` formatting and state collection (feature 004, T009)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from rdc.live import inspect as ins
from rdc.live.engine import LiveEngine
from rdc.live.frames import (
    EXAMPLE_FAST,
    TYPE_CAR,
    TYPE_FAST,
    TYPE_SESSION,
    CarFrame,
    SessionFrame,
    WheelData,
    encode,
)
from rdc.live.replay import replay

FIXTURE = Path(__file__).parents[1] / "fixtures" / "calibration_slice.f1raw"


def wheel(n):
    return WheelData(90 + n, 95 + n, 300 + n, 4, 1, 22.5)


def car(**kw):
    base = dict(
        session_active=True, race=True, wheels=tuple(wheel(i) for i in range(4)),
        fuel_laps=1.5, fuel_kg=2.2, battery_pct=50, ers_mode=2, gap_ahead_ms=867,
        gap_ahead_trend=1, gap_behind_ms=None, gap_behind_trend=0, tyre_compound=0,
        tyre_age_laps=2,
    )
    base.update(kw)
    return CarFrame(**base)


def test_lap_time_and_delta_format():
    assert ins.fmt_lap_time(71751) == "1:11.751"
    assert ins.fmt_lap_time(5000) == "0:05.000"
    assert ins.fmt_lap_time(None) == "—"
    assert ins.fmt_delta(312) == "+0.312 s"
    assert ins.fmt_delta(-1250) == "-1.250 s"
    assert ins.fmt_delta(None) == "—"


def test_unavailable_shown_as_dash():
    f = replace(EXAMPLE_FAST, gear=None, speed_kph=None, delta_ms=None)
    text = "\n".join(ins.format_fast(f))
    assert "gear —" in text and "speed —" in text and "delta —" in text
    assert "None" not in text


def test_fast_fields():
    text = "\n".join(ins.format_fast(EXAMPLE_FAST))
    assert "182 km/h" in text and "+0.312 s" in text and "1:11.751" in text
    assert "lap 3/5" in text


def test_car_wheel_order_and_gaps():
    lines = ins.format_car(car())
    wheels = [ln for ln in lines if " inner " in ln]
    assert [w.split()[1 if w.startswith("CAR") else 0] for w in wheels] == [
        "FL", "FR", "RL", "RR"]
    text = "\n".join(lines)
    assert "0.867 s" in text and "gap behind —" in text


def test_session_and_render():
    state = ins.InspectState(clock=lambda: 0.0)
    assert "(none yet)" in ins.render(state)
    state.feed(encode(EXAMPLE_FAST, 1))
    state.feed(encode(car(), 1))
    state.feed(encode(SessionFrame(True, 16, 10, "Interlagos"), 1))
    out = ins.render(state)
    assert "182 km/h" in out and "FL" in out and "Interlagos" in out
    assert "bad CRC 0" in out
    assert state.rate(TYPE_FAST) == 1


def test_log_line():
    line = ins.format_line(TYPE_FAST, 7, EXAMPLE_FAST)
    assert line.startswith("FAST") and "seq=7" in line and "delta=+0.312 s" in line


def test_replay_into_state():
    state = ins.InspectState()
    replay(FIXTURE, state.feed, LiveEngine(), speed=0)
    assert state.counts[TYPE_FAST] > 100
    assert state.counts[TYPE_CAR] > 10
    assert state.counts[TYPE_SESSION] >= 1
    assert state.decoder.frames_bad_crc == 0 and state.decoder.frames_skipped == 0
    assert state.latest[TYPE_CAR] is not None
    assert "decoder" in ins.render(state)


def test_the_values_of_assetto_corsa_have_lines_of_their_own():
    """Feature 013."""
    more = car(game=1, fuel_l=41.3, fuel_range_laps=12.371, tyre_code="M", grip_pct=96, air_c=26,
               surfaces_c=((71, 91, 61),) * 4, car_has=0)  # fmt: skip
    lines = ins.format_car(more)
    assert lines[:-2] == ins.format_car(car())
    text = "\n".join(lines[-2:])
    assert "41.3 L for 12.37 laps" in text and "tyre M" in text and "FL 71/91/61" in text
    assert "track —" in text and "None" not in text
    session = SessionFrame(True, None, 10, "Mugello", game=1)
    assert ins.format_session(session)[0].endswith("active   game 1")
