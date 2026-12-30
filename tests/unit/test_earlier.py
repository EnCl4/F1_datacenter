"""Feature 010, D10, D12, D14 -- what earlier drives say. Every library here is made by the
test, with known temperatures, stops and places."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from f1dc.config import Paths
from f1dc.live.earlier import Earlier, load, shape_of, stop_losses
from f1dc.store import catalog, layout, schema

TRACK, LENGTH = 90, 1000
RACE, TRIAL = 10, 13
NOTHING = Earlier()


def laps_of(times: list[int], stops: tuple[int, ...] = (), **changes) -> list[dict]:
    """Laps 1, 2, 3...; a stop on lap 4 means into the pits on lap 4, out on lap 5."""
    laps = []
    for number, ms in enumerate(times, start=1):
        done = sum(stop < number for stop in stops)
        pit = 1 if number in stops else 2 if number - 1 in stops else 0
        laps.append({
            "lap_number": number, "lap_time_ms": ms, "counts": number > 1 and not pit,
            "pit_status": pit, "num_pit_stops": done, "under_safety_car": False,
            "stint_index": sum(stop + 1 < number for stop in stops),
        })
    for number, change in changes.items():
        laps[int(number.removeprefix("lap")) - 1].update(change)
    return laps


#: Lap in + 3 s, lap out + 20 s, against a middle of 80 s: 23 s.
ONE_STOP = laps_of([90_000, 79_000, 80_000, 82_000, 83_000, 100_000, 78_000], stops=(5,))


def add_drive(
    paths: Paths, uid: str, day: int, laps: list[dict] | None = None, *, formula: int = 0,
    session_type: int = RACE, track: int = TRACK, engine: list[float] | None = None,
    shape_from: tuple[float, float] | None = None, trace_to: int = LENGTH,
) -> None:
    folder = layout.session_dir(paths, uid)
    folder.mkdir(parents=True)
    laps = laps if laps is not None else laps_of([90_000, 80_000])

    def write(name: str, rows: list[dict], table) -> None:
        pq.write_table(
            schema.table_from_rows([{"session_uid": uid, **row} for row in rows], table),
            folder / name)

    write(layout.SESSION_FILE, [{
        "started_at": f"2019-10-{day:02}T12:00:00+00:00", "track_id": track, "formula": formula,
        "track_length_m": LENGTH, "session_type": session_type,
        "session_category": "race" if session_type == RACE else "time_trial",
    }], schema.SESSION_SCHEMA)
    write(layout.LAPS_FILE, laps, schema.LAP_SCHEMA)
    write(layout.STINTS_FILE, [{"stint_index": 0}], schema.STINT_SCHEMA)
    if engine is not None:
        write(layout.LAP_CAR_FILE, [
            {"lap_number": n, "engine_temp_max": t} for n, t in enumerate(engine, start=1)
        ], schema.LAP_CAR_SCHEMA)
    if shape_from is not None:
        x, z = shape_from
        write(layout.TRACES_FILE, [
            {"lap_number": 2, "distance_m": m, "time_ms": 80.0 * m, "x": x + m, "z": z - m}
            for m in range(trace_to + 1)
        ], schema.TRACE_SCHEMA)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(tmp_path)


def ask(paths: Paths, **changes) -> Earlier:
    asked = {"track_id": TRACK, "formula": 0, "session_type": RACE, "exclude_uid": "0", **changes}
    return load(paths, **asked)


# ---------------------------------------------------------------- nothing known


def test_an_empty_library_knows_nothing(paths: Paths) -> None:
    assert ask(paths) == NOTHING


def test_files_that_cannot_be_read_are_not_known(paths: Paths, monkeypatch) -> None:
    monkeypatch.setattr(catalog, "RETRIES", 1)
    add_drive(paths, "11", 1, ONE_STOP, engine=[120.0] * 7, shape_from=(0, 0))
    folder = layout.session_dir(paths, "11")
    (folder / layout.LAP_CAR_FILE).write_bytes(b"broken")
    (folder / layout.TRACES_FILE).write_bytes(b"broken")
    found = ask(paths)
    assert (found.engine_c, found.engine_from, found.shape) == (None, None, None)
    assert found.stop_loss_s == 23.0  # one broken file doesn't take the others away
    (folder / layout.LAPS_FILE).write_bytes(b"broken")
    assert ask(paths) == NOTHING


def test_the_drive_being_driven_is_left_out(paths: Paths) -> None:
    add_drive(paths, "11", 1, ONE_STOP, engine=[120.0] * 7, shape_from=(0, 0))
    assert ask(paths, exclude_uid="11") == NOTHING
    assert ask(paths, exclude_uid=11) == NOTHING


# ---------------------------------------------------------------- engine


def test_the_usual_engine_temperature_is_of_the_last_five_drives(paths: Paths) -> None:
    add_drive(paths, "10", 1, engine=[0, 200.0])  # the sixth newest
    for day, highest in enumerate((121.0, 125.0, 122.0, 123.0, 124.0), start=2):
        add_drive(paths, f"1{day}", day, engine=[190.0, highest])  # lap 1 doesn't count
    add_drive(paths, "20", 20, engine=[0, 150.0], formula=8)
    add_drive(paths, "21", 21, engine=[0, 150.0], session_type=TRIAL)
    add_drive(paths, "22", 22, engine=[0, 150.0], track=91)
    add_drive(paths, "23", 23)  # processed before this file existed
    found = ask(paths)
    assert (found.engine_c, found.engine_from) == (123.0, "5 drives here")
    trial = ask(paths, session_type=TRIAL)
    assert (trial.engine_c, trial.engine_from) == (150.0, "1 drive here")


def test_a_lap_without_a_temperature_is_no_zero(paths: Paths) -> None:
    add_drive(paths, "11", 1, laps_of([90_000, 80_000, 80_000]),
              engine=[120.0, float("nan"), 121.0])
    assert ask(paths).engine_c == 121.0


# ---------------------------------------------------------------- stops


def test_the_time_lost_is_from_the_newest_race_with_a_stop(paths: Paths) -> None:
    slower = [dict(lap) for lap in ONE_STOP]
    slower[5]["lap_time_ms"] += 5000
    add_drive(paths, "11", 1, slower)
    add_drive(paths, "12", 9, ONE_STOP)
    add_drive(paths, "13", 10)  # no stop
    add_drive(paths, "14", 11, slower, formula=8)
    add_drive(paths, "15", 12, slower, track=91)
    add_drive(paths, "16", 13, slower, session_type=TRIAL)
    found = ask(paths)
    assert found.stop_loss_s == 23.0
    assert found.stop_from == "your race here on 9 October 2019"
    assert ask(paths, formula=8).stop_loss_s == 28.0
    assert ask(paths, formula=5).stop_loss_s is None


def test_several_stops_give_each_their_own_loss() -> None:
    times = [90_000, 80_000, 80_000, 80_000, 83_000, 100_000,
             78_000, 78_000, 78_000, 80_000, 97_000, 78_000]
    assert stop_losses(laps_of(times, stops=(5, 10))) == [23_000, 21_000]


@pytest.mark.parametrize("why, laps", [
    ("safety car on the lap in", {"lap5": {"under_safety_car": True}}),
    ("safety car on the lap out", {"lap6": {"under_safety_car": True}}),
    ("the lap out was never finished", {"lap6": {"lap_time_ms": None}}),
    ("only two normal laps before", {"lap3": {"counts": False}}),
    ("no new tyres: a drive-through", {"lap7": {"stint_index": 0}}),
    ("no stop was counted", {"lap6": {"num_pit_stops": 0}}),
])
def test_a_stop_that_says_nothing_is_left_out(why: str, laps: dict) -> None:
    times = [lap["lap_time_ms"] for lap in ONE_STOP]
    assert stop_losses(laps_of(times, stops=(5,))) == [23_000]
    assert stop_losses(laps_of(times, stops=(5,), **laps)) == [], why


# ---------------------------------------------------------------- shape


def test_the_shape_is_of_the_newest_drive_with_a_full_lap(paths: Paths) -> None:
    add_drive(paths, "11", 1, shape_from=(100, 0))
    add_drive(paths, "12", 2, shape_from=(200, 0), formula=8, session_type=TRIAL)
    add_drive(paths, "13", 3, shape_from=(300, 0), trace_to=900)
    add_drive(paths, "14", 4, laps_of([80_000, 80_000], lap2={"pit_status": 1}),
              shape_from=(400, 0))
    add_drive(paths, "15", 5)
    shape = ask(paths).shape
    assert len(shape) == 125
    assert shape[:2] == [[200.0, 0.0], [208.0, -8.0]] and shape[-1] == [1192.0, -992.0]


def test_a_lap_with_a_gap_is_no_shape_but_a_missing_metre_is() -> None:
    x = np.arange(LENGTH + 1, dtype=np.float32)
    holes = x.copy()
    holes[[8, 999]] = np.nan
    assert shape_of(holes, x, LENGTH)[1] == [8.0, 8.0]
    holes[300:330] = np.nan
    assert shape_of(holes, x, LENGTH) is None
    assert shape_of(np.full(LENGTH + 1, np.nan), x, LENGTH) is None


def test_the_published_loss_comes_before_the_own_stops(tmp_path: Path) -> None:
    """D12: real F1's value where there is one, also without any library."""
    found = load(Paths(tmp_path), 3, 0, RACE, "0")
    assert (found.stop_loss_s, found.stop_from) == (24.8, "real F1, may be a few seconds off")
    assert found.engine_c is None
    assert load(Paths(tmp_path), 28, 0, RACE, "0").stop_loss_s is None  # Portimao: none found


def test_every_published_loss_is_a_circuit_of_the_game() -> None:
    from f1dc.live.stop_loss import PUBLISHED
    from f1dc.wire.f1_2023.enums import TRACKS

    assert set(PUBLISHED) <= set(TRACKS)
    assert all(15 < seconds < 35 for seconds in PUBLISHED.values())
