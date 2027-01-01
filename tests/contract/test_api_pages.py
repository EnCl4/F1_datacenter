"""Feature 008, T4 -- the routes of the new pages against design 4.1 to 4.5.

The library is made by the test: every drive, lap and setup is invented.
"""

from __future__ import annotations

import hashlib
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from rdc.analysis.zones import zones_for
from rdc.api.main import create_app
from rdc.config import Paths
from rdc.ingest import INGEST_VERSION
from rdc.store import catalog, layout, schema

LENGTH = 1000
SLOWEST = 500
SETUP = {
    name: 1 for name in schema.SETUP_SCHEMA.names if name not in ("session_uid", "lap_number")
} | {"front_wing": 25, "front_toe": 0.05, "fuel_load": 10.0}
OTHER_SETUP = SETUP | {"front_wing": 24}


class Library:
    """Writes drives, each with its laps as {number: time}. A time of None is unfinished."""

    def __init__(self, paths: Paths) -> None:
        paths.ensure()
        self.paths = paths
        self.client = TestClient(create_app(paths))

    def get(self, url: str, status: int = 200):
        response = self.client.get(f"/api{url}")
        assert response.status_code == status, response.text
        return response.json()

    def drive(
        self,
        uid: str,
        laps: dict[int, int | None],
        *,
        day: int = 1,
        track: int = 90,
        type_name: str = "Race",
        formula: int = 0,
        not_counting: tuple[int, ...] = (),
        setups: dict[int, dict] | None = None,
        version: str = INGEST_VERSION,
        recording: bool = True,
        offset: float = 0.0,
        cars: int = 1,
        session_values: dict | None = None,
        lap_values: dict | None = None,
    ) -> str:
        started = f"2026-01-{day:02}T10:00:00+00:00"
        counting = {n: ms for n, ms in laps.items() if ms and n not in not_counting}
        best = min(counting, key=counting.get, default=None)
        recording_id = f"2026-01-{day:02}T10-00-00_{uid}"
        session = {
            "session_uid": uid, "started_at": started, "track_id": track,
            "track_name": f"Circuit {track}", "track_length_m": LENGTH, "formula": formula,
            "session_type_name": type_name, "ingest_version": version, "num_laps": len(laps),
            "session_category": "race" if type_name == "Race" else "time_trial",
            "best_lap_number": best, "best_lap_ms": best and counting[best],
        } | (session_values or {})
        rows = [
            {
                "session_uid": uid, "lap_number": n, "lap_time_ms": ms, "counts": n in counting,
                "penalties_s": 0, "pit_status": 0, "under_safety_car": False,
                "tyre_visual_compound": 16, "tyre_age_laps": n, "car_position": 1,
            } | (lap_values or {})
            for n, ms in laps.items()
        ]
        field = [
            {"session_uid": uid, "car_idx": i, "name": f"Driver {i}", "is_player": i == 0}
            for i in range(cars)
        ]
        files = {
            layout.SESSION_FILE: ([session], schema.SESSION_SCHEMA),
            layout.LAPS_FILE: (rows, schema.LAP_SCHEMA),
            layout.STINTS_FILE: ([], schema.STINT_SCHEMA),
            layout.TRACES_FILE: (self._traces(uid, laps, offset), schema.TRACE_SCHEMA),
            layout.RECORDINGS_FILE: (
                [{"recording_id": recording_id, "session_uid": uid}], schema.RECORDING_SCHEMA
            ),
            layout.FIELD_FILE: (field, schema.FIELD_SCHEMA),
            layout.FIELD_LAPS_FILE: (
                [
                    {"session_uid": uid, "car_idx": i, "lap_number": n, "lap_time_ms": ms + i}
                    for i in range(cars) for n, ms in laps.items() if ms
                ],
                schema.FIELD_LAPS_SCHEMA,
            ),
            layout.TIMELINE_FILE: ([], schema.TIMELINE_SCHEMA),
            layout.EVENTS_FILE: ([], schema.EVENT_SCHEMA),
        }
        if setups:
            files[layout.SETUP_FILE] = (
                [{"session_uid": uid, "lap_number": n, **s} for n, s in setups.items()],
                schema.SETUP_SCHEMA,
            )
        folder = layout.session_dir(self.paths, uid)
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for name, (content, columns) in files.items():
            pq.write_table(schema.table_from_rows(content, columns), folder / name)
        if recording:
            (self.paths.raw_dir / f"{recording_id}.f1raw.zst").touch()
        return uid

    @staticmethod
    def _traces(uid: str, laps: dict[int, int | None], offset: float) -> list[dict]:
        metres = np.arange(LENGTH + 1)
        speed = np.minimum(300.0, 100.0 + np.abs(metres - SLOWEST))
        return [
            {
                "session_uid": uid, "lap_number": n, "distance_m": int(m),
                "time_ms": m * ms / LENGTH, "speed_kph": float(speed[m]),
                "brake": 0.8 if 400 <= m <= SLOWEST else 0.0,
                "throttle": 0.0 if 400 <= m < 550 else 1.0,
                "x": None if 60 < m < 70 else offset + m + 0.4, "z": -float(m),
            }
            for n, ms in laps.items() if ms
            for m in metres
        ]

    def files(self) -> dict[str, str]:
        return {
            str(file): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in self.paths.data_dir.rglob("*") if file.is_file()
        }


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(Paths(tmp_path))


