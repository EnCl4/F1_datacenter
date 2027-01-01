"""Feature 012, T3 -- one library with F1 23 and Assetto Corsa (R4.1 to R4.4, R6.1, D10, D11).

Every drive is invented: two games, two cars and two layouts, and F1 23 drives as an older
version stored them, without the new columns and with narrower numbers.
"""

from __future__ import annotations

from dataclasses import MISSING, fields
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from rdc import models
from rdc.analysis.zones import zones_for
from rdc.config import Paths
from rdc.live import earlier
from rdc.live.reference import make_provider
from rdc.store import layout, schema
from rdc.store.waiting import WaitingDrive, set_waiting
from tests.contract.test_api_pages import SETUP, Library

LONG, SHORT = 1_100_000_001, 1_100_000_002
ROAD_CAR, RACE_CAR = 1_200_000_001, 1_200_000_002
CARS = {ROAD_CAR: "Road Car", RACE_CAR: "Race Car"}
WHEELS = ("fl", "fr", "rl", "rr")

NEW = {
    layout.SESSION_FILE: {"game", "car_name", "track_layout", "grip", "wind_kmh", "assists_known"},
    layout.LAPS_FILE: {"off_track_ms", "sectors_ms", "grip"}
    | {f"tyre_wear_start_{w}" for w in WHEELS},
    layout.TRACES_FILE: {f"tyre_surface_{side}_{w}" for side in ("in", "out") for w in WHEELS},
}


def wear(percent: float) -> dict[str, float]:
    return dict.fromkeys((f"tyre_wear_start_{w}" for w in WHEELS), percent)


SESSION = {
    "game": "assetto_corsa", "session_category": "practice", "track_layout": "long",
    "assists_summary": "ABS", "assists_known": True, "weather_name": "clear",
    "air_temp_c": 20, "track_temp_c": 30, "ai_difficulty": None, "grip": 0.95, "wind_kmh": 4.0,
}
LAP = {
    "tyre_visual_compound_name": "Semislicks", "tyre_age_laps": 1, "fuel_in_tank_start": 30.0,
    "grip": 0.96, "sectors_ms": [20_000, 20_000, 10_000, 10_000], "off_track_ms": 0, **wear(2.0),
}


class TwoGames(Library):
    def assetto(self, uid: str, laps: dict, *, car: int = ROAD_CAR, track: int = LONG,
                session: dict | None = None, lap: dict | None = None, **options) -> str:
        return self.drive(
            uid, laps, track=track, formula=car, type_name=options.pop("type_name", "Practice"),
            session_values=SESSION | {"car_name": CARS[car]} | (session or {}),
            lap_values=LAP | (lap or {}), **options,
        )

    def old(self, uid: str, laps: dict, **options) -> str:
        """An F1 23 drive as it was stored before this feature."""
        self.drive(uid, laps, **options)
        for name, new in NEW.items():
            file = layout.session_dir(self.paths, uid) / name
            table = pq.read_table(file, partitioning=None)
            table = table.drop_columns([c for c in table.column_names if c in new])
            for column in {"track_id", "formula"} & set(table.column_names):
                index = table.column_names.index(column)
                table = table.set_column(index, column, table[column].cast(pa.int16()))
            pq.write_table(table, file)
        return uid


@pytest.fixture
def library(tmp_path: Path) -> TwoGames:
    return TwoGames(Paths(tmp_path))


@pytest.fixture
def mixed(library: TwoGames) -> TwoGames:
    library.old("1", {1: 61_000, 2: 60_000}, day=1, setups={1: SETUP})
    library.assetto("2", {1: 71_000, 2: 70_000}, day=2)
    library.assetto("3", {1: 66_000, 2: 65_000}, day=3, car=RACE_CAR)
    library.assetto("4", {1: 41_000, 2: 40_000}, day=4, track=SHORT)
    library.drive("5", {1: 62_000}, day=5)
    return library


# ---------------------------------------------------------------- the columns


def test_the_new_columns_are_in_the_schemas() -> None:
    for name, table in (
        (layout.SESSION_FILE, schema.SESSION_SCHEMA),
        (layout.LAPS_FILE, schema.LAP_SCHEMA),
        (layout.TRACES_FILE, schema.TRACE_SCHEMA),
    ):
        assert NEW[name] <= set(table.names)
    assert schema.SESSION_SCHEMA.field("track_id").type == pa.int32()
    assert schema.SESSION_SCHEMA.field("formula").type == pa.int32()


