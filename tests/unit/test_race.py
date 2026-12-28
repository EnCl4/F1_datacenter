"""Feature 008, T2 -- one race for the Race page (design 4.2).

Each test writes its own small session, with invented drivers and lap times.
"""

from __future__ import annotations

import math
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from f1dc.analysis.compare import CompareError
from f1dc.analysis.race import race
from f1dc.config import Paths
from f1dc.store import layout, schema

UID = "42"
ME = 0
NAMES = {0: "Player Name", 1: "Ana Teste", 2: "Beto Teste", 3: "Caio Teste"}


def lap_row(number: int, **changes) -> dict:
    return {
        "session_uid": UID, "lap_number": number, "tyre_visual_compound": 16,
        "tyre_visual_compound_name": "Soft", "tyre_age_laps": number - 1,
        "car_position": 1, "penalties_s": 0, "under_safety_car": False, **changes,
    }


def event(lap: int, code: str, who, other=None, value=None, description="") -> dict:
    return {
        "session_uid": UID, "session_time_s": lap * 90.0, "lap_number": lap, "code": code,
        "vehicle_idx": who, "other_vehicle_idx": other, "value": value,
        "involves_player": ME in (who, other), "description": description,
    }


def weather(lap: int, name: str, track: int, air: int = 20) -> dict:
    return {
        "session_uid": UID, "session_time_s": lap * 90.0, "lap_number": lap,
        "weather": name, "track_temp_c": track, "air_temp_c": air,
    }


@pytest.fixture
def build(tmp_path: Path):
    """Write a session. ``times`` holds each car's lap times; None is a missing lap."""

    def write(times, *, places=None, status=None, laps=None, stints=None, events=(),
              conditions=(), category="race", total_laps=5, uid=UID) -> Paths:
        paths = Paths(tmp_path)
        folder = layout.session_dir(paths, uid)
        folder.mkdir(parents=True)
        cars, field_laps = [], []
        for idx, lap_ms in times.items():
            done = [(n, ms) for n, ms in enumerate(lap_ms, 1) if ms]
            best = min(done, key=lambda lap: lap[1], default=(None, None))
            cars.append({
                "session_uid": UID, "car_idx": idx, "name": NAMES[idx], "is_player": idx == ME,
                "best_lap_ms": best[1], "best_lap_number": best[0], "num_laps": len(done),
                "finish_position": places and places[idx],
                "result_status": (status or {}).get(idx, "finished") if places else None,
                "stints": "Soft (0 stops)",
            })
            field_laps += [
                {"session_uid": UID, "car_idx": idx, "lap_number": n, "lap_time_ms": ms,
                 "valid": True}
                for n, ms in done
            ]
        if laps is None:
            laps = [lap_row(n) for n in range(1, max(1, len(times.get(ME, []))) + 1)]
        if stints is None:
            stints = [{"session_uid": UID, "stint_index": 0, "start_lap": 1, "end_lap": None,
                       "tyre_visual_compound_name": "Soft"}]
        session = {"session_uid": UID, "session_category": category, "total_laps": total_laps}
        for name, rows, columns in (
            (layout.SESSION_FILE, [session], schema.SESSION_SCHEMA),
            (layout.LAPS_FILE, laps, schema.LAP_SCHEMA),
            (layout.STINTS_FILE, stints, schema.STINT_SCHEMA),
            (layout.FIELD_FILE, cars, schema.FIELD_SCHEMA),
            (layout.FIELD_LAPS_FILE, field_laps, schema.FIELD_LAPS_SCHEMA),
            (layout.TIMELINE_FILE, list(conditions), schema.TIMELINE_SCHEMA),
            (layout.EVENTS_FILE, list(events), schema.EVENT_SCHEMA),
        ):
            pq.write_table(schema.table_from_rows(rows, columns), folder / name)
        return paths

    return write


def cars_of(result: dict) -> dict[int, dict]:
    return {car["car_idx"]: car for car in result["cars"]}


TWO_LAPS = {ME: [90_000, 80_000], 1: [89_000, 82_000], 2: [91_000, 80_500]}


# ---------------------------------------------------------------- positions and gaps


