"""Feature 008, T1 -- braking zones, their results per lap and per drive, and the sentences.

Every lap here is made by the test, with known places, losses and spreads.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from rdc.analysis import zones
from rdc.analysis.compare import CompareError, LapRef
from rdc.config import Paths
from rdc.ingest.traces import TraceBuilder, merge
from rdc.store import catalog, layout, schema

LENGTH = 2000
SLOW = (600, 1400)  #: the slowest points of a normal lap; the zones are 0-1000 and 1000-2000
BASE_MS = 40_000
TRACK, FORMULA = 90, 0


@dataclass
class Lap:
    """A lap whose zones have the given losses against a lap of ``BASE_MS``."""

    number: int
    loss: tuple[int, int] = (0, 0)
    counts: bool = True
    brake_at: tuple[int | None, int | None] = (500, 1300)
    slow: tuple[int, ...] = SLOW
    slowest_kph: float = 100.0
    throttle_from: tuple[int, int] = (650, 1450)
    trace: bool = True
    timed: bool = True
    pit_status: int = 0  #: 1: went into the pit lane, 2: started in it
    safety_car: bool = False
    in_lap: bool = False  #: what the game suggests, not a real stop
    gaps: list[tuple[int, int]] = field(default_factory=list)
    later: dict[int, float] = field(default_factory=dict)  #: metre -> speed there

    @property
    def time_ms(self) -> int:
        return BASE_MS + sum(self.loss)

    def speed(self) -> np.ndarray:
        d = np.arange(LENGTH + 1, dtype=float)
        v = np.full(d.shape, 300.0)
        for m in self.slow:
            v = np.minimum(v, self.slowest_kph + 2 * np.abs(d - m))
        for metre, kph in self.later.items():
            v[metre] = kph
        return v

    def rows(self, uid: str) -> list[dict]:
        d = np.arange(LENGTH + 1)
        time = d * (BASE_MS / LENGTH)
        time = time + np.interp(d, [0, 1000, 2000], [0, self.loss[0], sum(self.loss)])
        brake, throttle = np.zeros(d.shape), np.ones(d.shape)
        for at, m, full in zip(self.brake_at, SLOW, self.throttle_from, strict=True):
            if at is not None:
                brake[at : m + 1] = 0.8
                throttle[at:full] = 0.0
        channels = {
            "time_ms": time,
            "speed_kph": self.speed(),
            "brake": brake,
            "throttle": throttle,
        }
        for start, end in self.gaps:
            for values in channels.values():
                values[start:end] = np.nan
        return [
            {"session_uid": uid, "lap_number": self.number, "distance_m": int(i)}
            | {k: None if np.isnan(v[i]) else float(v[i]) for k, v in channels.items()}
            for i in d
        ]


def write_drive(
    paths: Paths,
    uid: str,
    laps: list[Lap],
    *,
    track: int = TRACK,
    formula: int = FORMULA,
    started_at: str = "2026-01-01T10:00:00+00:00",
) -> str:
    counting = [lap for lap in laps if lap.counts and lap.timed]
    best = min(counting, key=lambda lap: lap.time_ms, default=None)
    session = {
        "session_uid": uid,
        "started_at": started_at,
        "track_id": track,
        "track_name": f"Circuit {track}",
        "track_length_m": LENGTH,
        "formula": formula,
        "best_lap_number": best and best.number,
        "best_lap_ms": best and best.time_ms,
    }
    lap_rows = [
        {
            "session_uid": uid,
            "lap_number": lap.number,
            "counts": lap.counts and lap.timed,
            "lap_time_ms": lap.time_ms if lap.timed else None,
            "pit_status": lap.pit_status,
            "under_safety_car": lap.safety_car,
            "is_in_lap": lap.in_lap,
        }
        for lap in laps
    ]
    traces = [row for lap in laps if lap.trace for row in lap.rows(uid)]
    folder = layout.session_dir(paths, uid)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows, columns in (
        (layout.SESSION_FILE, [session], schema.SESSION_SCHEMA),
        (layout.LAPS_FILE, lap_rows, schema.LAP_SCHEMA),
        (layout.STINTS_FILE, [], schema.STINT_SCHEMA),
        (layout.TRACES_FILE, traces, schema.TRACE_SCHEMA),
    ):
        pq.write_table(schema.table_from_rows(rows, columns), folder / name)
    return uid


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    paths.ensure()
    return paths


def lap_zone(result: dict, lap: int, zone: int) -> dict:
    row = next(row for row in result["laps"] if row["lap_number"] == lap)
    return next(z for z in row["zones"] if z["number"] == zone)


# ---------------------------------------------------------------- finding the zones


def speed_with(*slow: int, n: int = LENGTH + 1, drop: float = 200.0) -> np.ndarray:
    d = np.arange(n, dtype=float)
    v = np.full(n, 300.0)
    for m in slow:
        v = np.minimum(v, 300.0 - drop + 2 * np.abs(d - m))
    return v


def test_the_slowest_points_are_found() -> None:
    assert zones.find_zones(speed_with(600, 1400)) == [600, 1400]


def test_a_drop_must_be_more_than_25_kph() -> None:
    assert zones.find_zones(speed_with(600, drop=25.0)) == []
    assert zones.find_zones(speed_with(600, drop=26.0)) == [600]


def test_the_drop_is_looked_for_in_the_320_m_before() -> None:
    v = np.full(1001, 200.0)
    v[:100] = 300.0
    v[419] = 199.0  # metre 99 is the last fast one, 320 m before
    assert zones.find_zones(v) == [100, 419]
    v[419], v[420] = 200.0, 199.0
    assert zones.find_zones(v) == [100]


def test_only_the_lowest_point_within_80_m_counts() -> None:
    v = speed_with(600)
    v[680] = 99.0
    assert zones.find_zones(v) == [680]
    v = speed_with(600)
    v[681] = 99.0  # 81 m away, so both are the lowest around them; but they are too close
    assert zones.find_zones(v) == [600]


def test_zones_are_more_than_112_m_apart() -> None:
    assert zones.find_zones(speed_with(600, 712)) == [600]
    assert zones.find_zones(speed_with(600, 713)) == [600, 713]


def test_the_first_and_last_64_m_have_no_slowest_point() -> None:
    n = 1000
    v = np.full(n, 300.0)
    for metre, expected in ((63, []), (64, [64]), (n - 65, [n - 65]), (n - 64, [])):
        one = v.copy()
        one[metre] = 200.0
        assert zones.find_zones(one) == expected, metre


def test_a_missing_value_within_80_m_rules_a_point_out() -> None:
    for metre, expected in ((519, [600]), (520, []), (680, []), (681, [600])):
        v = speed_with(600)
        v[metre] = np.nan
        assert zones.find_zones(v) == expected, metre


def test_equal_lowest_speeds_give_the_first_metre() -> None:
    v = speed_with(600)
    v[600:760] = 100.0
    assert zones.find_zones(v) == [600]


def test_a_lap_without_values_has_no_zones() -> None:
    assert zones.find_zones(np.full(1000, np.nan)) == []
    assert zones.find_zones(np.array([])) == []


# ---------------------------------------------------------------- one set for everyone


def test_the_fastest_counting_lap_defines_the_zones(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1, (100, 0)), Lap(2, (-500, 0), counts=False)])
    write_drive(paths, "2", [Lap(4, (0, 50), slow=(620, 1410))])
    found = zones.zones_for(paths, TRACK, FORMULA)
    assert found.defined_by == LapRef("2", 4)
    assert [(z.number, z.start_m, z.slowest_m, z.end_m) for z in found.zones] == [
        (1, 0, 620, 1015),
        (2, 1015, 1410, LENGTH),
    ]


def test_all_drives_of_a_circuit_and_car_type_share_the_zones(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1, (100, 0), slow=(600,))])
    write_drive(paths, "2", [Lap(1)])
    write_drive(paths, "3", [Lap(1, (-900, 0), slow=(610, 1400))], formula=8)
    write_drive(paths, "4", [Lap(1, (-900, 0), slow=(610, 1400))], track=91)
    one, two = zones.drive_zones(paths, "1"), zones.drive_zones(paths, "2")
    assert one["defined_by"] == two["defined_by"] == {"session_uid": "2", "lap_number": 1}
    assert (
        [z["slowest_m"] for z in one["zones"]]
        == [z["slowest_m"] for z in two["zones"]]
        == [600, 1400]
    )
    assert zones.drive_zones(paths, "3")["zones"][0]["slowest_m"] == 610


def test_a_lap_without_a_trace_cannot_define_the_zones(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1, (-100, 0), trace=False), Lap(2)])
    assert zones.zones_for(paths, TRACK, FORMULA).defined_by == LapRef("1", 2)


def test_without_a_counting_lap_there_are_no_zones(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1, counts=False), Lap(2, (5, 0), counts=False)])
    assert zones.zones_for(paths, TRACK, FORMULA) is None
    result = zones.drive_zones(paths, "1")
    assert result["defined_by"] is None
    assert result["zones"] == result["reference_zones"] == []
    assert result["reference"] == {"session_uid": "1", "lap_number": 1, "lap_time_ms": BASE_MS}
    assert [(row["lap_number"], row["zones"]) for row in result["laps"]] == [(1, []), (2, [])]


def test_an_empty_library_has_no_zones(paths: Paths) -> None:
    assert zones.zones_for(paths, TRACK, FORMULA) is None


def test_zones_of_a_deleted_or_replaced_drive_are_forgotten(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1, (100, 0))])
    write_drive(paths, "2", [Lap(1, slow=(620, 1400))])
    assert zones.zones_for(paths, TRACK, FORMULA).zones[0].slowest_m == 620
    write_drive(paths, "2", [Lap(1, slow=(630, 1400))])  # processed again
    assert zones.zones_for(paths, TRACK, FORMULA).zones[0].slowest_m == 630
    shutil.rmtree(layout.session_dir(paths, "2"))
    assert zones.zones_for(paths, TRACK, FORMULA).defined_by == LapRef("1", 1)
    shutil.rmtree(layout.session_dir(paths, "1"))
    assert zones.zones_for(paths, TRACK, FORMULA) is None


def test_a_folder_without_a_session_changes_nothing(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1)])
    layout.session_dir(paths, "2").mkdir()
    assert zones.zones_for(paths, TRACK, FORMULA).defined_by == LapRef("1", 1)


def test_the_zones_are_kept_while_the_library_is_the_same(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_drive(paths, "1", [Lap(1)])
    first = zones.zones_for(paths, TRACK, FORMULA)
    monkeypatch.setattr(zones, "find_zones", lambda speed: pytest.fail("worked out again"))
    assert zones.zones_for(paths, TRACK, FORMULA) == first


def test_a_drive_is_read_again_when_it_is_replaced_meanwhile(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_drive(paths, "1", [Lap(1), Lap(2, (40, 0))])
    real, asked = catalog._read_table, set()

    def read_table(file: Path, **options):
        """Every question fails the first time."""
        question = (file, str(options))
        if question not in asked:
            asked.add(question)
            raise FileNotFoundError(file)
        return real(file, **options)

    monkeypatch.setattr(catalog, "_read_table", read_table)
    monkeypatch.setattr(catalog, "RETRY_AFTER_SECONDS", 0)
    assert lap_zone(zones.drive_zones(paths, "1"), 2, 1)["loss_ms"] == 40


def test_one_drive_can_be_left_out(paths: Paths) -> None:
    """For the live coach, which knows the laps of its own drive (feature 013)."""
    write_drive(paths, "1", [Lap(1, (100, 0), slow=(620, 1410))])
    write_drive(paths, "2", [Lap(1)])
    found = zones.zones_for(paths, TRACK, FORMULA, without="2")
    assert (found.defined_by, found.lap_time_ms) == (LapRef("1", 1), BASE_MS + 100)
    assert zones.zones_for(paths, TRACK, FORMULA).defined_by == LapRef("2", 1)
    assert zones.zones_for(paths, TRACK, FORMULA, without="1").defined_by == LapRef("2", 1)


def test_a_lap_defines_the_same_zones_without_the_library(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1)])
    found = zones.zones_for(paths, TRACK, FORMULA).zones
    assert zones.zones_of(Lap(1).speed().astype(np.float32)) == found
    assert found[-1].end_m == LENGTH


# ---------------------------------------------------------------- one lap in one zone


def test_the_places_and_speeds_of_a_zone(paths: Paths) -> None:
    """R6.2: exact to 1 m and 1 km/h."""
    other = Lap(
        2,
        (120, -45),
        brake_at=(480, 1320),
        slow=(610, 1395),
        slowest_kph=88.0,
        throttle_from=(655, 1471),
    )
    write_drive(paths, "1", [Lap(1, (0, 0)), other])
    result = zones.drive_zones(paths, "1")
    assert result["reference"] == {"session_uid": "1", "lap_number": 1, "lap_time_ms": BASE_MS}
    assert result["reference_zones"] == [
        {
            "number": 1,
            "brake_start_m": 500,
            "slowest_kph": 100,
            "slowest_at_m": 600,
            "full_throttle_m": 650,
            "later_kph": 300,
        },
        {
            "number": 2,
            "brake_start_m": 1300,
            "slowest_kph": 100,
            "slowest_at_m": 1400,
            "full_throttle_m": 1450,
            "later_kph": 300,
        },
    ]
    first, second = lap_zone(result, 2, 1), lap_zone(result, 2, 2)
    first.pop("sentence"), second.pop("sentence")
    assert first == {
        "number": 1,
        "brake_start_m": 480,
        "slowest_kph": 88,
        "slowest_at_m": 610,
        "full_throttle_m": 655,
        "later_kph": 268,
        "loss_ms": 120,
    }
    assert second == {
        "number": 2,
        "brake_start_m": 1320,
        "slowest_kph": 88,
        "slowest_at_m": 1395,
        "full_throttle_m": 1471,
        "later_kph": 298,
        "loss_ms": -45,
    }


def test_braking_that_began_before_the_search_has_no_known_start(paths: Paths) -> None:
    """The search starts 350 m before the slowest point, or at the start of the zone."""
    laps = [
        Lap(1, brake_at=(251, 1051)),
        Lap(2, (5, 0), brake_at=(250, 1050)),  # on at the first metre of the search
        Lap(3, (5, 0), brake_at=(200, 1000)),
    ]
    write_drive(paths, "1", laps)
    result = zones.drive_zones(paths, "1")
    assert [z["brake_start_m"] for z in result["reference_zones"]] == [251, 1051]
    for lap in (2, 3):
        assert [lap_zone(result, lap, k)["brake_start_m"] for k in (1, 2)] == [None, None]
    assert [z["brake_spread_m"] for z in result["zones"]] == [None, None]  # one known start


def test_braking_at_the_start_of_the_lap_has_no_known_start(paths: Paths) -> None:
    slow = (300, 1400)  # 350 m before it is before the line
    laps = [Lap(1, slow=slow, brake_at=(0, 1300)), Lap(2, (5, 0), slow=slow, brake_at=(1, 1300))]
    write_drive(paths, "1", laps)
    result = zones.drive_zones(paths, "1")
    assert result["reference_zones"][0]["brake_start_m"] is None
    assert lap_zone(result, 2, 1)["brake_start_m"] == 1


def test_the_spread_leaves_out_unknown_braking_points(paths: Paths) -> None:
    starts = (500, 510, 520, 200)
    laps = [Lap(n, (n, 0), brake_at=(at, 1300)) for n, at in enumerate(starts, start=1)]
    write_drive(paths, "1", laps)
    assert zones.drive_zones(paths, "1")["zones"][0]["brake_spread_m"] == 8.2


def test_a_zone_without_braking_or_full_throttle(paths: Paths) -> None:
    lap = Lap(1, brake_at=(None, 1300), throttle_from=(650, 1985))  # 16 m, up to the line
    late = Lap(2, (5, 0), throttle_from=(650, 1986))
    write_drive(paths, "1", [lap, late])
    result = zones.drive_zones(paths, "1")
    assert result["reference_zones"][0]["brake_start_m"] is None
    assert result["reference_zones"][1]["full_throttle_m"] == 1985
    assert lap_zone(result, 2, 2)["full_throttle_m"] is None


def test_missing_data_gives_null_only_where_it_is_needed(paths: Paths) -> None:
    laps = [
        Lap(1),
        Lap(2, (50, 60), gaps=[(300, 310)]),  # inside the braking window of zone 1
        Lap(3, (50, 60), gaps=[(590, 620)]),  # at the slowest point
        Lap(4, (50, 60), gaps=[(990, 1010)]),  # at the border of both zones
        Lap(5, (50, 60), gaps=[(700, 701)]),  # 100 m later
    ]
    write_drive(paths, "1", laps)
    result = zones.drive_zones(paths, "1")

    def empty(lap: int, zone: int) -> set[str]:
        return {name for name, value in lap_zone(result, lap, zone).items() if value is None}

    assert empty(2, 1) == {"brake_start_m", "sentence"}
    assert empty(3, 1) == {"slowest_kph", "slowest_at_m", "full_throttle_m", "sentence"}
    assert empty(4, 1) == {"loss_ms", "sentence"}
    assert "loss_ms" in empty(4, 2)
    assert empty(5, 1) == {"later_kph", "sentence"}
    assert empty(2, 2) == set()


# ---------------------------------------------------------------- the whole drive


def test_the_usual_loss_spread_typical_lap_and_joined_time(paths: Paths) -> None:
    """R4.4: loss exact to 1 ms, spread to 0.1 m."""
    laps = [
        Lap(1, (0, 0), brake_at=(500, 1300)),
        Lap(2, (100, -20), brake_at=(510, 1300)),
        Lap(3, (200, 90), brake_at=(520, 1300)),
        Lap(4, (170, -50), brake_at=(490, 1300), counts=False),
        Lap(5, (1500, 100), brake_at=(480, 1300)),  # left out of the median of zone 1 only
        Lap(6, (999, 999), timed=False),  # not a full lap
    ]
    write_drive(paths, "1", laps)
    result = zones.drive_zones(paths, "1")
    assert (result["full_laps"], result["enough_laps"]) == (5, True)
    first, second = result["zones"]
    assert first["usual_loss_ms"] == 170  # of 100, 170 and 200
    assert first["brake_spread_m"] == pytest.approx(14.1)  # 480 to 520 in steps of 10
    assert first["typical_lap"] == 3  # lap 4 is nearer, but doesn't count
    assert second["usual_loss_ms"] == 35  # of -50, -20, 90 and 100
    assert second["brake_spread_m"] == 0.0
    assert second["typical_lap"] == 3  # 55 away, as lap 2: the later one
    assert result["best_zones_joined_ms"] == BASE_MS - 20  # lap 4 doesn't count
    assert result["best_zones_gain_ms"] == 20
    assert [row["lap_number"] for row in result["laps"]] == [1, 2, 3, 4, 5]
    assert set(result) == {
        "defined_by",
        "reference",
        "full_laps",
        "enough_laps",
        "best_zones_joined_ms",
        "best_zones_gain_ms",
        "zones",
        "laps",
        "reference_zones",
    }
    assert set(first) == {
        "number",
        "start_m",
        "slowest_m",
        "end_m",
        "usual_loss_ms",
        "brake_spread_m",
        "typical_lap",
    }


def test_a_loss_of_1500_ms_is_left_out_either_way(paths: Paths) -> None:
    laps = [Lap(1), Lap(2, (1499, -1499)), Lap(3, (1500, -1500)), Lap(4, (3000, -1501))]
    write_drive(paths, "1", [laps[0], *(Lap(n.number, n.loss, counts=False) for n in laps[1:])])
    result = zones.drive_zones(paths, "1")
    assert [z["usual_loss_ms"] for z in result["zones"]] == [1499, -1499]
    assert [z["typical_lap"] for z in result["zones"]] == [None, None]
    assert result["best_zones_joined_ms"] == BASE_MS


def test_the_spread_leaves_out_real_pit_laps_and_safety_car_laps(paths: Paths) -> None:
    """R4.4: a lap that doesn't count stays in, also one the game only suggested to pit on."""
    laps = [
        Lap(1, brake_at=(500, 1300)),
        Lap(2, (10, 0), brake_at=(510, 1300), in_lap=True, counts=False),
        Lap(3, (20, 0), brake_at=(520, 1300), counts=False),
        Lap(4, (30, 0), brake_at=(420, 1300), counts=False, pit_status=1),
        Lap(5, (40, 0), brake_at=(430, 1300), counts=False, pit_status=2),
        Lap(6, (50, 0), brake_at=(440, 1300), counts=False, safety_car=True),
    ]
    write_drive(paths, "1", laps)
    first = zones.drive_zones(paths, "1")["zones"][0]
    assert first["brake_spread_m"] == 8.2
    assert first["usual_loss_ms"] == 30  # these laps are left out of the spread only