def test_the_builder_of_f1_23_needs_no_new_value() -> None:
    for model, name in ((models.Session, layout.SESSION_FILE), (models.Lap, layout.LAPS_FILE)):
        found = {f.name: f.default for f in fields(model) if f.name in NEW[name]}
        assert found.keys() == NEW[name]
        assert MISSING not in found.values() and set(found.values()) == {None}


# ---------------------------------------------------------------- old and new together


def test_every_drive_says_its_game_and_car(mixed: TwoGames) -> None:
    items = mixed.get("/sessions")["items"]
    found = [(i["session_uid"], i["game"], i["car_type_name"], i["car_name"]) for i in items]
    assert found == [
        ("5", "f1_23", "F1 2023", None),
        ("4", "assetto_corsa", "Road Car", "Road Car"),
        ("3", "assetto_corsa", "Race Car", "Race Car"),
        ("2", "assetto_corsa", "Road Car", "Road Car"),
        ("1", "f1_23", "F1 2023", None),
    ]
    for item in items:
        assert NEW[layout.SESSION_FILE] <= item.keys()
        details = mixed.get(f"/sessions/{item['session_uid']}")
        assert {name: details[name] for name in item} == item
    assert (items[1]["formula"], items[1]["track_id"]) == (ROAD_CAR, SHORT)


def test_a_library_with_only_old_drives(library: TwoGames) -> None:
    library.old("1", {1: 60_000})
    [item] = library.get("/sessions")["items"]
    assert (item["game"], item["car_name"], item["grip"]) == ("f1_23", None, None)
    assert library.get("/circuits")["items"][0]["game"] == "f1_23"
    assert library.get("/laps?track_id=90")["items"][0]["game"] == "f1_23"


def test_the_laps_have_every_column(mixed: TwoGames) -> None:
    for uid, sectors in (("1", None), ("5", None), ("2", LAP["sectors_ms"])):
        for lap in mixed.get(f"/sessions/{uid}/laps")["items"]:
            assert NEW[layout.LAPS_FILE] <= lap.keys()
            assert lap["sectors_ms"] == sectors and lap["has_trace"]


def test_a_trace_has_the_sides_of_the_tyres_only_if_the_game_gives_them(mixed: TwoGames) -> None:
    sides = NEW[layout.TRACES_FILE]
    file = layout.session_dir(mixed.paths, "2") / layout.TRACES_FILE
    rows = pq.read_table(file, partitioning=None).to_pylist()
    pq.write_table(
        schema.table_from_rows([r | dict.fromkeys(sides, 80.0) for r in rows], schema.TRACE_SCHEMA),
        file,
    )
    trace = mixed.get("/sessions/2/laps/1/trace")
    assert trace["game"] == "assetto_corsa" and sides <= trace["channels"].keys()
    for uid in ("1", "5"):
        trace = mixed.get(f"/sessions/{uid}/laps/1/trace")
        assert trace["game"] == "f1_23" and not sides & trace["channels"].keys()


# ---------------------------------------------------------------- each car on its own


def test_the_best_laps_are_kept_for_each_car(mixed: TwoGames) -> None:
    """R4.2: two cars on one circuit."""
    circuits = {c["track_id"]: c for c in mixed.get("/circuits")["items"]}
    assert {track: c["game"] for track, c in circuits.items()} == {
        90: "f1_23", LONG: "assetto_corsa", SHORT: "assetto_corsa"
    }
    best = [
        (b["car_type_name"], b["car_name"], b["formula"], b["session_uid"], b["lap_time_ms"])
        for b in circuits[LONG]["best"]
    ]
    assert best == [
        ("Race Car", "Race Car", RACE_CAR, "3", 65_000),
        ("Road Car", "Road Car", ROAD_CAR, "2", 70_000),
    ]
    assert [b["session_uid"] for b in circuits[SHORT]["best"]] == ["4"]
    assert [b["session_uid"] for b in circuits[90]["best"]] == ["1"]