# ---------------------------------------------------------------- circuits


def test_circuits(library: Library) -> None:
    library.drive("1", {1: 61_000, 2: 60_000, 3: None}, day=1)
    library.drive("2", {1: 60_500}, day=2)
    library.drive("3", {1: 62_000}, day=3, type_name="Time Trial")
    library.drive("4", {1: 59_000}, day=4, formula=8, offset=100)
    library.drive("5", {1: None}, day=5)
    library.drive("6", {1: 70_000}, day=6, track=91, formula=5)

    other, circuit = library.get("/circuits")["items"]

    assert other["track_id"] == 91, "the circuit driven last is first"
    assert set(circuit) == {
        "track_id", "track_name", "game", "length_m", "drives", "last_at", "outline", "best"
    }
    assert (circuit["track_name"], circuit["length_m"]) == ("Circuit 90", LENGTH)
    assert circuit["drives"] == 4, "a drive without a full lap isn't counted"
    assert circuit["last_at"] == "2026-01-04T10:00:00+00:00"
    assert circuit["best"] == [
        {"session_uid": uid, "lap_number": lap, "lap_time_ms": ms, "session_type_name": kind,
         "car_type_name": car, "formula": formula, "car_name": None}
        for uid, lap, ms, kind, car, formula in (
            ("4", 1, 59_000, "Race", "Car type 8", 8),
            ("1", 2, 60_000, "Race", "F1 2023", 0),
            ("3", 1, 62_000, "Time Trial", "F1 2023", 0),
        )
    ]


def test_the_outline_has_a_whole_metre_point_every_32_m(library: Library) -> None:
    library.drive("1", {1: 60_000})
    library.drive("2", {1: 59_000}, formula=8, offset=100)
    outline = library.get("/circuits")["items"][0]["outline"]
    # From the fastest lap, without the point at 64 m, which is in a recording gap.
    assert outline == [[100 + m, -m] for m in range(0, LENGTH + 1, 32) if m != 64]
    assert all(type(value) is int for point in outline for value in point)


def test_the_outline_is_the_lap_that_defines_the_zones(library: Library) -> None:
    """Also when the fastest lap has no trace."""
    library.drive("1", {1: 60_000}, offset=50)
    library.drive("2", {1: 59_000}, offset=100)
    (layout.session_dir(library.paths, "2") / layout.TRACES_FILE).unlink()
    [circuit] = library.get("/circuits")["items"]
    assert circuit["best"][0]["session_uid"] == "2"
    assert zones_for(library.paths, 90, 0).defined_by.session_uid == "1"
    assert circuit["outline"][0] == [50, 0]


def test_the_outline_follows_the_library(library: Library) -> None:
    library.drive("1", {1: 60_000})
    assert library.get("/circuits")["items"][0]["outline"][0] == [0, 0]
    library.drive("1", {1: 60_000}, offset=50)  # processed again
    assert library.get("/circuits")["items"][0]["outline"][0] == [50, 0]
    library.drive("2", {1: 59_000}, offset=200)
    assert library.get("/circuits")["items"][0]["outline"][0] == [200, 0]
    shutil.rmtree(layout.session_dir(library.paths, "2"))
    assert library.get("/circuits")["items"][0]["outline"][0] == [50, 0]


def test_equal_laps_the_one_driven_first_is_the_best(library: Library) -> None:
    library.drive("1", {1: 60_000}, day=2)
    library.drive("2", {4: 60_000, 5: 60_000}, day=1)
    best = library.get("/circuits")["items"][0]["best"]
    assert [(b["session_uid"], b["lap_number"]) for b in best] == [("2", 4)]