def test_the_spread_needs_three_braking_points(paths: Paths) -> None:
    laps = [Lap(1), Lap(2, (9, 0)), Lap(3, (9, 0), brake_at=(None, 1330))]
    write_drive(paths, "1", laps)
    spread = [z["brake_spread_m"] for z in zones.drive_zones(paths, "1")["zones"]]
    assert spread == [None, pytest.approx(14.1)]


def test_two_full_laps_are_too_few(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1), Lap(2, (80, -30)), Lap(3, timed=False)])
    result = zones.drive_zones(paths, "1")
    assert (result["full_laps"], result["enough_laps"]) == (2, False)
    assert result["best_zones_joined_ms"] is None
    for zone in result["zones"]:
        assert zone["usual_loss_ms"] is zone["brake_spread_m"] is zone["typical_lap"] is None
    assert lap_zone(result, 2, 1)["loss_ms"] == 80


def test_a_drive_without_a_counting_lap_uses_its_fastest_full_lap(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1)])
    laps = [Lap(1, (300, 0)), Lap(2, (100, 0), trace=False), Lap(3, (200, 0)), Lap(4, (260, 0))]
    write_drive(paths, "2", [Lap(n.number, n.loss, counts=False, trace=n.trace) for n in laps])
    result = zones.drive_zones(paths, "2")
    assert result["reference"]["lap_number"] == 3
    assert result["full_laps"] == 4
    assert [row["lap_number"] for row in result["laps"]] == [1, 3, 4]
    assert result["zones"][0]["usual_loss_ms"] == 80
    assert result["zones"][0]["typical_lap"] is None
    assert result["best_zones_joined_ms"] is None


