"""Feature 012, T5 -- from the recording of a drive in Assetto Corsa to the library's tables.

Two sources: made-up drives of the stand-in game, and the recorded test drive, which is only on
the owner's computer. Its lap times aren't written here, because the repository is public.
"""

from __future__ import annotations

import json
import os
import shutil
from itertools import pairwise
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.parquet as pq
import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.analysis import car, compare, library, race, zones
from rdc.analysis.compare import CompareError
from rdc.capture.rawlog import iter_records
from rdc.config import Paths
from rdc.ingest import INGEST_VERSION, INGEST_VERSIONS
from rdc.ingest.ac import sessions
from rdc.ingest.pipeline import EXIT_OK, run_ingest
from rdc.models import GAME_ASSETTO_CORSA, GAME_F1_23
from rdc.store import catalog, layout
from rdc.store.waiting import WaitingDrive, count_waiting, read_waiting, waiting_path
from rdc.wire.ac import CopyCodec
from rdc.wire.header import AC_COPY, AC_LAYOUT_UNKNOWN, decode_header
from tests.ac_recording import AcRecording, race_ini, settings
from tests.conftest import FIXTURE
from tests.integration.test_ingest_idempotent import digest

UID = "7001"
SLICE = Path(__file__).parents[1] / "fixtures" / "ac_slice.f1raw"
TEST_DRIVE = Path("C:/RDC-test-data/assetto-corsa/recordings")
WHEELS = ("fl", "fr", "rl", "rr")


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


def ingest(paths: Paths, **options) -> dict[str, dict]:
    assert run_ingest(paths, **options) == EXIT_OK
    return {item["session_uid"]: item for item in catalog.list_sessions(paths)[1]}


def laps_of(paths: Paths, uid: str = UID) -> dict[int, dict]:
    return {lap["lap_number"]: lap for lap in catalog.get_laps(paths, uid)}


def reasons(paths: Paths, uid: str = UID) -> list[str | None]:
    return [lap["exclusion_reason"] for lap in catalog.get_laps(paths, uid)]


# --------------------------------------------------------------------------------------
# Laps
# --------------------------------------------------------------------------------------


def test_clean_laps_count_and_have_the_times_of_the_game(paths: Paths) -> None:
    """All laps take equally long, so only the number of finished laps tells them apart."""
    with AcRecording(paths, pit_lane_ms=2000) as recording:
        for _ in range(3):
            recording.drive_lap()
        recording.drive(3)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert [lap["lap_time_ms"] for lap in laps.values()] == [15_000] * 3 + [None]
    for number in (1, 2, 3):
        assert laps[number]["sectors_ms"] == [4000, 5000, 6000]
        assert [laps[number][f"sector{i}_ms"] for i in (1, 2, 3)] == [4000, 5000, 6000]
        assert laps[number]["sectors_start_m"] == pytest.approx([267, 600], abs=2)
        assert laps[number]["sector2_start_m"] == laps[number]["sectors_start_m"][0]
        assert (laps[number]["off_track_ms"], laps[number]["sector_sum_mismatch"]) == (0, False)
    assert reasons(paths) == ["pit", None, None, "incomplete"]
    assert (session["num_laps"], session["num_counting_laps"], session["num_full_laps"]) == (
        4,
        2,
        3,
    )
    assert (session["best_lap_ms"], session["best_lap_number"]) == (15_000, 2)
    assert session["duration_s"] == pytest.approx(48, abs=0.1)
    assert (session["loss_pct"], session["started_late"], session["incomplete"]) == (
        0,
        False,
        False,
    )