def test_a_circuit_without_a_counting_lap(library: Library) -> None:
    """It has no best lap, but the fastest full lap still shows its shape."""
    library.drive("1", {1: 60_000}, not_counting=(1,))
    library.drive("2", {1: 59_000, 2: None}, not_counting=(1,), offset=50)
    [circuit] = library.get("/circuits")["items"]
    assert (circuit["drives"], circuit["best"], circuit["outline"][0]) == (2, [], [50, 0])


def test_a_slower_lap_that_counts_gives_the_outline(library: Library) -> None:
    library.drive("1", {1: 60_000})
    library.drive("2", {1: 59_000}, not_counting=(1,), offset=50)
    assert library.get("/circuits")["items"][0]["outline"][0] == [0, 0]


# ---------------------------------------------------------------- setups


def test_setups_are_runs_of_laps(library: Library) -> None:
    library.drive(
        "1", dict.fromkeys(range(1, 6), 60_000), day=1,
        setups={1: SETUP, 2: SETUP | {"fuel_load": 9.0}, 3: OTHER_SETUP, 4: OTHER_SETUP, 5: SETUP},
    )
    library.drive("2", {1: 60_000}, day=2, setups={1: OTHER_SETUP | {"fuel_load": 50.0}})
    body = library.get("/setups")

    assert body["waiting"] == 0
    runs = [(i["session_uid"], i["from_lap"], i["to_lap"]) for i in body["items"]]
    assert runs == [("2", 1, 1), ("1", 1, 2), ("1", 3, 4), ("1", 5, 5)]
    newest, first, second, third = body["items"]
    assert first["setup_id"] == third["setup_id"] != second["setup_id"]
    assert newest["setup_id"] == second["setup_id"], "fuel load isn't part of a setup"
    assert first["values"] == SETUP, "the values of its first lap, with the game's names"


def test_setups_while_drives_wait(library: Library) -> None:
    library.drive("1", {1: 60_000}, setups={1: SETUP})
    library.drive("2", {1: 60_000}, version="1.2.2")
    library.drive("3", {1: None})  # processed, but without a complete lap
    library.drive("4", {1: 60_000}, version="1.2.2", recording=False)  # nothing to process
    body = library.get("/setups")
    assert body["waiting"] == 1
    assert [i["session_uid"] for i in body["items"]] == ["1"]


def test_setups_before_any_drive_has_one(library: Library) -> None:
    library.drive("1", {1: 60_000}, version="1.2.2")
    assert library.get("/setups") == {"items": [], "waiting": 1}


# ---------------------------------------------------------------- zones and race


def test_zones(library: Library) -> None:
    library.drive("1", {1: 60_000, 2: 61_000, 3: 62_000})
    body = library.get("/sessions/1/zones")
    assert set(body) == {
        "defined_by", "reference", "full_laps", "enough_laps", "best_zones_joined_ms",
        "best_zones_gain_ms", "zones",
        "reference_zones", "laps",
    }
    assert body["reference"] == {"session_uid": "1", "lap_number": 1, "lap_time_ms": 60_000}
    assert [z["slowest_m"] for z in body["zones"]] == [SLOWEST]
    assert [lap["zones"][0]["loss_ms"] for lap in body["laps"]] == [0, 1000, 2000]


def test_zones_against_a_lap_of_another_drive(library: Library) -> None:
    library.drive("1", {1: 60_000})
    library.drive("2", {4: 59_000}, formula=8)
    library.drive("3", {1: 59_000}, track=91)
    body = library.get("/sessions/1/zones?reference=2:4")
    assert body["laps"][0]["zones"][0]["loss_ms"] == 1000
    assert body["defined_by"] == {"session_uid": "1", "lap_number": 1}
    for reference, status, code in (
        ("3:1", 409, "different_circuits"),
        ("2:9", 404, "lap_not_found"),
        ("nonsense", 400, "bad_lap_ref"),
        ("", 400, "bad_lap_ref"),
    ):
        error = library.get(f"/sessions/1/zones?reference={reference}", status)["error"]
        assert error["code"] == code and error["message"]