def test_a_drive_without_a_full_lap(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1)])
    write_drive(paths, "2", [Lap(1, timed=False)])
    result = zones.drive_zones(paths, "2")
    assert result["reference"] is None
    assert result["laps"] == result["reference_zones"] == []
    assert [z["usual_loss_ms"] for z in result["zones"]] == [None, None]


# ---------------------------------------------------------------- another reference


def test_another_reference_changes_only_the_laps(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1), Lap(2, (100, 40)), Lap(3, (70, -10))])
    write_drive(paths, "2", [Lap(7, (-60, 30), slowest_kph=110.0)], formula=8)
    usual = zones.drive_zones(paths, "1")
    same = zones.drive_zones(paths, "1", LapRef("1", 2))
    other = zones.drive_zones(paths, "1", LapRef("2", 7))
    for result in (same, other):
        assert result["zones"] == usual["zones"]
        assert result["best_zones_joined_ms"] == usual["best_zones_joined_ms"]
        assert result["defined_by"] == usual["defined_by"]  # D4
    assert [lap_zone(same, n, 1)["loss_ms"] for n in (1, 2, 3)] == [-100, 0, -30]
    assert [lap_zone(other, n, 1)["loss_ms"] for n in (1, 2, 3)] == [60, 160, 130]
    assert other["reference"] == {"session_uid": "2", "lap_number": 7, "lap_time_ms": BASE_MS - 30}
    assert other["reference_zones"][0]["slowest_kph"] == 110