def test_positions_and_gaps_come_from_the_sums_of_lap_times(build) -> None:
    cars = cars_of(race(build(TWO_LAPS), UID))
    assert [cars[i]["position"] for i in (ME, 1, 2)] == [[2, 1], [1, 2], [3, 3]]
    assert cars[1]["to_you_ms"] == [-1_000, 1_000]
    assert cars[1]["lap_ms"] == [89_000, 82_000]
    assert (cars[1]["gap_ms"], cars[2]["gap_ms"]) == (1_000, 1_500)


def test_the_answer_has_exactly_the_designed_fields(build) -> None:
    result = race(build(TWO_LAPS, events=[event(1, "OVTK", 1, 2)]), UID)
    assert set(result) == {
        "finished", "laps_recorded", "total_laps", "line_position", "final_position",
        "penalties_s", "pit_laps", "start_rival", "cars", "tyres", "conditions",
        "safety_car_laps", "events",
    }
    assert set(result["cars"][0]) == {
        "car_idx", "name", "is_player", "place", "best_lap_ms", "fastest_of_race", "stints",
        "out_on_lap", "laps_behind", "gap_ms", "lap_ms", "position", "to_you_ms",
        "usual_pace_ms", "you_faster_laps", "laps_compared",
    }
    assert set(result["events"][0]) == {
        "lap_number", "kind", "car_idx", "other_idx", "about_you", "text",
    }


def test_a_race_recorded_only_in_part(build) -> None:
    result = race(build(TWO_LAPS), UID)
    assert result["finished"] is False
    assert result["final_position"] is None
    assert (result["laps_recorded"], result["total_laps"]) == (2, 5)
    assert result["line_position"] == 1
    assert [car["car_idx"] for car in result["cars"]] == [ME, 1, 2]
    assert [car["place"] for car in result["cars"]] == [1, 2, 3]
    assert result["start_rival"] == 1, "you are first, so it is the car behind"


def test_a_finished_race_uses_the_places_of_the_game(build) -> None:
    laps = [lap_row(1), lap_row(2, penalties_s=3)]
    result = race(build(TWO_LAPS, places={ME: 3, 1: 1, 2: 2}, laps=laps), UID)
    assert result["finished"] is True
    assert (result["line_position"], result["final_position"]) == (1, 3)
    assert result["penalties_s"] == 3
    assert [car["car_idx"] for car in result["cars"]] == [1, 2, ME]
    assert result["start_rival"] == 2, "the car placed just ahead"


def test_the_fastest_lap_of_the_race_is_marked(build) -> None:
    cars = cars_of(race(build(TWO_LAPS), UID))
    assert [i for i, car in cars.items() if car["fastest_of_race"]] == [ME]


# ---------------------------------------------------------------- lapped, retired, missing


def test_a_lapped_car_in_a_finished_race(build) -> None:
    result = race(build({ME: [80_000] * 4, 1: [100_000] * 3}, places={ME: 1, 1: 2}), UID)
    car = cars_of(result)[1]
    assert (car["laps_behind"], car["gap_ms"], car["out_on_lap"]) == (1, None, None)
    assert len(car["position"]) == len(car["to_you_ms"]) == 3


def test_a_car_that_the_player_did_not_lap_is_not_a_lap_behind(build) -> None:
    """The recording ended before it crossed the line; it was only seconds behind."""
    car = cars_of(race(build({ME: [80_000] * 3, 1: [81_000] * 2}), UID))[1]
    assert (car["laps_behind"], car["gap_ms"], car["out_on_lap"]) == (0, None, None)


def test_a_lapped_car_in_a_part_recording(build) -> None:
    """It finished its third lap only after the player finished the fourth."""
    car = cars_of(race(build({ME: [80_000] * 4, 1: [110_000] * 3}), UID))[1]
    assert (car["laps_behind"], car["gap_ms"], car["out_on_lap"]) == (1, None, None)


def test_a_car_that_lapped_the_player(build) -> None:
    result = race(build({ME: [100_000] * 3, 1: [70_000] * 4}, places={ME: 2, 1: 1}), UID)
    assert cars_of(result)[1]["laps_behind"] == -1