def test_the_zones_are_defined_for_each_car(mixed: TwoGames) -> None:
    assert zones_for(mixed.paths, LONG, ROAD_CAR).defined_by.session_uid == "2"
    assert zones_for(mixed.paths, LONG, RACE_CAR).defined_by.session_uid == "3"
    for uid in ("1", "2", "3", "4"):
        assert mixed.get(f"/sessions/{uid}/zones")["defined_by"]["session_uid"] == uid


def test_the_laps_at_a_circuit_say_their_car(mixed: TwoGames) -> None:
    items = mixed.get(f"/laps?track_id={LONG}")["items"]
    assert {(i["session_uid"], i["game"], i["car_name"], i["formula"]) for i in items} == {
        ("2", "assetto_corsa", "Road Car", ROAD_CAR), ("3", "assetto_corsa", "Race Car", RACE_CAR)
    }
    assert all(i["has_trace"] for i in items)


def test_only_drives_with_a_setup_are_in_the_setups(mixed: TwoGames) -> None:
    """Assetto Corsa doesn't give one."""
    assert [i["session_uid"] for i in mixed.get("/setups")["items"]] == ["1"]


def test_the_live_page_and_the_wheel_ask_only_for_f1_23(mixed: TwoGames) -> None:
    found = earlier.load(mixed.paths, 90, 0, 10, "0")
    assert found == earlier.load(mixed.paths, 90, 0, 10, "2")
    find = make_provider(mixed.paths)
    assert find(90, 0, "ABS", "dry", "0") is None  # only Assetto Corsa has these assists here
    mixed.old("6", {1: 59_000}, day=6, session_values={"assists_summary": "ABS"})
    assert find(90, 0, "ABS", "dry", "0").session_uid == "6"


# ---------------------------------------------------------------- comparing


def refused(library: TwoGames, lap: str, reference: str) -> dict:
    """The same refusal from the comparison and from the zones."""
    error = library.get(f"/compare?lap={lap}&reference={reference}", 409)["error"]
    uid = lap.split(":")[0]
    assert library.get(f"/sessions/{uid}/zones?reference={reference}", 409)["error"] == error
    return error


def test_laps_of_different_games_are_refused(mixed: TwoGames) -> None:
    for lap, reference in (("1:1", "2:1"), ("2:1", "5:1")):
        error = refused(mixed, lap, reference)
        assert error["code"] == "different_games"
        assert "F1 23" in error["message"] and "Assetto Corsa" in error["message"]


def test_laps_of_different_circuits_and_layouts_are_refused(mixed: TwoGames) -> None:
    error = refused(mixed, "2:1", "4:1")
    assert error["code"] == "different_circuits"
    assert f"Circuit {LONG} with one at Circuit {SHORT}" in error["message"]


def test_two_layouts_with_one_name_are_told_apart(library: TwoGames) -> None:
    same = {"track_name": "Mine"}
    library.assetto("1", {1: 60_000}, session=same | {"track_layout": "long"})
    library.assetto("2", {1: 60_000}, track=SHORT, session=same | {"track_layout": None})
    assert "Mine (long) with one at Mine (no layout)" in refused(library, "1:1", "2:1")["message"]


def context(library: TwoGames, session: dict | None = None, lap: dict | None = None,
            **options) -> dict:
    """A lap with these changes against one without."""
    library.assetto("1", {1: 60_000})
    library.assetto("2", {1: 60_000}, session=session, lap=lap, **options)
    return library.get("/compare?lap=2:1&reference=1:1")["context"]


def test_the_conditions_of_a_lap(library: TwoGames) -> None:
    found = context(library)
    assert found["differs"] == found["not_known"] == []
    assert found["reference"] == {
        "game": "assetto_corsa", "car_name": "Road Car", "session_uid": "1", "lap_number": 1,
        "started_at": "2026-01-01T10:00:00+00:00", "session_type_name": "Practice",
        "car_type_name": "Road Car", "formula": ROAD_CAR, "assists_summary": "ABS",
        "assists_known": True, "tyre": "Semislicks", "tyre_age_laps": 1,
        "tyre_wear_start_pct": 2, "fuel_in_tank_start": 30.0, "weather_name": "clear",
        "air_temp_c": 20, "track_temp_c": 30, "grip": 0.96, "ai_difficulty": None,
        "counts": True, "exclusion_reason": None,
    }