@pytest.mark.parametrize(
    ("reference", "code", "status"),
    [
        (LapRef("9", 1), "session_not_found", 404),
        (LapRef("1", 9), "lap_not_found", 404),
        (LapRef("1", 2), "reference_incomplete", 409),
        (LapRef("1", 3), "trace_unavailable", 409),
        (LapRef("2", 1), "different_circuits", 409),
    ],
)
def test_a_reference_that_cannot_be_used(
    paths: Paths, reference: LapRef, code: str, status: int
) -> None:
    write_drive(paths, "1", [Lap(1), Lap(2, timed=False), Lap(3, trace=False)])
    write_drive(paths, "2", [Lap(1)], track=91)
    with pytest.raises(CompareError) as exc:
        zones.drive_zones(paths, "1", reference)
    assert (exc.value.code, exc.value.status) == (code, status)


def test_an_unknown_drive_is_a_404(paths: Paths) -> None:
    with pytest.raises(CompareError) as exc:
        zones.drive_zones(paths, "9")
    assert (exc.value.code, exc.value.status) == ("session_not_found", 404)


# ---------------------------------------------------------------- the sentence

SPREAD = "The difference is spread over the zone, with no single clear cause."
EQUAL = "This zone was as good as on the reference lap."


@pytest.mark.parametrize(
    ("loss", "braking", "later", "slowest", "expected"),
    [
        # 1: below 0.03 s, whatever the speeds say
        (0, 0, 0, 0, EQUAL),
        (29, -9, -9, -9, EQUAL),
        (-29, 9, 9, 9, EQUAL),
        (30, 0, 0, 0, SPREAD),
        (-30, 0, 0, 0, SPREAD),
        # 2: both, each with its own direction
        (100, -3, 3, 0, "You were slower under braking, then faster on the way out."),
        (100, 3, -3, 0, "You were faster under braking, then slower on the way out."),
        (100, -5, -5, 0, "You were slower under braking, then slower on the way out."),
        (-100, 5, 5, 0, "You were faster under braking, then faster on the way out."),
        (-100, -5, 5, 0, "You were slower under braking, then faster on the way out."),
        # 2 isn't used when neither agrees
        (100, 5, 5, 0, SPREAD),
        (-100, -5, -5, 0, SPREAD),
        (100, 5, 5, -4, "Your slowest speed was 4 km/h lower."),
        # 3: one of them, if it agrees
        (100, -3, 2, 0, "You were slower under braking."),
        (100, -2.9, -3, 0, "You were slower on the way out."),
        (-100, 3, 0, 0, "You were faster under braking."),
        (-100, 0, 3, 0, "You were faster on the way out."),
        (100, 3, 0, 0, SPREAD),
        (-100, 0, -3, 0, SPREAD),
        # 4: the slowest speed, if it agrees
        (100, 0, 0, -6, "Your slowest speed was 6 km/h lower."),
        (-100, 0, 0, 4, "Your slowest speed was 4 km/h higher."),
        (100, 9, 0, -6, "Your slowest speed was 6 km/h lower."),
        (100, 0, 0, 6, SPREAD),
        (100, 0, 0, -3, SPREAD),
        # what isn't known isn't described
        (None, -9, -9, -9, None),
        (10, None, None, None, EQUAL),
        (100, None, -9, -9, None),
        (100, -9, None, -9, None),
        (100, 0, 0, None, None),
        (100, -9, 0, None, "You were slower under braking."),
    ],
)
def test_the_sentence(loss, braking, later, slowest, expected) -> None:
    assert zones.sentence(loss, braking, later, slowest) == expected