def test_a_retired_car(build) -> None:
    result = race(build({ME: [80_000] * 4, 1: [79_000], 2: [81_000] * 4},
                        places={ME: 1, 1: 3, 2: 2}, status={1: "did not finish"}), UID)
    cars = cars_of(result)
    assert cars[1]["out_on_lap"] == 2
    assert cars[1]["position"] == [1]
    assert cars[ME]["position"] == [2, 1, 1, 1], "a car that is out no longer holds a place"


def test_a_car_that_retired_in_a_part_recording(build) -> None:
    paths = build({ME: [80_000] * 4, 1: [79_000] * 3, 2: []},
                  events=[event(4, "RTMT", 1), event(1, "RTMT", 2)])
    cars = cars_of(race(paths, UID))
    assert [cars[i]["out_on_lap"] for i in (ME, 1, 2)] == [None, 4, 1]
    assert [cars[i]["place"] for i in (ME, 1, 2)] == [1, 2, 3]


def test_a_car_lapped_twice_is_not_out(build) -> None:
    car = cars_of(race(build({ME: [80_000] * 5, 1: [130_000] * 3}), UID))[1]
    assert (car["laps_behind"], car["out_on_lap"]) == (1, None)
    car = cars_of(race(build({ME: [80_000] * 6, 1: [130_000] * 3}, uid="43"), "43"))[1]
    assert (car["laps_behind"], car["out_on_lap"]) == (2, None)


def test_the_retired_event_counts_in_a_finished_race_too(build) -> None:
    paths = build({ME: [80_000] * 3, 1: [81_000]}, places={ME: 1, 1: 2},
                  status={1: "not classified"}, events=[event(2, "RTMT", 1)])
    assert cars_of(race(paths, UID))[1]["out_on_lap"] == 2


def test_a_car_without_laps(build) -> None:
    car = cars_of(race(build({ME: [80_000], 1: []}), UID))[1]
    assert car["lap_ms"] == car["position"] == car["to_you_ms"] == []
    assert car["best_lap_ms"] is None and car["fastest_of_race"] is False
    assert (car["usual_pace_ms"], car["you_faster_laps"], car["laps_compared"]) == (None, 0, 0)


def test_after_a_missing_lap_nobody_has_a_position(build) -> None:
    """Without that car's sum, everyone behind it would be shown one place too high."""
    cars = cars_of(race(build({ME: [80_000] * 3, 1: [79_000, None, 79_000]}), UID))
    assert cars[1]["lap_ms"] == [79_000, None, 79_000]
    assert cars[1]["to_you_ms"] == [-1_000]
    assert cars[1]["position"] == [1]
    assert cars[ME]["position"] == [2]
    assert cars[1]["laps_compared"] == 2


def test_when_the_first_laps_are_missing(build) -> None:
    """No sums: the position at the line is the game's own, and the order isn't known."""
    laps = [lap_row(3, car_position=0), lap_row(4, car_position=2), lap_row(5, car_position=9)]
    result = race(build({ME: [None, None, 80_000, 80_000], 1: [79_000] * 4}, laps=laps), UID)
    assert result["laps_recorded"] == 4
    assert result["line_position"] == 2
    cars = cars_of(result)
    assert cars[ME]["position"] == cars[1]["position"] == cars[1]["to_you_ms"] == []
    assert (cars[ME]["place"], cars[1]["place"]) == (2, None)
    assert (cars[1]["laps_behind"], cars[1]["gap_ms"]) == (None, None)
    assert result["start_rival"] is None
    assert cars[1]["usual_pace_ms"] == -1_000


def test_a_race_with_no_finished_lap(build) -> None:
    result = race(build({ME: [], 1: []}, conditions=[weather(0, "clear", 30)]), UID)
    assert result["laps_recorded"] == 0
    assert result["line_position"] is None and result["start_rival"] is None
    assert all(car["place"] is None and car["out_on_lap"] is None for car in result["cars"])
    assert result["tyres"] == [{"from_lap": 1, "to_lap": 1, "tyre": "Soft"}]


# ---------------------------------------------------------------- pace


