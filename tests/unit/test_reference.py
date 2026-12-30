"""Feature 010, D13 -- which earlier lap the delta is measured against, its times by metre,
and what is said to differ. Every library here is made by the test."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pyarrow.parquet as pq
import pytest

from f1dc.config import Paths
from f1dc.ingest.traces import TraceBuilder
from f1dc.live import reference
from f1dc.live.engine import (
    REF_PAST,
    REF_SESSION,
    LiveEngine,
    ReferenceLap,
    _LapFlags,
    differences,
    times_by_metre,
)
from f1dc.live.reference import day_in_words, local_day, make_provider
from f1dc.store import layout, schema

TRACK, LENGTH, ASSISTS = 90, 1000, "TC full, ABS, manual gearbox"
NAN = float("nan")


def add_drive(
    paths: Paths, uid: str, lap_ms: int = 50_000, *, formula: int | None = 0, tyre: int = 16,
    counts: bool = True, without: tuple[int, ...] = (), assists: str = ASSISTS,
    track: int = TRACK, started_at: str = "2026-10-09T12:00:00+00:00",
) -> None:
    """A drive of one lap at a steady speed. ``without``: metres that have no row."""
    folder = layout.session_dir(paths, uid)
    folder.mkdir(parents=True)

    def write(name: str, rows: list[dict], table) -> None:
        rows = [{"session_uid": uid, "lap_number": 3, **row} for row in rows]
        pq.write_table(schema.table_from_rows(rows, table), folder / name)

    write(layout.SESSION_FILE, [{
        "started_at": started_at, "track_id": track, "track_length_m": LENGTH,
        "session_type": 10, "session_type_name": "Race", "session_category": "race",
        "formula": formula, "assists_summary": assists, "weather_name": "clear",
        "track_temp_c": 30, "ai_difficulty": 80,
    }], schema.SESSION_SCHEMA)
    write(layout.LAPS_FILE, [{
        "lap_time_ms": lap_ms, "counts": counts, "tyre_visual_compound": tyre,
        "tyre_visual_compound_name": "Soft", "tyre_age_laps": 2, "fuel_in_tank_start": 20.0,
    }], schema.LAP_SCHEMA)
    write(layout.STINTS_FILE, [{"stint_index": 0}], schema.STINT_SCHEMA)
    write(layout.TRACES_FILE, [
        {"distance_m": m, "time_ms": lap_ms * m / LENGTH}
        for m in range(LENGTH + 1) if m not in without
    ], schema.TRACE_SCHEMA)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(tmp_path)


def find(paths: Paths, formula: int = 0, exclude: str = "0") -> ReferenceLap | None:
    return make_provider(paths)(TRACK, formula, ASSISTS, "dry", exclude)


# ---------------------------------------------------------------- which lap


def test_the_best_lap_of_the_same_car_type_with_its_name(paths: Paths) -> None:
    add_drive(paths, "11", 52_000)
    add_drive(paths, "12", 51_000)
    add_drive(paths, "13", 45_000, formula=8)
    found = find(paths)
    assert (found.kind, found.lap_time_ms) == (REF_PAST, 51_000)
    assert (found.session_uid, found.lap_number) == ("12", 3)
    assert found.date == local_day("2026-10-09T12:00:00+00:00").isoformat()
    assert found.label.startswith("lap 3 on 9 October")
    assert find(paths, formula=8).lap_time_ms == 45_000


@pytest.mark.parametrize("other", [
    {"formula": 8}, {"formula": None}, {"assists": "no assists, manual gearbox"},
    {"track": 91}, {"tyre": 8}, {"counts": False},
])
def test_no_reference_when_only_other_laps_exist(paths: Paths, other: dict) -> None:
    add_drive(paths, "11", **other)
    assert find(paths) is None


def test_the_drive_being_driven_is_left_out(paths: Paths) -> None:
    add_drive(paths, "11")
    assert find(paths, exclude="11") is None


def test_an_empty_or_broken_library_gives_none(paths: Paths, monkeypatch) -> None:
    assert find(paths) is None
    add_drive(paths, "11")
    monkeypatch.setattr("f1dc.store.catalog.RETRIES", 1)
    (layout.session_dir(paths, "11") / layout.LAPS_FILE).write_bytes(b"broken")
    assert find(paths) is None


def test_a_trace_that_cannot_be_read_gives_none(paths: Paths, monkeypatch) -> None:
    add_drive(paths, "11")
    monkeypatch.setattr(reference.catalog, "get_trace", lambda *_a: 1 / 0)
    assert find(paths) is None


# ---------------------------------------------------------------- times by metre


def test_a_time_is_at_its_metre_and_not_at_its_row(paths: Paths) -> None:
    add_drive(paths, "11", without=(100, 101, 999))
    found = find(paths)
    assert len(found.time_ms) == LENGTH + 1
    for metre in (0, 99, 100, 101, 102, 500, 998.5, 999.5, 1000, 1000.4):
        assert found.time_at(metre) == pytest.approx(min(metre, 1000) * 50, abs=0.1), metre


def test_a_trace_that_starts_late_or_has_a_gap_has_no_time_there(paths: Paths) -> None:
    add_drive(paths, "11", without=(*range(40), *range(500, 540)))
    found = find(paths)
    assert found.time_at(10) is None and found.time_at(520) is None
    assert found.time_at(40) == pytest.approx(2000)
    assert found.time_at(540) == pytest.approx(27_000)


def test_a_gap_in_the_values_stays_a_gap() -> None:
    times = times_by_metre([0, 1, 2, 4, 5, 6], [0, 10, NAN, NAN, 50, 60])
    assert np.array_equal(times, [0, 10, NAN, NAN, NAN, 50, 60], equal_nan=True)


def test_a_trace_that_ends_early_never_gives_the_lap_time() -> None:
    """The lap time belongs at the line, not wherever a recording stopped."""
    lap = ReferenceLap(REF_PAST, 50_000, times_by_metre(range(401), np.arange(401) * 50.0))
    assert lap.time_at(399.5) == pytest.approx(19_975)
    assert lap.time_at(700) is None


@pytest.mark.parametrize("last_sample", [998.6, 996.2, 999.9, 1001.5])
def test_the_best_lap_of_this_drive_is_by_metre_too(last_sample: float) -> None:
    """The last sample is often a metre or two before the line, so the trace's row for the
    line isn't at the line's index."""
    engine = LiveEngine()
    engine.session = SimpleNamespace(
        session_category="race", track_length=LENGTH, session_type_name="Race", formula=0,
        weather_name="clear", track_temperature=30, ai_difficulty=80, steering_assist=0,
        braking_assist=0, ers_assist=0, drs_assist=0, dynamic_racing_line=0, gearbox_assist=1,
    )
    engine.status = SimpleNamespace(
        visual_tyre_compound=16, tyres_age_laps=4, fuel_in_tank=20.0, traction_control=2,
        anti_lock_brakes=1,
    )
    engine.session_uid = 77
    engine.traces = TraceBuilder()
    for frame, distance in enumerate([*np.arange(0.3, 995, 1.7), last_sample]):
        engine.traces.on_lap_data(frame, 2, distance, distance * 50, 0)
        engine.traces.on_telemetry(frame, 180, 1, 0, 0, 5, 11_000, 0)
    engine._close_lap(_LapFlags(2, tyre_age=1, fuel=21.0), 50_000)
    best = engine.session_best
    assert (best.kind, best.lap_number, best.session_uid) == (REF_SESSION, 2, "77")
    for metre in (0, 10.5, 500, 994, 997.5, 999, 1000):
        assert best.time_at(metre) == pytest.approx(metre * 50, abs=5), metre
    assert best.context["tyre_age_laps"] == 1 and best.context["fuel_in_tank_start"] == 21.0

    engine.flags = _LapFlags(9, tyre_age=1, fuel=21.4)
    assert engine._compared(best).differs == ()
    engine.status.visual_tyre_compound = 17
    engine.session.weather_name = "light rain"
    assert engine._compared(best).differs == (
        "tyre: soft, now medium", "weather: clear, now light rain")


# ---------------------------------------------------------------- what differs


def test_what_differs_in_plain_words(paths: Paths) -> None:
    add_drive(paths, "11")
    then = find(paths).context
    assert differences(dict(then), then) == ()
    now = {
        **then, "session_type_name": "Time Trial", "tyre": "Medium", "tyre_age_laps": 1,
        "fuel_in_tank_start": 10.0, "weather_name": "overcast", "track_temp_c": 35,
        "ai_difficulty": 0,
    }
    assert differences(now, then) == (
        "type of session: race, now time trial", "tyre: soft, now medium",
        "tyre age: 2 laps, now 1 lap", "fuel at the start: 20.0 kg, now 10.0 kg",
        "weather: clear, now overcast", "track: 30 °C, now 35 °C",
    )
    assert differences({**then, "ai_difficulty": 90}, then) == ("AI difficulty: 80, now 90",)
    assert differences(then, {**then, "tyre": None}) == ("tyre: not known, now soft",)


def test_a_lap_without_conditions_is_left_as_it_is() -> None:
    lap = ReferenceLap(REF_PAST, 50_000, np.arange(3.0))
    assert LiveEngine()._compared(lap) is lap
    assert replace(lap, context={}).differs == ()


def test_the_year_is_only_named_when_it_is_another_one() -> None:
    from datetime import date

    this_year = date.today().year
    assert day_in_words(date(this_year, 10, 9)) == "9 October"
    assert day_in_words(date(2019, 1, 31)) == "31 January 2019"