def test_the_sentence_uses_the_numbers_that_are_shown(paths: Paths) -> None:
    """98.6 and 93.4 km/h are shown as 99 and 93, so the difference is 6 and not 5."""
    write_drive(
        paths,
        "1",
        [
            Lap(1, slowest_kph=98.6, brake_at=(400, 1300)),
            Lap(2, (90, 0), slowest_kph=93.4, brake_at=(400, 1300), later={700: 298.6}),
        ],
    )
    result = zones.drive_zones(paths, "1")
    zone = lap_zone(result, 2, 1)
    assert (result["reference_zones"][0]["slowest_kph"], zone["slowest_kph"]) == (99, 93)
    assert zone["sentence"] == "Your slowest speed was 6 km/h lower."


def test_braking_is_compared_from_the_earlier_braking_point(paths: Paths) -> None:
    """Braking 20 m earlier, with 4 km/h less at every metre until the slowest point."""
    write_drive(paths, "1", [Lap(1), Lap(2, (90, 0), brake_at=(480, 1300), slowest_kph=96.0)])
    zone = lap_zone(zones.drive_zones(paths, "1"), 2, 1)
    # 101 of the 121 metres from 480 to 600 are 4 km/h slower: 3.4 on average. From the later
    # braking point it would be 4.
    assert zone["sentence"] == "You were slower under braking, then slower on the way out."