def test_the_usual_pace_leaves_out_differences_of_four_seconds(build) -> None:
    result = race(build({ME: [80_000] * 4, 1: [79_800, 79_900, 84_000, 76_001]}), UID)
    car = cars_of(result)[1]
    assert car["usual_pace_ms"] == -200
    assert (car["you_faster_laps"], car["laps_compared"]) == (1, 4)


def test_the_player_has_no_pace_against_itself(build) -> None:
    me = cars_of(race(build(TWO_LAPS), UID))[ME]
    assert (me["usual_pace_ms"], me["you_faster_laps"], me["laps_compared"]) == (None, 0, 0)
    assert (me["to_you_ms"], me["gap_ms"], me["laps_behind"]) == ([0, 0], 0, 0)


# ---------------------------------------------------------------- tyres, weather, safety car


def test_pit_laps_are_where_the_tyre_age_went_down(build) -> None:
    ages = [2, 3, 1, 2]
    laps = [lap_row(n, tyre_age_laps=age) for n, age in enumerate(ages, 1)]
    stints = [
        {"session_uid": UID, "stint_index": i, "start_lap": a, "end_lap": b,
         "tyre_visual_compound_name": name}
        for i, (a, b, name) in enumerate([(1, 2, "Soft"), (3, None, "Hard")])
    ]
    result = race(build({ME: [80_000] * 3, 1: [81_000] * 3}, laps=laps, stints=stints), UID)
    assert result["pit_laps"] == [2]
    assert result["tyres"] == [
        {"from_lap": 1, "to_lap": 2, "tyre": "Soft"},
        {"from_lap": 3, "to_lap": 4, "tyre": "Hard"},
    ]


def test_a_lap_without_tyre_data_is_not_a_pit_stop(build) -> None:
    """Its tyre age is 0 in the file, but nothing was received."""
    unknown = lap_row(3, tyre_age_laps=0, tyre_visual_compound=0)
    laps = [lap_row(1), lap_row(2), unknown, lap_row(4)]
    assert race(build({ME: [80_000] * 4, 1: [81_000] * 4}, laps=laps), UID)["pit_laps"] == []


def test_conditions_join_equal_rows_and_keep_the_last_of_a_lap(build) -> None:
    conditions = [
        weather(0, "clear", 30), weather(2, "clear", 30, air=19), weather(3, "clear", 29),
        weather(3, "overcast", 28), weather(4, "clear", 30), weather(4, "overcast", 28),
        weather(5, "overcast", 27),
    ]
    result = race(build(TWO_LAPS, conditions=conditions), UID)
    assert result["conditions"] == [
        {"from_lap": 1, "weather": "clear", "track_temp_c": 30, "air_temp_c": 20},
        {"from_lap": 2, "weather": "clear", "track_temp_c": 30, "air_temp_c": 19},
        {"from_lap": 3, "weather": "overcast", "track_temp_c": 28, "air_temp_c": 20},
        {"from_lap": 5, "weather": "overcast", "track_temp_c": 27, "air_temp_c": 20},
    ]


def test_conditions_start_with_the_recording(build) -> None:
    laps = [lap_row(4), lap_row(5)]
    paths = build({ME: [80_000] * 5, 1: [81_000] * 5}, laps=laps, conditions=[weather(0, "clear", 30)])
    assert race(paths, UID)["conditions"][0]["from_lap"] == 4


def test_safety_car_laps(build) -> None:
    laps = [lap_row(1), lap_row(2, under_safety_car=True)]
    assert race(build(TWO_LAPS, laps=laps), UID)["safety_car_laps"] == [2]


# ---------------------------------------------------------------- events