def test_the_grid_has_one_row_per_metre_and_ends_with_the_lap_time(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        for _ in range(2):
            recording.drive_lap()
    ingest(paths)
    for number in (1, 2):
        trace = catalog.get_trace(paths, UID, number)
        *before_the_line, line = trace["distance_m"]
        assert before_the_line == list(range(len(before_the_line)))
        # As for F1 23, there is no row between the last copy and the line.
        assert line == 1000 and len(before_the_line) >= 998
        assert trace["time_ms"][-1] == 15_000
        assert trace["time_ms"][500] == pytest.approx(7500, abs=2)
        assert None not in trace["speed_kph"]
        assert set(trace["gear"]) == {4.0}, "the game counts from reverse"


@pytest.mark.parametrize("sectors", [(15_000,), (7000, 8000), (3000, 4000, 5000, 6000)])
def test_the_circuit_decides_how_many_sectors_there_are(paths: Paths, sectors) -> None:
    with AcRecording(paths, sectors_ms=sectors) as recording:
        recording.drive_lap()
    ingest(paths)
    lap = laps_of(paths)[1]
    assert lap["sectors_ms"] == list(sectors)
    assert len(lap["sectors_start_m"]) == len(sectors) - 1
    assert [lap[f"sector{i + 1}_ms"] for i in range(3)] == [*sectors, None, None][:3]
    assert (lap["lap_time_ms"], lap["sector_sum_mismatch"]) == (sum(sectors), False)


def test_a_lap_off_the_track_is_marked_and_does_not_count(paths: Paths) -> None:
    with AcRecording(paths, pit_lane_ms=1000) as recording:
        for number, wheels in ((1, 4), (2, 4), (3, 3)):
            recording.drive(5)
            recording.game.set(tyres_out=wheels)
            recording.drive(2)
            recording.game.set(tyres_out=0)
            recording.drive_lap()
            assert recording.game.graphics.completed_laps == number
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    # The first one was in the pit lane too, and still says how long it was off the track.
    assert reasons(paths)[:3] == ["pit", "off_track", None]
    assert [laps[n]["off_track_ms"] for n in (1, 2, 3)] == pytest.approx([2000, 2000, 0], abs=20)
    assert session["best_lap_number"] == 3
    places = car.excursions(paths, UID)
    assert [place["lap_number"] for place in places] == [1, 2]
    assert places[0]["length_m"] == pytest.approx(2 / 15 * 1000, abs=3)
    assert (places[0]["wheels"], places[0]["surface"]) == ("fl,fr,rl,rr", None)
    off = catalog.get_trace(paths, UID, 2)["off_track"]
    assert 130 <= sum(off) <= 136 and set(off) == {0.0, 1.0}


def test_off_the_track_over_the_line_belongs_to_both_laps(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive(14)
        recording.game.set(tyres_out=4)
        recording.drive(2)
        recording.game.set(tyres_out=0)
        recording.drive_lap()
    ingest(paths)
    laps = laps_of(paths)
    assert [laps[n]["off_track_ms"] for n in (1, 2)] == pytest.approx([1000, 1000], abs=25)
    assert reasons(paths)[:2] == ["off_track", "off_track"]


def test_the_position_goes_back_before_the_lap_is_finished(paths: Paths) -> None:
    """Measured at one of the three finishes of the test drive: such a copy, read as a car that
    drove back, would delete the whole lap."""
    with AcRecording(paths) as recording:
        recording.drive(14.9)
        recording.game.set(normalized_position=0.0002, current_time_ms=14_999)
        recording.copy()
        recording.drive_lap()
        recording.drive(1)
    ingest(paths)
    assert laps_of(paths)[1]["lap_time_ms"] == 15_000
    assert catalog.get_trace(paths, UID, 1)["distance_m"] == list(range(1001))
    assert catalog.get_trace(paths, UID, 2)["distance_m"][0] == 0


def test_a_first_lap_in_a_race_does_not_count(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.game.set(session=2, number_of_laps=5)
        for _ in range(2):
            recording.drive_lap()
        recording.drive(1)
    session = ingest(paths)[UID]
    assert (session["session_type_name"], session["session_category"]) == ("Race", "race")
    assert session["total_laps"] == 5
    assert reasons(paths) == ["first_lap", None, "incomplete"]
    with pytest.raises(CompareError, match="no data about your car"):
        race.race(paths, UID)


# --------------------------------------------------------------------------------------
# Old values, gaps and more than one recording
# --------------------------------------------------------------------------------------


def test_values_of_the_drive_before_are_not_used(paths: Paths) -> None:
    """After a restart, the lap clock, the position and the car are old for a moment."""
    with AcRecording(paths, time_limit_ms=60_000) as recording:
        recording.game.set(
            current_time_ms=51_000, normalized_position=0.6, last_time_ms=99_000,
            fuel=5.0, tyre_wear=[80.0] * 4,
        )  # fmt: skip
        recording.copy()
        recording.copy()
        recording.game.set(last_time_ms=0, fuel=30.0, tyre_wear=[100.0] * 4)
        recording.pit = (True, True)
        recording.drive(0.1)
        recording.pit = None
        recording.drive_lap()
        recording.drive(1)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert list(laps) == [1, 2]
    assert (laps[1]["lap_time_ms"], laps[1]["fuel_in_tank_start"]) == (15_000, 30.0)
    assert (laps[1]["tyre_wear_start_fl"], laps[1]["tyre_age_laps"]) == (0.0, 0)
    assert laps[1]["num_pit_stops"] == 0
    assert (session["started_late"], len(catalog.get_stints(paths, UID))) == (False, 1)
    assert catalog.get_trace(paths, UID, 1)["distance_m"] == list(range(1001))


def test_a_car_that_is_not_there_yet_has_no_values(paths: Paths) -> None:
    car_values = {"fuel": 30.0, "tyre_wear": [100.0] * 4, "tyre_pressure": [35.0] * 4,
                  "tyre_core_temp": [80.0] * 4, "air_temp": 26.0, "road_temp": 34.0}  # fmt: skip
    with AcRecording(paths) as recording:
        recording.game.set(**{name: [0.0] * 4 if isinstance(value, list) else 0.0
                              for name, value in car_values.items()})  # fmt: skip
        recording.drive(0.24)
        recording.game.set(**car_values)
        recording.drive_lap()
    session = ingest(paths)[UID]
    lap = laps_of(paths)[1]
    assert (session["air_temp_c"], session["track_temp_c"]) == (26, 34)
    assert (lap["fuel_in_tank_start"], lap["tyre_wear_start_fl"], lap["tyre_wear_fl"]) == (30, 0, 0)
    assert lap["tyre_age_laps"] == 0
    assert car.timeline(paths, UID)["conditions"] == [
        {"session_time_s": pytest.approx(0.2, abs=0.1), "lap_number": 1, "weather": "mid clear",
         "track_temp_c": 34, "air_temp_c": 26}
    ]  # fmt: skip


def test_a_gap_is_missing_in_the_trace_and_counted_as_loss(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.drive(5)
        recording.drive(0.512, record=False)
        recording.drive_lap()
    session = ingest(paths)[UID]
    speed = catalog.get_trace(paths, UID, 2)["speed_kph"]
    missing = [metre for metre, value in enumerate(speed) if value is None]
    assert missing == list(range(missing[0], missing[-1] + 1))
    assert len(missing) == pytest.approx(0.512 / 15 * 1000, abs=3)
    [recorded] = pq.read_table(
        layout.session_dir(paths, UID) / layout.RECORDINGS_FILE, partitioning=None
    ).to_pylist()
    assert recorded["frames_lost"] == 32
    copies = recorded["packets_received"] - 5  # without the state and the files
    assert recorded["loss_pct"] == session["loss_pct"] == round(3200 / (copies + 32), 4)
    assert reasons(paths)[1] is None, "half a second hardly hides anything"


def test_a_recorder_that_was_started_again_gives_one_drive(paths: Paths) -> None:
    """The lap that lies in both recordings has its time and a gap, and doesn't count: nobody
    knows whether the car stayed on the track meanwhile."""
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.drive(2)
        recording.restart_recorder(away_s=3)
        recording.drive_lap()
        recording.drive_lap()
        recording.pause(4)
        recording.drive(1)
    drives = ingest(paths)
    assert list(drives) == [UID]
    laps = laps_of(paths)
    assert [lap["lap_time_ms"] for lap in laps.values()] == [15_000] * 3 + [None]
    assert reasons(paths) == [None, "incomplete", None, "incomplete"]
    # The first sector ended while nobody was looking, but the game still showed its time.
    assert laps[2]["sectors_ms"] == [4000, 5000, 6000]
    assert laps[2]["sectors_start_m"] == [], "where the second one began wasn't seen"
    speed = catalog.get_trace(paths, UID, 2)["speed_kph"]
    assert speed[100] and speed[200] is None and speed[400]
    assert drives[UID]["duration_s"] == pytest.approx(46, abs=0.1), "without the pause"
    assert (drives[UID]["loss_pct"], drives[UID]["started_late"]) == (0, False)
    assert catalog.get_session(paths, UID)["recording_parts"] == 2


def test_laps_that_nobody_saw_have_only_what_the_game_still_shows(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.drive(2)
        recording.restart_recorder(away_s=30)
        recording.drive(2)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    # Lap 2 began in the first recording and lap 4 in the second; lap 3 was never seen.
    assert [laps[n]["lap_time_ms"] for n in (1, 2, 3, 4)] == [15_000, None, 15_000, None]
    assert reasons(paths) == [None, *["incomplete"] * 3]
    unseen = {"stint_index": 0, "sectors_ms": [None, None, 6000]}
    assert {name: laps[3][name] for name in unseen} == unseen
    for name in (
        "off_track_ms",
        "pit_status",
        "fuel_in_tank_start",
        "tyre_wear_fl",
        "tyre_age_laps",
    ):
        assert laps[3][name] is None
    assert session["num_full_laps"] == 2
    assert [row["lap_number"] for row in car.lap_car(paths, UID)] == [1, 2, 4]


def test_a_recording_that_started_late(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_unseen(20)
        recording._log.close()
        recording.logs.pop().unlink()
        recording._open()
        recording.drive_lap()
        recording.drive_lap()
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert session["started_late"]
    assert [lap["lap_time_ms"] for lap in laps.values()] == [15_000] * 3 + [None]
    assert reasons(paths) == ["incomplete", "incomplete", None, "incomplete"]
    assert laps[2]["fuel_in_tank_start"] is None, "it wasn't seen at the start of the lap"
    assert laps[3]["tyre_age_laps"] is None, "nobody saw when these tyres were new"


def test_a_lap_that_begins_again_keeps_only_its_last_try(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.game.set(tyres_out=4)
        recording.drive(8)
        recording.game.set(tyres_out=0)
        recording.made_up._start_clock()
        recording.drive_lap()
    ingest(paths)
    lap = laps_of(paths)[2]
    assert (lap["lap_time_ms"], lap["off_track_ms"], lap["counts"]) == (15_000, 0, True)
    assert lap["sectors_ms"] == [4000, 5000, 6000]
    assert [place["lap_number"] for place in car.excursions(paths, UID)] == []


def test_a_drive_without_a_full_lap_is_kept_as_for_f1_23(paths: Paths) -> None:
    with AcRecording(paths, sectors_ms=(90_000,)) as recording:
        recording.drive(60)
    session = ingest(paths)[UID]
    assert (session["num_laps"], session["num_full_laps"]) == (1, 0)
    assert session["best_lap_ms"] is None
    assert reasons(paths) == ["incomplete"]


def test_a_recording_without_a_copy_is_no_drive(paths: Paths) -> None:
    with AcRecording(paths):
        pass
    assert ingest(paths) == {}
    assert count_waiting(paths) == []


# --------------------------------------------------------------------------------------
# The car
# --------------------------------------------------------------------------------------


def test_a_tyre_change_begins_a_new_stint(paths: Paths) -> None:
    def pit_stop(recording: AcRecording) -> None:
        recording.pit = (False, True)
        recording.drive(1)
        recording.pit = (True, True)
        recording.game.set(tyre_wear=[100.0] * 4, fuel=40.0)
        recording.drive(1)
        recording.pit = None

    with AcRecording(paths) as recording:
        for lap in range(1, 6):
            recording.game.set(tyre_wear=[100.0 - lap, 99.5, 100.0, 100.0], fuel=30.0 - lap)
            if lap == 3:
                recording.drive(1)
                pit_stop(recording)
            recording.drive_lap()
        recording.drive(1)
    ingest(paths)
    laps = laps_of(paths)
    assert [lap["tyre_age_laps"] for lap in laps.values()] == [0, 1, 2, 1, 2, 3]
    assert [laps[3][name] for name in ("tyre_wear_start_fl", "tyre_wear_fl")] == [2.0, 0.0]
    assert [lap["num_pit_stops"] for lap in laps.values()] == [0, 0, 1, 1, 1, 1]
    assert [lap["pit_status"] for lap in laps.values()] == [0, 0, 2, 0, 0, 0]
    stints = catalog.get_stints(paths, UID)
    assert [(s["start_lap"], s["end_lap"], s["tyre_age_start_laps"]) for s in stints] == [
        (1, 3, 0), (4, 6, 1),
    ]  # fmt: skip
    assert {s["tyre_visual_compound_name"] for s in stints} == {"Test tyre (TT)"}
    assert [lap["stint_index"] for lap in laps.values()] == [0, 0, 0, 1, 1, 1]
    rows = {row["lap_number"]: row for row in car.lap_car(paths, UID)}
    assert [row["tyre_change_in_lap"] for row in rows.values()] == [False] * 2 + [True] + [
        False
    ] * 3
    fuel = [rows[3][f"fuel_{name}_kg"] for name in ("start", "end", "used")]
    assert fuel == [28, 40, 1], "what was filled in isn't taken off"


def test_without_tyre_wear_the_age_is_not_known(paths: Paths) -> None:
    """Nothing would show that the tyres were changed."""
    with AcRecording(paths, shows={"aid_tyre_rate": 0.0}) as recording:
        recording.drive_lap()
    ingest(paths)
    assert [lap["tyre_age_laps"] for lap in laps_of(paths).values()] == [None, None]


def test_a_value_that_never_moves_is_not_a_measurement(paths: Paths) -> None:
    """The made-up car doesn't simulate its brakes, tyres and pressures until a test does."""
    with AcRecording(paths) as recording:
        recording.drive(5)
        recording.game.set(tyre_core_temp=[81.0, 80.0, 80.0, 80.0])
        recording.drive_lap()
    ingest(paths)
    [row, *_] = car.lap_car(paths, UID)
    trace = catalog.get_trace(paths, UID, 1)
    for wheel in WHEELS:
        assert row[f"brake_max_{wheel}"] is row[f"pressure_avg_{wheel}"] is None
        assert set(trace[f"brake_{wheel}"]) == {None}
        assert None not in trace[f"tyre_inner_{wheel}"]
        assert row[f"tyre_inner_max_{wheel}"] == (81 if wheel == "fl" else 80)


def test_what_the_game_does_not_give_is_empty_and_never_zero(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
    session = ingest(paths)[UID]
    for name in (
        "weather",
        "ai_difficulty",
        "total_laps",
        "assist_traction_control",
        "track_layout",
    ):
        assert session[name] is None, name
    lap = laps_of(paths)[1]
    for name in ("fuel_remaining_laps", "penalties_s", "corner_cutting_warnings", "valid",
                 "tyre_actual_compound", "is_in_lap", "is_out_lap", "under_safety_car"):  # fmt: skip
        assert lap[name] is None, name
    [row, *_] = car.lap_car(paths, UID)
    for name in ("engine_temp_max", "ers_start_mj", "drs_pct", "damage_engine", "fuel_mix",
                 "gap_ahead_ms_at_line", "penalties_s"):  # fmt: skip
        assert row[name] is None, name
    assert (row["brake_bias"], row["damage_increased"]) == ("0", False)
    assert set(catalog.get_trace(paths, UID, 1)["drs"]) == {None}
    assert car.tyre_sets(paths, UID) == car.field(paths, UID)["cars"] == []
    assert library.setups(paths) == {"items": [], "waiting": 0}


def test_damage_says_only_that_it_grew(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        for lap in range(3):
            recording.drive(1)
            recording.game.set(car_damage=[0.0, 5.0 if lap else 0.0, 0.0, 0.0, 0.0])
            recording.drive_lap()
    ingest(paths)
    assert max(car.lap_car(paths, UID)[-1]["car_damage"]) == 5.0
    assert [row["damage_increased"] for row in car.lap_car(paths, UID)] == [
        False,
        True,
        False,
        False,
    ]


# --------------------------------------------------------------------------------------
# The session
# --------------------------------------------------------------------------------------


def test_names_and_conditions_of_the_drive(paths: Paths) -> None:
    with AcRecording(paths, layout="short") as recording:
        recording.game.set(wind_speed=4.5, surface_grip=0.98, air_temp=25.6)
        recording.drive_lap()
        recording.game.set(air_temp=27.0)
        recording.drive(1)
    session = ingest(paths)[UID]
    expected = {
        "game": "assetto_corsa",
        "car_name": "Test car GT",
        "car_type_name": "Test car GT",
        "track_name": "Test circuit",
        "track_layout": "short",
        "track_length_m": 1000,
        "session_type": 0,
        "session_type_name": "Practice",
        "session_category": "practice",
        "weather_name": "mid clear",
        "air_temp_c": 26,
        "track_temp_c": 34,
        "wind_kmh": None,
        "network_game": False,
        "started_at": "2026-01-02T10:00:00+00:00",
        "ended_naturally": True,
        "ingest_version": INGEST_VERSIONS[GAME_ASSETTO_CORSA],
    }
    assert {name: session[name] for name in expected} == expected
    assert session["grip"] == pytest.approx(0.98)
    assert min(session["track_id"], session["formula"]) >= 1_000_000_000
    [recorded] = pq.read_table(
        layout.session_dir(paths, UID) / layout.RECORDINGS_FILE, partitioning=None
    ).to_pylist()
    assert (recorded["packet_format"], recorded["game_version"]) == (1, "1.16.4")
    rows = car.timeline(paths, UID)["conditions"]
    assert [(row["lap_number"], row["air_temp_c"]) for row in rows] == [(1, 26), (2, 27)]


@pytest.mark.parametrize(
    ("race_file", "level"),
    [(race_ini(), None), (race_ini(cars=8), 90), (race_ini(cars=8, online=1), None),
     (race_ini(cars=8, car="another"), None), (b"", None)],
)  # fmt: skip
def test_the_ai_level_needs_other_cars(paths: Paths, race_file: bytes, level: int | None) -> None:
    with AcRecording(paths, files=settings(race=race_file)) as recording:
        recording.drive(2)
    assert ingest(paths)[UID]["ai_difficulty"] == level


@pytest.mark.parametrize("content", [None, b"", b"rubbish"])
def test_assists_that_cannot_be_read_are_not_known(paths: Paths, content: bytes | None) -> None:
    files = settings(assists=content or b"")
    if content is None:
        del files["cfg/assists.ini"]
    with AcRecording(paths, files=files) as recording:
        recording.drive(2)
    session = ingest(paths)[UID]
    assert (session["assists_known"], session["assists_summary"]) == (False, "assists not known")


def test_a_practice_with_time_left_ended_early(paths: Paths) -> None:
    with AcRecording(paths, time_limit_ms=600_000) as recording:
        recording.drive(20)
    session = ingest(paths)[UID]
    assert (session["ended_naturally"], session["end_reason"]) == (False, "abandoned")


def test_two_drives_can_be_compared(paths: Paths) -> None:
    for uid, hour_layout, assists in (
        ("1", "", None),
        ("2", "", b"[ASSISTS]\nABS=1"),
        ("3", "x", None),
    ):
        files = settings(**({"assists": assists} if assists else {}))
        with AcRecording(paths, uid, files=files, layout=hour_layout) as recording:
            recording.drive_lap()
            recording.drive_lap()
        recording.logs[0].rename(
            recording.logs[0].with_name(f"2026-01-0{uid}T10-00-00_{uid}.f1raw")
        )
    ingest(paths)
    found = compare.compare(paths, "1:2", "2:2")
    assert found["gap"]["gap_ms"][-1] == 0
    assert (found["context"]["differs"], found["context"]["not_known"]) == (["assists_summary"], [])
    with pytest.raises(CompareError, match="different place"):
        compare.compare(paths, "1:2", "3:2")
    [first, second] = library.circuits(paths)
    assert {first["drives"], second["drives"]} == {1, 2}
    assert zones.drive_zones(paths, "1")["full_laps"] == 2


# --------------------------------------------------------------------------------------
# Drives that wait
# --------------------------------------------------------------------------------------


def record_type(paths: Paths, uid: str, session: int, **options) -> None:
    with AcRecording(paths, uid, **options) as recording:
        recording.game.set(session=session)
        recording.drive_lap()


def test_an_unmeasured_type_waits_until_a_version_knows_it(paths: Paths, monkeypatch) -> None:
    record_type(paths, "1", 1)
    record_type(paths, "2", 3)
    record_type(paths, "3", 77)
    assert ingest(paths) == {}
    assert read_waiting(paths) == {
        "1": WaitingDrive("assetto_corsa", "Qualifying", "Test circuit"),
        "2": WaitingDrive("assetto_corsa", "Hotlap", "Test circuit"),
        "3": WaitingDrive("assetto_corsa", "Unknown", "Test circuit"),
    }
    assert sum(found["drives"] for found in count_waiting(paths)) == 3
    assert all(path.name.endswith(".zst") for path in layout.raw_logs(paths))

    # Another run reads only their start, and has nothing to do.
    listed = waiting_path(paths).stat().st_mtime_ns
    events: list[dict] = []
    assert ingest(paths, on_event=events.append) == {}
    assert events == [{"event": "start", "total": 0}]
    assert waiting_path(paths).stat().st_mtime_ns == listed

    monkeypatch.setattr(sessions, "MEASURED_SESSIONS", frozenset({0, 1}))
    events.clear()
    assert list(ingest(paths, on_event=events.append)) == ["1"]
    # So small that it isn't counted, like a recording of the menus.
    assert events == [{"event": "session", "uid": "1"}, {"event": "start", "total": 0}]
    assert set(read_waiting(paths)) == {"2", "3"}


def test_an_unknown_memory_waits_without_a_look_at_its_values(paths: Paths) -> None:
    with AcRecording(paths, memory_layout=AC_LAYOUT_UNKNOWN) as recording:
        recording.drive_lap()
    assert ingest(paths) == {}
    assert read_waiting(paths) == {UID: WaitingDrive("assetto_corsa", "Unknown", "Unknown circuit")}


def test_a_waiting_drive_that_cannot_be_read_does_not_stop_the_others(paths: Paths) -> None:
    record_type(paths, "1", 2)
    ingest(paths)
    [log] = layout.raw_logs(paths)
    log.write_bytes(log.read_bytes()[:40] + b"broken" * 50)
    record_type(paths, "2", 0)
    assert list(ingest(paths)) == ["2"]


def test_a_waiting_drive_is_counted_once_in_the_progress(paths: Paths) -> None:
    record_type(paths, "1", 2, sectors_ms=(4000,))
    record_type(paths, "2", 0, sectors_ms=(4000,))
    events: list[dict] = []
    ingest(paths, on_event=events.append)
    assert events == [
        {"event": "start", "total": 2},
        {"event": "skipped", "done": 1},
        {"event": "session", "uid": "2", "done": 2},
    ]


def test_a_drive_in_the_library_is_never_taken_away(paths: Paths, monkeypatch) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
    ingest(paths)
    before = digest(paths)
    monkeypatch.setattr(sessions, "MEASURED_SESSIONS", frozenset())
    assert list(ingest(paths, force=True)) == [UID]
    assert (digest(paths), read_waiting(paths)) == (before, {})


# --------------------------------------------------------------------------------------
# Races (feature 013, design 5.1)
# --------------------------------------------------------------------------------------

MEDIUM, SOFT = "Medium (M)", "Soft (S)"


class Race(AcRecording):
    """Five laps of 15 s. The driver starts seventh, and the place changes at the line only."""

    def __init__(self, paths: Paths, uid: str = UID, *, laps: int = 5, **options) -> None:
        shows = {
            "session": 2, "number_of_laps": laps, "position": 7, "tyre_compound": MEDIUM,
        } | options.pop("shows", {})  # fmt: skip
        super().__init__(paths, uid, shows=shows, **options)

    def drive_laps(self, *places: int) -> None:
        """One lap for each place. It is there in the copy that shows the finished lap."""
        graphics = self.game.graphics
        for place in places:
            done = graphics.completed_laps
            while graphics.completed_laps == done:
                if self.made_up._after:
                    self.made_up._after[0]["position"] = place
                self.drive(0.016)

    def stop(self, box_s: float = 3.0, *, tyre: str | None = None, wear: float = 0.5) -> None:
        """Through the pit lane, and ``box_s`` in the box. New tyres come as measured: first
        their wear, and their name one copy later."""
        self.pit = (False, True)
        self.drive(0.48)
        self.pit = (True, True)
        self.drive(box_s / 2)
        if tyre:
            self.game.set(tyre_wear=[100.0 - wear] * 4, fuel=36.0)
            self.copy()
            self.game.set(tyre_compound=tyre)
        self.drive(box_s / 2)
        self.pit = (False, True)
        self.drive(0.48)
        self.pit = None


def worn(*percent: float) -> list[float]:
    return [100.0 - value for value in percent]


def stints_of(paths: Paths) -> list[tuple]:
    return [
        (s["start_lap"], s["end_lap"], s["num_laps"], s["tyre_visual_compound_name"],
         s["tyre_age_start_laps"])
        for s in catalog.get_stints(paths, UID)
    ]  # fmt: skip


def test_the_place_at_the_start_and_after_each_lap(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive_laps(4, 5, 2, 3, 1)
    session = ingest(paths)[UID]
    assert session["start_position"] == 7
    assert [lap["car_position"] for lap in laps_of(paths).values()] == [4, 5, 2, 3, 1]
    assert catalog.get_session(paths, UID)["start_position"] == 7


def test_the_time_left_is_infinite_before_the_start(paths: Paths) -> None:
    """Without a number to begin with, each lap would begin again at the next line."""
    with Race(paths) as recording:
        recording.game.graphics.session_time_left = float("inf")
        for _ in range(100):
            recording.copy()
        recording.made_up._left = recording.game.graphics.session_time_left = 0.0
        recording.drive_laps(7, 7, 7)
        recording.drive(2)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert [lap["lap_time_ms"] for lap in laps.values()] == [15_000] * 3 + [None]
    assert all(laps[n]["sectors_ms"] == [4000, 5000, 6000] for n in (1, 2, 3))
    assert session["duration_s"] == pytest.approx(47, abs=0.1)


def test_a_race_ends_at_its_finish(paths: Paths) -> None:
    with Race(paths, laps=3) as recording:
        recording.drive_laps(5, 4, 3)
        recording.game.set(tyres_out=4, position=6)
        recording.drive(2)
        recording.game.set(tyres_out=0)
        recording.stop(tyre=SOFT)
        recording.drive_lap()
        recording.restart_recorder(away_s=2)
        recording.drive(1)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert [(lap["lap_time_ms"], lap["car_position"]) for lap in laps.values()] == [
        (15_000, 5), (15_000, 4), (15_000, 3),
    ]  # fmt: skip
    assert reasons(paths) == ["first_lap", None, None]
    assert (session["ended_naturally"], session["incomplete"]) == (True, False)
    assert session["duration_s"] == pytest.approx(45, abs=0.1)
    assert {lap["num_pit_stops"] for lap in laps.values()} == {0}
    assert car.excursions(paths, UID) == []
    assert stints_of(paths) == [(1, 3, 3, MEDIUM, 0)]


def test_a_recorder_that_was_opened_after_the_finish(paths: Paths) -> None:
    """The game still shows the last lap, and no more of the race."""
    with Race(paths, laps=3, shows={"completed_laps": 3, "last_time_ms": 15_000}) as recording:
        recording.drive(5)
    session = ingest(paths)[UID]
    assert [(n, lap["lap_time_ms"]) for n, lap in laps_of(paths).items()] == [(3, 15_000)]
    assert (session["started_late"], session["num_counting_laps"]) == (True, 0)
    assert session["start_position"] is None


def test_a_race_that_was_left_keeps_its_laps(paths: Paths) -> None:
    """R1.8. The time left is below 0 during a race, and says nothing about its end."""
    with Race(paths) as recording:
        recording.drive_laps(6, 5, 4)
        recording.drive(6)
    session = ingest(paths)[UID]
    laps = laps_of(paths)
    assert [lap["lap_time_ms"] for lap in laps.values()] == [15_000] * 3 + [None]
    assert reasons(paths) == ["first_lap", None, None, "incomplete"]
    assert (session["ended_naturally"], session["end_reason"]) == (False, "abandoned")
    assert (session["total_laps"], session["num_laps"]) == (5, 4)
    assert stints_of(paths) == [(1, None, 4, MEDIUM, 0)]


def test_a_stop_has_its_lap_its_time_and_both_tyres(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive_laps(7, 7)
        recording.game.set(tyre_wear=worn(0.44, 0.24, 0.34, 0.27))
        recording.drive(1)
        recording.stop(3.2, tyre=SOFT)
        recording.drive_laps(3, 2, 1)
    ingest(paths)
    laps = laps_of(paths)
    assert [lap["pit_box_ms"] for lap in laps.values()] == [
        None, None, pytest.approx(3200, abs=40), None, None,
    ]  # fmt: skip
    assert [lap["num_pit_stops"] for lap in laps.values()] == [0, 0, 1, 1, 1]
    assert reasons(paths) == ["first_lap", None, "pit", None, None]
    # Wear and name changed in two copies, and that is one change.
    assert stints_of(paths) == [(1, 3, 3, MEDIUM, 0), (4, 5, 2, SOFT, 1)]
    assert [lap["tyre_age_laps"] for lap in laps.values()] == [0, 1, 2, 1, 2]
    changes = [row["tyre_change_in_lap"] for row in car.lap_car(paths, UID)]
    assert changes == [False, False, True, False, False]


@pytest.mark.parametrize("finished", [True, False])
def test_a_stop_on_the_last_lap_still_names_the_new_tyres(paths: Paths, finished: bool) -> None:
    """As in the recorded race: no lap begins on them, so their stint has none."""
    with Race(paths, laps=2) as recording:
        recording.drive_laps(7)
        recording.drive(1)
        recording.stop(tyre=SOFT)
        recording.drive_laps(7) if finished else recording.drive(1)
    session = ingest(paths)[UID]
    assert session["ended_naturally"] == finished
    assert stints_of(paths) == [(1, 2, 2, MEDIUM, 0), (3, None, 0, SOFT, 1)]
    assert [lap["stint_index"] for lap in laps_of(paths).values()] == [0, 0]


def test_a_stop_without_a_tyre_change_starts_no_stint(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive(2)
        recording.stop()
        recording.drive_laps(7)
        recording.drive(2)
        recording.stop(1.6)
        recording.drive(1)
        recording.stop(1.6)
        recording.drive(1)
    ingest(paths)
    laps = laps_of(paths)
    assert [lap["num_pit_stops"] for lap in laps.values()] == [1, 3]
    stopped = [lap["pit_box_ms"] for lap in laps.values()]
    assert stopped == [pytest.approx(3000, abs=40), pytest.approx(3200, abs=80)]
    assert stints_of(paths) == [(1, None, 2, MEDIUM, 0)]


def test_a_pause_is_not_time_in_the_box(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive(1)
        recording.pit = (True, True)
        recording.drive(1)
        recording.pause(5)
        recording.drive(1)
        recording.pit = None
        recording.drive(1)
    ingest(paths)
    assert laps_of(paths)[1]["pit_box_ms"] == pytest.approx(2000, abs=40)


def test_a_stop_whose_end_was_not_recorded_has_no_time(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive(1)
        recording.pit = (True, True)
        recording.drive(1)
        recording.restart_recorder(away_s=3)
        recording.pit = None
        recording.drive(1)
    ingest(paths)
    lap = laps_of(paths)[1]
    assert (lap["num_pit_stops"], lap["pit_box_ms"]) == (1, None)


def test_the_time_of_a_stop_goes_over_a_recorder_that_was_started_again(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.drive(1)
        recording.pit = (True, True)
        recording.drive(1)
        recording.restart_recorder(away_s=3)
        recording.drive(1)
        recording.pit = None
        recording.drive(1)
    ingest(paths)
    assert laps_of(paths)[1]["pit_box_ms"] == pytest.approx(5000, abs=40)


def test_a_change_to_the_same_type_of_tyre(paths: Paths) -> None:
    """Nothing but the wear shows it. New tyres can have more wear than the old ones."""
    with Race(paths) as recording:
        recording.game.set(tyre_wear=worn(0.44, 0.24, 0.34, 0.27))
        recording.drive_laps(7)
        recording.stop(tyre=MEDIUM)
        recording.drive_laps(7, 7)
    ingest(paths)
    assert stints_of(paths) == [(1, 2, 2, MEDIUM, 0), (3, None, 2, MEDIUM, 1)]


def test_wear_that_gets_better_while_driving_is_no_change(paths: Paths) -> None:
    """Measured on a new slick: from 0.5 % to 0 in steps of up to 0.0017 %."""
    with AcRecording(paths) as recording:
        recording.game.set(tyre_core_temp=[81.0, 80.0, 80.0, 80.0])
        wear = 0.5
        for number in range(1200):
            recording.pit = (True, True) if number < 200 else None
            recording.game.set(tyre_wear=worn(wear, wear, wear / 2, 0.0))
            recording.drive(0.016)
            wear = max(0.0, wear - 0.0016)
        recording.game.set(tyre_core_temp=[99.0, 80.0, 80.0, 80.0])
        recording.drive_lap()
    ingest(paths)
    assert [lap["tyre_age_laps"] for lap in laps_of(paths).values()] == [0, 1, 2]
    assert stints_of(paths) == [(1, 3, 3, "Test tyre (TT)", 0)]
    rows = car.lap_car(paths, UID)
    assert [row["tyre_change_in_lap"] for row in rows] == [False] * 3
    assert rows[1]["tyre_inner_max_fl"] == 99, "the whole lap is in its averages"


def test_outside_the_pit_box_nothing_is_a_change(paths: Paths) -> None:
    with Race(paths) as recording:
        recording.game.set(tyre_wear=worn(1.0, 2.0, 3.0, 4.0))
        recording.drive(2)
        recording.pit = (False, True)
        recording.game.set(tyre_wear=worn(0.5, 0.5, 0.5, 0.5))
        recording.drive(2)
        recording.pit = None
        recording.drive_laps(7)
    ingest(paths)
    assert stints_of(paths) == [(1, None, 2, MEDIUM, 0)]


@pytest.mark.parametrize(
    ("before", "after", "tyre", "changed"),
    [
        (worn(2, 1, 1, 1), worn(0.5, 0.4, 0.4, 0.4), MEDIUM, True),
        (worn(0.6, 0.5, 0.5, 0.5), worn(0.5, 0.5, 0.5, 0.5), SOFT, True),
        (worn(0.5, 0.5, 0.5, 0.5), worn(0.0, 0.1, 0.1, 0.2), MEDIUM, False),
        (worn(0.2, 0.1, 0.1, 0.1), worn(0.9, 0.8, 0.8, 0.8), MEDIUM, False),
    ],
    ids=["clearly better", "other name", "as while driving", "worse"],
)
@pytest.mark.parametrize("away_s", [3, 14], ids=["in the lap", "over the line"])
def test_a_change_while_nothing_was_recorded(
    paths: Paths, before, after, tyre, changed, away_s
) -> None:
    with Race(paths) as recording:
        recording.game.set(tyre_wear=before)
        recording.drive_laps(7)
        recording.drive(4)
        recording.restart_recorder(away_s=away_s)
        recording.game.set(tyre_wear=after, tyre_compound=tyre)
        recording.drive_laps(7)
        recording.drive(1)
    ingest(paths)
    stints, ages = stints_of(paths), [lap["tyre_age_laps"] for lap in laps_of(paths).values()]
    if not changed:
        assert (len(stints), ages[:3]) == (1, [0, 1, 2])
    elif away_s == 3:
        assert (stints[1], ages) == ((3, None, 1, tyre, 1), [0, 1, 1])
    else:  # nobody knows on which lap
        assert (stints[1], ages) == ((3, None, 2, tyre, None), [0, 1, None, None])


@pytest.mark.parametrize("values", [{"number_of_laps": 0}, {"is_timed_race": 1}])
def test_a_race_by_time_waits(paths: Paths, values: dict) -> None:
    """R1.9: never measured."""
    with Race(paths, shows=values) as recording:
        recording.drive_lap()
    assert ingest(paths) == {}
    assert read_waiting(paths) == {UID: WaitingDrive("assetto_corsa", "Race", "Test circuit")}


def test_a_race_that_waited_appears_by_itself(paths: Paths, monkeypatch) -> None:
    """R1.1: recorded and listed by the version before, then an ordinary run."""
    with Race(paths, laps=1) as recording:
        recording.drive_laps(2)
    with monkeypatch.context() as before:
        before.setattr(sessions, "MEASURED_SESSIONS", frozenset({0}))
        assert ingest(paths) == {}
        assert set(read_waiting(paths)) == {UID}
    assert ingest(paths)[UID]["ended_naturally"]
    assert read_waiting(paths) == {}


def test_a_first_lap_off_the_track_says_first_lap(paths: Paths) -> None:
    """R1.7, as in the recorded race. How long it was off the track is still there."""
    with Race(paths) as recording:
        for _ in range(2):
            recording.drive(3)
            recording.game.set(tyres_out=4)
            recording.drive(1)
            recording.game.set(tyres_out=0)
            recording.drive_lap()
    ingest(paths)
    laps = laps_of(paths)
    assert reasons(paths)[:2] == ["first_lap", "off_track"]
    assert [laps[n]["off_track_ms"] for n in (1, 2)] == pytest.approx([1000, 1000], abs=20)


# --------------------------------------------------------------------------------------
# A version for each game
# --------------------------------------------------------------------------------------


def test_a_new_version_of_one_game_leaves_the_other_alone(paths: Paths, monkeypatch) -> None:
    f1_uid = "15975277775803518192"
    shutil.copy(FIXTURE, paths.raw_dir / f"2026-09-04T14-11-23_{f1_uid}.f1raw")
    with AcRecording(paths) as recording:
        recording.drive_lap()
    with monkeypatch.context() as before:
        before.setitem(INGEST_VERSIONS, GAME_ASSETTO_CORSA, INGEST_VERSION)
        ingest(paths)
    old = {f1_uid: (GAME_F1_23, INGEST_VERSION), UID: (GAME_ASSETTO_CORSA, INGEST_VERSION)}
    assert catalog.stored_ingest_versions(paths) == old
    assert library.setups(paths)["waiting"] == 1

    def sessions_written() -> list[str]:
        events: list[dict] = []
        ingest(paths, on_event=events.append)
        return [event["uid"] for event in events if event["event"] == "session"]

    f1_file = layout.session_dir(paths, f1_uid) / layout.SESSION_FILE
    written = f1_file.stat().st_mtime_ns
    assert sessions_written() == [UID]
    new = INGEST_VERSIONS[GAME_ASSETTO_CORSA]
    assert new != INGEST_VERSION
    assert catalog.stored_ingest_versions(paths) == old | {UID: (GAME_ASSETTO_CORSA, new)}
    for uid, version in ((f1_uid, INGEST_VERSION), (UID, new)):
        file = layout.session_dir(paths, uid) / layout.RECORDINGS_FILE
        [recorded] = pq.read_table(file, partitioning=None).to_pylist()
        assert recorded["ingest_version"] == version
    assert library.setups(paths)["waiting"] == 0
    assert sessions_written() == []
    assert f1_file.stat().st_mtime_ns == written


def test_the_new_columns_are_empty_in_f1_23_and_in_a_practice(paths: Paths) -> None:
    f1_uid = "15975277775803518192"
    shutil.copy(FIXTURE, paths.raw_dir / f"2026-09-04T14-11-23_{f1_uid}.f1raw")
    with AcRecording(paths, pit_box_ms=1000) as recording:
        recording.drive_lap()
        recording.pit = (True, True)
        recording.drive(1)
        recording.pit = None
        recording.drive(1)
    drives = ingest(paths)
    for uid in (f1_uid, UID):
        assert drives[uid]["start_position"] is None
        assert {lap["pit_box_ms"] for lap in catalog.get_laps(paths, uid)} == {None}
    assert laps_of(paths)[2]["num_pit_stops"] == 1, "as before in a practice"


# --------------------------------------------------------------------------------------
# Twice the same
# --------------------------------------------------------------------------------------


def test_processing_again_gives_the_same_bytes(paths: Paths) -> None:
    """From real bytes: the few seconds of the test drive that are in the repository."""
    [uid] = {str(decode_header(r.payload).session_uid) for r in iter_records(SLICE)}
    shutil.copy(SLICE, paths.raw_dir / f"2026-01-01T10-00-00_{uid}.f1raw")
    session = ingest(paths)[uid]
    assert (session["track_name"], session["car_name"]) == ("mugello", "ks_porsche_panamera")
    assert "ABS on" in session["assists_summary"]
    assert "stability control 50%" in session["assists_summary"]
    before = digest(paths)
    ingest(paths, force=True)  # now from the compressed recording
    assert digest(paths) == before


# --------------------------------------------------------------------------------------
# The whole test drive, only on the computer that has it
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real(tmp_path_factory) -> Paths:
    logs = sorted(TEST_DRIVE.glob("*.f1raw"))
    if not logs or not (TEST_DRIVE / "expected.json").exists():
        pytest.skip("the recorded test drive isn't on this computer")
    paths = Paths(tmp_path_factory.mktemp("ac-library"))
    paths.ensure()
    for log in logs:
        shutil.copy(log, paths.raw_dir)
    ingest(paths, compress_logs=False)
    return paths


def drives_of(paths: Paths) -> list[str]:
    return [path.stem.split("_")[1] for path in layout.raw_logs(paths)]


def test_the_test_drive_has_the_laps_of_the_game(real: Paths) -> None:
    expected = json.loads((TEST_DRIVE / "expected.json").read_text("utf-8"))["drives"]
    found = []
    for uid in drives_of(real):
        laps = catalog.get_laps(real, uid)
        found.append(
            {"laps": [{"time": lap["lap_time_ms"], "sectors": lap["sectors_ms"]}
                      for lap in laps if lap["lap_time_ms"]]}
        )  # fmt: skip
        assert not any(lap["sector_sum_mismatch"] or lap["counts"] for lap in laps)
        assert [lap["exclusion_reason"] for lap in laps] == [
            *["pit"] * (len(laps) - 1), "incomplete",
        ]  # fmt: skip
    assert found == expected
    first, second = (catalog.get_laps(real, uid) for uid in drives_of(real))
    assert [lap["off_track_ms"] > 0 for lap in (*first, *second)] == [True, True, *[False] * 3]


def copies_of(paths: Paths, uid: str):
    log = next(path for path in layout.raw_logs(paths) if uid in path.name)
    for record in iter_records(log):
        if decode_header(record.payload).packet_id == AC_COPY:
            yield CopyCodec.decode(record.payload)


def test_the_test_drive_has_the_values_of_its_recording(real: Paths) -> None:
    """Each copy of a lap, against the library at the same place."""
    uid = drives_of(real)[0]
    trace = {name: np.array(values, dtype=float) for name, values in
             catalog.get_trace(real, uid, 2).items()}  # fmt: skip
    seen = [
        (p, g, g.normalized_position * 5197)
        for p, g in copies_of(real, uid)
        if g.completed_laps == 1 and p.speed_kmh > 60 and 0.01 < g.normalized_position < 0.99
    ]
    metres = [metre for _p, _g, metre in seen]
    for name, tolerance, value in (
        ("speed_kph", 1.0, lambda p, g: p.speed_kmh),
        ("time_ms", 15, lambda p, g: g.current_time_ms),
        ("g_lat", 0.3, lambda p, g: p.acc_g[0]),
        ("x", 0.5, lambda p, g: g.car_coordinates[0]),
        ("z", 0.5, lambda p, g: g.car_coordinates[2]),
        *((f"tyre_inner_{w}", 0.1, lambda p, g, i=i: p.tyre_core_temp[i]) for i, w in enumerate(WHEELS)),
        *((f"tyre_surface_{w}", 1, lambda p, g, i=i: p.tyre_temp_middle[i]) for i, w in enumerate(WHEELS)),
        *((f"tyre_surface_in_{w}", 1, lambda p, g, i=i: p.tyre_temp_inner[i]) for i, w in enumerate(WHEELS)),
        *((f"tyre_surface_out_{w}", 1, lambda p, g, i=i: p.tyre_temp_outer[i]) for i, w in enumerate(WHEELS)),
        *((f"pressure_{w}", 0.05, lambda p, g, i=i: p.tyre_pressure[i]) for i, w in enumerate(WHEELS)),
    ):  # fmt: skip
        there = np.interp(metres, trace["distance_m"], trace[name])
        apart = np.abs(there - [value(p, g) for p, g, _m in seen])
        assert np.percentile(apart, 99) < tolerance, name  # the car also hit something
    lap = laps_of(real, uid)[2]
    of_lap = [p for p, g in copies_of(real, uid) if g.completed_laps == 1]
    for i, wheel in enumerate(WHEELS):
        assert lap[f"tyre_wear_start_{wheel}"] == pytest.approx(100 - of_lap[0].tyre_wear[i])
        assert lap[f"tyre_wear_{wheel}"] == pytest.approx(100 - of_lap[-1].tyre_wear[i], abs=0.001)
    assert lap["fuel_in_tank_start"] == pytest.approx(of_lap[0].fuel)
    [row] = [row for row in car.lap_car(real, uid) if row["lap_number"] == 2]
    assert row["fuel_used_kg"] == pytest.approx(of_lap[0].fuel - of_lap[-1].fuel, abs=0.001)
    assert all(row[f"brake_max_{wheel}"] is None for wheel in WHEELS), "26 degrees all the time"


def test_the_directions_are_those_of_f1_23(real: Paths, ingested: Paths) -> None:
    """In a right turn: steering above 0, sideways g below 0, and the map turns one way. When
    braking, forward g below 0. The same five corners and braking zones for both games."""

    def directions(paths: Paths, uid: str, lap: int) -> tuple[list, list, float]:
        trace = {name: np.array(values, dtype=float) for name, values in
                 catalog.get_trace(paths, uid, lap).items()}  # fmt: skip
        corners, left = [], np.abs(np.nan_to_num(trace["steer"]))
        braking, brake = [], np.nan_to_num(trace["brake"])
        for _ in range(5):
            at = int(np.argmax(left[60:-60])) + 60
            left[at - 60 : at + 60] = 0
            x, z = (trace[name][[at - 30, at, at + 30]] for name in ("x", "z"))
            turn = (x[1] - x[0]) * (z[2] - z[1]) - (z[1] - z[0]) * (x[2] - x[1])
            side = np.nanmean(trace["g_lat"][at - 15 : at + 15])
            right = np.sign(np.nanmean(trace["steer"][at - 15 : at + 15]))
            corners.append((right * np.sign(side), right * np.sign(turn)))
            at = int(np.argmax(brake[60:-60])) + 60
            brake[at - 60 : at + 60] = 0
            braking.append(np.sign(trace["g_lon"][at]))
        x, z = trace["x"], trace["z"]
        known = ~np.isnan(x)
        x, z = x[known], z[known]
        return corners, braking, float(np.sum(x[:-1] * z[1:] - x[1:] * z[:-1]))

    corners, braking, area = directions(real, drives_of(real)[0], 2)
    assert corners == [(-1, 1)] * 5
    assert braking == [-1] * 5
    assert area > 0, "clockwise, as the game's file about the circuit says"
    # Interlagos goes the other way round.
    [f1] = catalog.list_sessions(ingested)[1]
    assert directions(ingested, f1["session_uid"], 2)[2] < 0


def test_two_laps_of_the_test_drive_are_at_the_same_place(real: Paths) -> None:
    uid = drives_of(real)[0]
    one, two = (
        np.array([catalog.get_trace(real, uid, lap)[axis] for axis in ("x", "z")], dtype=float)
        for lap in (1, 2)
    )
    apart = np.hypot(*(one - two))[60:4800]  # without the pit lane
    assert np.nanmax(apart) < 25, "never further apart than the circuit is wide"
    assert all(b == a + 1 for a, b in pairwise(catalog.get_trace(real, uid, 2)["distance_m"]))


def test_the_pages_work_with_the_test_drive(real: Paths) -> None:
    uid = drives_of(real)[0]
    first, second = (laps_of(real, uid)[n]["lap_time_ms"] for n in (1, 2))
    found = compare.compare(real, f"{uid}:2", f"{uid}:1")
    assert found["gap"]["gap_ms"][-1] == second - first
    with pytest.raises(CompareError, match="isn't a race"):
        race.race(real, uid)
    [circuit] = library.circuits(real)
    assert (circuit["drives"], circuit["best"]) == (2, [])
    assert zones.drive_zones(real, uid)["full_laps"] == 2


def test_the_test_drive_twice(real: Paths) -> None:
    before = digest(real)
    ingest(real, force=True, compress_logs=False)
    assert digest(real) == before
    with duckdb.connect(":memory:") as con:
        file = (layout.session_dir(real, drives_of(real)[0]) / layout.RECORDINGS_FILE).as_posix()
        assert con.execute(f"SELECT packet_format FROM '{file}'").fetchall() == [(1,)]