@pytest.mark.parametrize("early", [1, 2])
def test_unknown_braking_is_compared_from_where_the_search_starts(paths: Paths, early: int) -> None:
    """From metre 250, 20 km/h less at 100 of 351 metres is 5.7 on average."""
    at = {1: (500, 1300), 2: (500, 1300)} | {early: (200, 1300)}
    slower = {metre: 280.0 for metre in range(300, 400)}
    laps = [Lap(1, brake_at=at[1]), Lap(2, (90, 0), brake_at=at[2], later=slower)]
    write_drive(paths, "1", laps)
    zone = lap_zone(zones.drive_zones(paths, "1"), 2, 1)
    # From 500, the later braking point, there would be no difference at all.
    assert zone["sentence"] == "You were slower under braking."


# ---------------------------------------------------------------- the car type


def test_car_type_names() -> None:
    names = [catalog.car_type_name(formula) for formula in (0, 5, 8, None)]
    assert names == ["F1 2023", "Supercar", "Car type 8", None]


def test_every_session_has_its_car_type_name(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1)], formula=8)
    assert catalog.get_session(paths, "1")["car_type_name"] == "Car type 8"
    assert catalog.list_sessions(paths)[1][0]["car_type_name"] == "Car type 8"


def test_all_laps_are_read_by_metre(paths: Paths) -> None:
    write_drive(paths, "1", [Lap(1), Lap(4, (10, 0), gaps=[(20, 30)])])
    laps = catalog.get_lap_channels(paths, "1", ("time_ms", "brake"))
    assert list(laps) == [1, 4]
    assert set(laps[4]) == {"time_ms", "brake"}
    assert laps[4]["time_ms"][LENGTH] == BASE_MS + 10
    assert np.isnan(laps[4]["time_ms"][20:30]).all() and laps[4]["brake"][500] > 0.7
    assert list(catalog.get_lap_channels(paths, "1", ("brake",), lap_number=4)) == [4]
    assert catalog.get_lap_channels(paths, "9", ("brake",)) == {}