def test_race(library: Library) -> None:
    library.drive("1", {1: 60_000, 2: 61_000}, cars=3)
    body = library.get("/sessions/1/race")
    assert set(body) == {
        "finished", "laps_recorded", "total_laps", "line_position", "final_position",
        "penalties_s", "pit_laps", "start_rival", "cars", "tyres", "conditions",
        "safety_car_laps", "events",
    }
    assert [car["to_you_ms"] for car in body["cars"]] == [[0, 0], [1, 2], [2, 4]]


def test_not_a_race(library: Library) -> None:
    library.drive("1", {1: 60_000}, type_name="Time Trial")
    library.drive("2", {1: 60_000}, cars=1)
    for uid in ("1", "2"):
        assert library.get(f"/sessions/{uid}/race", 409)["error"]["code"] == "not_a_race"


def test_an_unknown_drive_is_a_404(library: Library) -> None:
    for part in ("zones", "race"):
        assert library.get(f"/sessions/9/{part}", 404)["error"]["code"] == "session_not_found"


# ---------------------------------------------------------------- today's answers (4.5)


def test_sessions_say_their_car_type_and_full_laps(library: Library) -> None:
    library.drive("1", {1: 60_000, 2: 61_000, 3: None}, not_counting=(2,), formula=5)
    library.drive("2", {1: None}, day=2)
    items = library.get("/sessions?limit=5000&track_id=90")["items"]
    found = [(i["session_uid"], i["num_laps"], i["num_full_laps"], i["car_type_name"]) for i in items]
    assert found == [("2", 1, 0, "F1 2023"), ("1", 3, 2, "Supercar")]
    for item in items:
        details = library.get(f"/sessions/{item['session_uid']}")
        assert {name: details[name] for name in item} == item
    library.get("/sessions?limit=5001", 422)


def test_laps_at_a_circuit_say_their_car_type(library: Library) -> None:
    library.drive("1", {1: 60_000}, formula=8)
    [lap] = library.get("/laps?track_id=90")["items"]
    assert set(lap) == {
        "session_uid", "started_at", "session_type_name", "car_type_name", "lap_number",
        "lap_time_ms", "counts", "exclusion_reason", "off_track_ms", "has_trace", "game", "car_name",
        "formula",
    }
    assert lap["car_type_name"] == "Car type 8"


def test_compare_across_car_types(library: Library) -> None:
    library.drive("1", {1: 60_000})
    library.drive("2", {1: 61_000}, formula=8, type_name="Time Trial")
    context = library.get("/compare?lap=2:1&reference=1:1")["context"]
    assert (context["lap"]["car_type_name"], context["lap"]["formula"]) == ("Car type 8", 8)
    assert context["reference"]["session_type_name"] == "Race"
    assert context["differs"] == ["session_type_name", "formula"]


# ---------------------------------------------------------------- the whole library


def test_an_empty_library(library: Library) -> None:
    assert library.get("/circuits") == {"items": []}
    assert library.get("/setups") == {"items": [], "waiting": 0}


def test_no_route_writes(library: Library) -> None:
    library.drive("1", {1: 60_000, 2: 61_000}, cars=2, setups={1: SETUP})
    before = library.files()
    for url in ("/circuits", "/setups", "/sessions/1/zones", "/sessions/1/race", "/sessions",
                "/sessions/1", "/laps?track_id=90", "/compare?lap=1:2"):
        library.get(url)
    assert library.files() == before


def test_a_drive_that_is_being_replaced(library: Library) -> None:
    """Between the two renames, only the old folder exists (feature 007)."""
    library.drive("1", {1: 60_000}, setups={1: SETUP})
    expected = library.get("/circuits"), library.get("/setups")
    layout.session_dir(library.paths, "1").rename(layout.old_session_dir(library.paths, "1"))
    assert (library.get("/circuits"), library.get("/setups")) == expected


def test_questions_at_the_same_time_see_their_own_library(tmp_path) -> None:
    """All queries of a program share one database, each with views of its own."""
    libraries = [Library(Paths(tmp_path / str(n))) for n in range(3)]
    for n, library in enumerate(libraries, 1):
        for drive in range(n):
            library.drive(str(drive + 1), {1: 60_000 + n})

    def ask(n: int) -> tuple[int, int]:
        paths = libraries[n % 3].paths
        with catalog.connect(paths) as con:
            drives = con.execute("SELECT count(*) FROM sessions").fetchone()[0]
            return drives, con.execute("SELECT min(lap_time_ms) FROM laps").fetchone()[0]

    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(ask, range(60)))
    assert answers == [(n % 3 + 1, 60_001 + n % 3) for n in range(60)]