@pytest.mark.parametrize(
    ("row", "kind", "about_you", "text"),
    [
        (event(1, "OVTK", ME, 1), "overtake", "gained", "You passed Ana Teste"),
        (event(1, "OVTK", 1, ME), "overtake", "lost", "Ana Teste passed you"),
        (event(1, "OVTK", 1, 2), "overtake", None, "Ana Teste passed Beto Teste"),
        (event(1, "OVTK", 7, None), "overtake", None, "Car 7 passed a car"),
        (event(1, "FTLP", ME, value=82.758), "fastest", "other",
         "You set the fastest lap, 1:22.758"),
        (event(1, "FTLP", 1, value=60.005), "fastest", None,
         "Ana Teste set the fastest lap, 1:00.005"),
        (event(1, "FTLP", 1), "fastest", None, "Ana Teste set the fastest lap"),
        (event(1, "RTMT", 1), "retired", None, "Ana Teste retired"),
        (event(1, "RCWN", ME), "winner", "other", "You won the race"),
        (event(1, "PENA", ME, description="Warning: Player Name -- corner cutting"),
         "penalty", "other", "You got a warning for corner cutting"),
        (event(1, "PENA", 1, ME, description="Warning: Ana Teste (type 5, infringement 4)"),
         "penalty", "other", "Ana Teste got a warning"),
        (event(1, "PENA", ME, value=3.0, description="Penalty: Player Name (type 4, infringement 21)"),
         "penalty", "other", "You got a 3 s penalty"),
        (event(1, "PENA", 1, description="Penalty: Ana Teste (type 0, infringement 38)"),
         "penalty", None, "Ana Teste got a penalty"),
    ],
)
def test_events_in_words(build, row, kind, about_you, text) -> None:
    found = race(build(TWO_LAPS, events=[row]), UID)["events"]
    assert found == [{
        "lap_number": 1, "kind": kind, "car_idx": row["vehicle_idx"],
        "other_idx": row["other_vehicle_idx"], "about_you": about_you, "text": text,
    }]


def test_speed_traps_are_left_out_and_events_are_in_order(build) -> None:
    events = [event(2, "RTMT", 2), event(1, "SPTP", ME, value=310.0), event(0, "OVTK", 1, 2)]
    found = race(build(TWO_LAPS, events=events), UID)["events"]
    assert [(e["lap_number"], e["kind"]) for e in found] == [(1, "overtake"), (2, "retired")]


RETIRED_MARK = "Penalty: Someone (type 16, infringement 41)"


def test_the_games_mark_for_a_retired_car_is_not_a_penalty(build) -> None:
    events = [event(2, "PENA", 1, description=RETIRED_MARK), event(2, "RTMT", 1)]
    found = race(build(TWO_LAPS, events=events), UID)["events"]
    assert [(e["kind"], e["text"]) for e in found] == [("retired", "Ana Teste retired")]


def test_the_mark_alone_says_that_the_car_retired(build) -> None:
    mark = event(3, "PENA", ME, description=RETIRED_MARK)
    result = race(build(TWO_LAPS, events=[mark, mark]), UID)
    assert result["events"] == [{
        "lap_number": 3, "kind": "retired", "car_idx": ME, "other_idx": None,
        "about_you": "other", "text": "You retired",
    }]
    assert cars_of(result)[ME]["out_on_lap"] == 3


# ---------------------------------------------------------------- refused


@pytest.mark.parametrize(
    ("times", "category"),
    [(TWO_LAPS, "time_trial"), (TWO_LAPS, "qualifying"), ({ME: [80_000]}, "race"), ({}, "race"),
     ({1: [80_000], 2: [81_000]}, "race")],
)
def test_not_a_race(build, times, category) -> None:
    with pytest.raises(CompareError) as error:
        race(build(times, category=category), UID)
    assert (error.value.code, error.value.status) == ("not_a_race", 409)


def test_an_unknown_session(tmp_path) -> None:
    with pytest.raises(CompareError) as error:
        race(Paths(tmp_path), "7")
    assert (error.value.code, error.value.status) == ("session_not_found", 404)


def test_a_session_processed_before_race_data_existed(build) -> None:
    paths = build(TWO_LAPS)
    (layout.session_dir(paths, UID) / layout.FIELD_LAPS_FILE).unlink()
    with pytest.raises(CompareError) as error:
        race(paths, UID)
    assert (error.value.code, error.value.status) == ("data_unavailable", 409)


def test_a_missing_event_value_can_be_nan(build) -> None:
    row = event(1, "PENA", ME, value=math.nan, description="Penalty: Player Name (type 0)")
    assert race(build(TWO_LAPS, events=[row]), UID)["events"][0]["text"] == "You got a penalty"