@pytest.mark.parametrize("lap_time_ms", [30_123, None])
def test_a_stored_lap_and_a_driven_one_give_the_same_numbers(
    paths: Paths, lap_time_ms: int | None
) -> None:
    """Feature 013, R8.8: bit for bit, also with a gap and without the last metres."""
    rng, samples = np.random.default_rng(7), TraceBuilder()
    for frame, metre in enumerate(np.cumsum(rng.uniform(0.3, 2.9, 1400))):
        if 700 < metre < 760 or metre > LENGTH - 3:
            continue
        samples.on_lap_data(frame, 3, float(metre), float(metre * 15.06), 0)
        samples.on_telemetry(frame, *rng.uniform(0, 1, 7).tolist())
    trace = samples.build(3, LENGTH, lap_time_ms)
    driven = catalog.channels_by_metre(trace["distance_m"], {n: trace[n] for n in zones.CHANNELS})

    write_drive(paths, "1", [Lap(1)])
    file = layout.session_dir(paths, "1") / layout.TRACES_FILE
    pq.write_table(pa.Table.from_pydict(merge("1", [(3, trace)]), schema.TRACE_SCHEMA), file)
    stored = catalog.get_lap_channels(paths, "1", zones.CHANNELS)[3]
    for name in zones.CHANNELS:
        assert driven[name].dtype == np.float32
        np.testing.assert_array_equal(driven[name], stored[name])
        assert np.isnan(driven[name][705:755]).all()
    assert (len(driven["time_ms"]) == LENGTH + 1) == (lap_time_ms is not None)

    longer = catalog.channels_by_metre([0, 2], {"brake": [None, 0.1]}, 5)["brake"]
    assert longer[2] == np.float32(0.1) and np.isnan(longer[[0, 1, 3, 4]]).all()


def test_a_metre_without_a_row_is_missing_and_moves_nothing(paths: Paths) -> None:
    """Real laps can lack the last metre or two before the line."""
    write_drive(paths, "1", [Lap(1)])
    file = layout.session_dir(paths, "1") / layout.TRACES_FILE
    rows = [r for r in pq.read_table(file).to_pylist() if r["distance_m"] != LENGTH - 1]
    pq.write_table(schema.table_from_rows(rows, schema.TRACE_SCHEMA), file)
    time = catalog.get_lap_channels(paths, "1", ("time_ms",))[1]["time_ms"]
    assert np.isnan(time[LENGTH - 1]) and time[LENGTH] == BASE_MS