@pytest.mark.parametrize(
    "name, change",
    [
        ("session_type_name", {"type_name": "Race"}),
        ("formula", {"car": RACE_CAR}),
        ("assists_summary", {"session": {"assists_summary": "ABS, automatic clutch"}}),
        ("tyre", {"lap": {"tyre_visual_compound_name": "Street"}}),
        ("tyre_age_laps", {"lap": {"tyre_age_laps": 2}}),
        ("tyre_wear_start_pct", {"lap": {"tyre_wear_start_rl": 3.0}}),
        ("fuel_in_tank_start", {"lap": {"fuel_in_tank_start": 30.1}}),
        ("weather_name", {"session": {"weather_name": "fog"}}),
        ("air_temp_c", {"session": {"air_temp_c": 21}}),
        ("track_temp_c", {"session": {"track_temp_c": 31}}),
        ("grip", {"lap": {"grip": 0.97}}),
        ("ai_difficulty", {"session": {"ai_difficulty": 90}}),
    ],
)
def test_each_condition_that_differs_is_named(library: TwoGames, name: str, change: dict) -> None:
    """R4.3."""
    assert context(library, **change)["differs"] == [name]


def test_what_looks_the_same_is_the_same(library: TwoGames) -> None:
    lap = {"fuel_in_tank_start": 30.04, "grip": 0.9649, **wear(2.4)}
    assert context(library, lap=lap)["differs"] == []


def test_the_grip_of_the_drive_if_the_lap_has_none(library: TwoGames) -> None:
    found = context(library, lap={"grip": None})
    assert found["lap"]["grip"] == 0.95 and found["differs"] == ["grip"]


def test_assists_that_are_not_known_are_never_the_same(library: TwoGames) -> None:
    """R4.4."""
    unknown = {"assists_known": False, "assists_summary": "ABS"}
    found = context(library, session=unknown)
    assert found["lap"]["assists_summary"] == "assists not known"
    assert (found["differs"], found["not_known"]) == (["assists_summary"], [])
    library.assetto("3", {1: 60_000}, session=unknown)
    found = library.get("/compare?lap=2:1&reference=3:1")["context"]
    assert (found["differs"], found["not_known"]) == ([], ["assists_summary"])
    assert library.get("/sessions/2")["assists_summary"] == "assists not known"
    listed = {i["session_uid"]: i["assists_summary"] for i in library.get("/sessions")["items"]}
    assert listed == {"1": "ABS", "2": "assists not known", "3": "assists not known"}


def test_a_value_that_neither_lap_has_is_named(library: TwoGames) -> None:
    nothing = {"lap": {"tyre_wear_start_fl": None}}
    assert context(library, **nothing)["differs"] == ["tyre_wear_start_pct"]
    library.assetto("3", {1: 60_000}, **nothing)
    found = library.get("/compare?lap=2:1&reference=3:1")["context"]
    assert (found["differs"], found["not_known"]) == ([], ["tyre_wear_start_pct"])


def test_the_conditions_of_f1_23_are_those_of_before(library: TwoGames) -> None:
    fuel = {"fuel_in_tank_start": 10.6}
    library.old("1", {1: 60_000}, lap_values={"fuel_in_tank_start": 10.0})
    library.drive("2", {1: 60_000}, lap_values=fuel, session_values={"air_temp_c": 9})
    found = library.get("/compare?lap=2:1&reference=1:1")["context"]
    assert found.keys() == {"lap", "reference", "differs"}
    assert found["differs"] == [], "less than a kilogram, and no air temperature"
    assert found["lap"].keys() == {
        "session_uid", "lap_number", "started_at", "session_type_name", "car_type_name",
        "formula", "assists_summary", "tyre", "tyre_age_laps", "fuel_in_tank_start",
        "weather_name", "track_temp_c", "ai_difficulty", "counts", "exclusion_reason",
        "game", "car_name",
    }


# ---------------------------------------------------------------- waiting drives


def test_the_status_counts_the_waiting_drives(mixed: TwoGames) -> None:
    for uid in ("71", "72"):
        (mixed.paths.raw_dir / f"2026-01-09T10-00-00_{uid}.f1raw").touch()
        set_waiting(mixed.paths, uid, WaitingDrive("assetto_corsa", "Race", "Mine"))
    assert mixed.get("/status")["waiting"] == [
        {"game": "assetto_corsa", "session_type_name": "Race", "drives": 2}
    ]
