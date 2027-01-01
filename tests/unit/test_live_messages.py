"""The messages of the live page (feature 010, design 4.3)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from rdc.live import messages
from rdc.live.board import Board, Visit
from rdc.live.engine import REF_PAST, LiveEngine, ReferenceLap
from tests import live_packets as p
from tests.live_packets import LENGTH, TRIAL


class Live:
    def __init__(self, *packets: bytes) -> None:
        self.engine, self.board = LiveEngine(), Board()
        self.now = 0.0
        self.feed(*packets)

    def feed(self, *packets: bytes) -> Live:
        for payload in packets:
            self.now += 0.01
            self.engine.feed(payload, self.now)
            self.board.feed(payload, self.now)
        return self

    def all(self) -> dict:
        e, b = self.engine, self.board
        return {
            "drive": messages.drive(e, b, None), "fast": messages.fast(e, b, self.now),
            "car": messages.car(e, b), "race": messages.race(e, b, self.now),
            "laps": messages.laps(b), "log": messages.log(b),
        }


FIELDS = {
    "drive": "uid kind track length_m laps_total me cars shape earlier",
    "fast": "t lap lap_ms dist pos sector s1 s2 counts pit gap expect_ms cars",
    "car": "tyres tyre tyre_age battery mode used gained fuel_laps engine_c limiter damage "
           "wear_parts",
    "race": "cars ahead behind loss safety_car yellow_m yellow_parts weather forecast air_c "
            "track_c window game_rejoin sets cuts penalty_s reference",
}


def test_without_a_packet_everything_is_there_and_not_known() -> None:
    found = Live().all()
    for event, names in FIELDS.items():
        assert names.split() == [n for n in found[event] if n in names.split()]
    empty = (None, [], {})
    assert all(v in empty for v in found["fast"].values())
    known = {k: v for k, v in found["race"].items() if v not in empty}
    assert known == {"loss": {"s": None, "from": None, "stops": 0}}
    assert found["car"].pop("tyres") == [dict.fromkeys(("c", "psi", "wear", "brake_c"))] * 4
    assert all(v is None for v in found["car"].values())
    assert set(found["drive"].pop("earlier").values()) == {None}
    assert found["drive"].pop("game") == "f1_23"
    assert all(v in empty for v in found["drive"].values())
    assert found["laps"] == found["log"] == []


def test_every_moment_of_a_real_race_can_be_sent(fixture_path) -> None:
    """Whatever arrives, and in whatever order: no error, and nothing that isn't JSON."""
    from rdc.capture.rawlog import iter_records

    live, sent = Live(), 0
    for i, record in enumerate(iter_records(fixture_path)):
        live.feed(record.payload)
        if i % 50 == 0:
            json.dumps(live.all(), allow_nan=False)
            sent += 1
    assert sent > 50
    found = live.all()
    assert found["drive"]["kind"] == "race" and found["drive"]["laps_total"] == 5
    assert [lap["lap"] for lap in found["laps"]] == [1, 2, 3, 4, 5]
    assert [lap["counts"] for lap in found["laps"]] == [False, True, False, False, True]
    assert len(found["drive"]["cars"]) == len(found["race"]["cars"]) == len(found["fast"]["cars"])


# ---------------------------------------------------------------------------- drive


def test_drive_names_the_cars_and_the_kind() -> None:
    live = Live(p.session(1.0, laps=50, me=1),
                p.lap_data(1.0, {0: {"lap": 1, "metre": 5.0}, 1: {"lap": 1, "metre": 0.0}}, me=1),
                p.participants(1.0, {0: ("SMITH", 5)}, active=1, me=1))
    drive = messages.drive(live.engine, live.board, None)
    assert drive["uid"] == "7" and drive["kind"] == "race" and drive["me"] == 1
    assert drive["track"] == "Bahrain" and drive["length_m"] == LENGTH
    assert drive["cars"] == [{"name": "SMITH", "number": 5}, {"name": None, "number": None}]


@pytest.mark.parametrize(("type_", "kind"), [(1, "practice"), (5, "qualifying"), (13, "trial")])
def test_only_a_race_has_a_number_of_laps(type_: int, kind: str) -> None:
    live = Live(p.session(1.0, type_=type_, laps=1))
    drive = messages.drive(live.engine, live.board, None)
    assert (drive["kind"], drive["laps_total"]) == (kind, None)


def test_the_shape_of_an_earlier_drive_comes_first() -> None:
    live = Live(p.session(1.0))
    live.board.shape = [[1, 1]]
    earlier = SimpleNamespace(engine_c=121.0, engine_from="5 drives here", stop_loss_s=22.0,
                              stop_from="your race here", shape=[[0, 0]])
    drive = messages.drive(live.engine, live.board, earlier)
    assert drive["shape"] == [[0, 0]]
    assert drive["earlier"] == {"engine_c": 121.0, "engine_from": "5 drives here",
                                "stop_loss_s": 22.0, "stop_from": "your race here"}
    earlier.shape = None
    assert messages.drive(live.engine, live.board, earlier)["shape"] == [[1, 1]]


# ---------------------------------------------------------------------------- fast, car


def test_fast_has_the_drivers_lap() -> None:
    live = Live(p.session(9.0, type_=TRIAL), p.motion(9.0, {0: (10.04, -20.06)}))
    lap = {"lap": 2, "metre": 1234.56, "clock_ms": 23456, "s1": 65001, "sector": 1, "pos": 1}
    live.feed(p.lap_data(10.0, {0: lap}), p.telemetry(10.0))
    fast = messages.fast(live.engine, live.board, live.now)
    assert {k: fast[k] for k in ("t", "lap", "lap_ms", "dist", "pos", "sector", "s1", "s2")} == {
        "t": 10.0, "lap": 2, "lap_ms": 23456, "dist": 1234.6, "pos": 1, "sector": 1,
        "s1": 65001, "s2": None}
    assert fast["counts"] is True and fast["pit"] == 0 and fast["gap"] is None
    assert fast["cars"] == [[10.0, -20.1, None, 0]]


def test_after_the_flag_the_clock_isnt_that_of_the_last_lap() -> None:
    last = {"lap": 5, "metre": 4990.0, "clock_ms": 80000, "s1": 30000, "s2": 30000}
    live = Live(p.session(1.0), p.lap_data(1.0, {0: last}))
    assert messages.fast(live.engine, live.board, live.now)["lap_ms"] == 80000
    live.feed(p.lap_data(1.1, {0: {"lap": 5, "metre": 5.0, "clock_ms": 90, "total": 25005.0}}))
    fast = messages.fast(live.engine, live.board, live.now)
    assert fast["lap"] == 5 and fast["dist"] == 5.0
    for name in ("lap_ms", "sector", "s1", "s2", "counts", "gap", "expect_ms"):
        assert fast[name] is None, name


def test_before_the_line_the_distance_isnt_known() -> None:
    live = Live(p.session(1.0), p.lap_data(1.0, {0: {"lap": 1, "metre": -50.0}}))
    assert messages.fast(live.engine, live.board, live.now)["dist"] is None


def test_the_last_values_stay_in_silence() -> None:
    import numpy as np

    live = Live(p.session(1.0), p.status(1.0, {0: (16, 0)}))
    ref = ReferenceLap(REF_PAST, 50_000, np.arange(0, 5001) * 10.0, "lap 3 of 9 October")
    live.engine.past_reference = lambda *_: ref
    live.feed(p.lap_data(1.1, {0: {"lap": 2, "metre": 1000.0, "clock_ms": 10250}}),
              p.telemetry(1.1))
    now = messages.fast(live.engine, live.board, live.now)
    assert (now["gap"], now["expect_ms"]) == (0.25, 50_250)
    assert messages.fast(live.engine, live.board, live.now + 60) == now
    reference = messages.race(live.engine, live.board, live.now)["reference"]
    assert reference == {"lap_ms": 50_000, "from": "lap 3 of 9 October", "differs": []}


def test_car_has_the_values_of_the_packets_front_wheels_first() -> None:
    parts = (22, 0, 3, 47, 0, 15, 1, 0, 5, 6, 7, 8, 9, 10, 11, 12, 0, 0)
    live = Live(
        p.session(1.0), p.telemetry(1.0, engine=121),
        p.damage(1.0, wear=(1.0, 2.04, 3.0, 4.0), brakes=(0, 7, 0, 0), parts=parts),
        p.status(1.0, {0: (17, 4)}, battery=3e6, used=1e6, gained=(4e5, 2e5), fuel=-0.604,
                 limiter=1, mode=2),
        p.tyre_sets(1.0, 0, [(17, 5, 1, 21, 0)]),
    )
    car = messages.car(live.engine, live.board)
    assert [w["c"] for w in car["tyres"]] == [3, 4, 1, 2]
    assert [w["wear"] for w in car["tyres"]] == [3.0, 4.0, 1.0, 2.0]
    assert [w["psi"] for w in car["tyres"]] == [3.0, 4.0, 1.0, 2.0]
    assert [w["brake_c"] for w in car["tyres"]] == [30, 40, 10, 20]
    assert (car["tyre"], car["tyre_age"], car["tyre_laps"]) == (17, 4, 21)
    assert (car["battery"], car["used"], car["gained"], car["mode"]) == (75.0, 25.0, 15.0, 2)
    assert (car["fuel_laps"], car["engine_c"], car["limiter"]) == (-0.6, 121, True)
    assert car["damage"] == {
        "front_left_wing": 22, "front_right_wing": 0, "rear_wing": 3, "floor": 47, "diffuser": 0,
        "sidepod": 15, "gearbox": 5, "engine": 6, "brakes": 7}
    assert car["faults"] == ["drs"]
    assert car["wear_parts"] == {"mguh": 7, "es": 8, "ce": 9, "ice": 10, "mguk": 11, "tc": 12}


# ---------------------------------------------------------------------------- race


def test_race_has_every_car_and_the_two_next_to_the_driver() -> None:
    live = Live(p.session(0.0))
    for i in range(400):
        t = i * 0.05
        cars = {c: {"lap": 1, "metre": max(0.0, 60 * (t - late)), "pos": c + 1}
                for c, late in ((0, 0.0), (1, 1.5), (2, 4.0))}
        live.feed(p.lap_data(t, cars, me=1))
    live.feed(p.status(20.0, {0: (16, 3), 1: (17, 0), 2: (0, 0)}, me=1))
    race = messages.race(live.engine, live.board, live.now)
    assert (race["ahead"]["car"], race["ahead"]["gap"]) == (0, 1.5)
    assert (race["behind"]["car"], race["behind"]["gap"]) == (2, 2.5)
    assert race["behind"]["change"] is None and race["behind"]["line"][-1] == 2.5
    assert race["cars"][0] == {
        "pos": 1, "lap": 1, "last_ms": None, "best_ms": None, "pace_ms": None, "tyre": 16,
        "age": 3, "stops": 0, "penalty_s": 0, "out": False}
    assert race["cars"][2]["tyre"] is None and race["cars"][2]["age"] is None


def test_weather_and_its_forecast() -> None:
    samples = [(10, 0, 1, 5), (10, 5, 3, 33), (5, 0, 0, 0)]  # the last is of a qualifying
    live = Live(p.session(1.0, weather=1, forecast=samples, approx=1, window=(14, 18, 9)))
    race = messages.race(live.engine, live.board, live.now)
    assert (race["weather"], race["air_c"], race["track_c"]) == (1, 20, 30)
    assert race["forecast"] == [{"min": 0, "weather": 1, "rain_pct": 5},
                                {"min": 5, "weather": 3, "rain_pct": 33}]
    assert race["forecast_approx"] is True
    assert race["window"] == [14, 18] and race["game_rejoin"] == 9


@pytest.mark.parametrize(("zones", "parts"), [
    ([(0.0, 0), (0.5, 0)], []),
    ([(0.0, 0), (0.2, 3), (0.3, 3), (0.5, 1), (0.8, 3)], [[1000, 2500], [4000, 5000]]),
    ([(0.1, 0), (0.9, 3)], [[0, 500], [4500, 5000]]),  # the last one goes on after the line
    ([(0.1, 3), (0.5, 0), (0.9, 3)], [[0, 2500], [4500, 5000]]),
])
def test_yellow_parts_in_metres(zones: list, parts: list) -> None:
    live = Live(p.session(1.0, zones=zones))
    assert messages.race(live.engine, live.board, live.now)["yellow_parts"] == parts


def test_the_next_yellow_flag_ahead() -> None:
    live = Live(p.session(1.0, zones=[(0.0, 0), (0.5, 3), (0.6, 0)]),
                p.lap_data(1.0, {0: {"lap": 1, "metre": 2000.0}}))
    assert messages.race(live.engine, live.board, live.now)["yellow_m"] == 500


def test_equal_tyre_sets_are_one_choice() -> None:
    sets = [(16, 20, 1, 9, 0), (18, 0, 1, 40, 800), (16, 0, 1, 28, -350), (16, 0, 1, 28, -350),
            (17, 0, 0, 30, 100), (7, 0, 1, 30, 5000)]
    live = Live(p.session(1.0), p.tyre_sets(1.0, 3, sets), p.tyre_sets(1.0, 0, sets, fitted=0))
    found = messages.race(live.engine, live.board, live.now)["sets"]
    assert found == [
        {"key": "16|0|28", "type": 16, "wear": 0, "laps": 28, "faster_s": 0.35, "count": 2},
        {"key": "18|0|40", "type": 18, "wear": 0, "laps": 40, "faster_s": -0.8, "count": 1},
        {"key": "7|0|30", "type": 7, "wear": 0, "laps": 30, "faster_s": -5.0, "count": 1},
    ]


def test_time_lost_comes_from_this_race_after_three_stops() -> None:
    live = Live(p.session(1.0))
    earlier = SimpleNamespace(stop_loss_s=24.0, stop_from="your race here on 9 October")

    def stop(i: int, lost_ms: int) -> None:
        car = live.board.cars[i]
        car.times = {**dict.fromkeys(range(1, 6), 80000), 6: 80000 + lost_ms, 7: 80000}
        car.visits = [Visit(0.0, 6, 0, 16, 5, out=1.0, new_tyre=17)]

    def loss(earlier=None) -> dict:
        return messages.race(live.engine, live.board, live.now, earlier)["loss"]

    stop(1, 20000)
    stop(2, 21000)
    assert loss() == {"s": None, "from": None, "stops": 2}
    assert loss(earlier) == {"s": 24.0, "from": "your race here on 9 October", "stops": 2}
    stop(3, 40000)
    assert loss(earlier) == {"s": 21.0, "from": "3 stops in this race", "stops": 3}


def test_penalties_and_cutting_warnings_are_the_games() -> None:
    live = Live(p.session(1.0),
                p.lap_data(1.0, {0: {"lap": 3, "metre": 1.0, "penalty_s": 3, "cuts": 5}}))
    race = messages.race(live.engine, live.board, live.now)
    assert (race["penalty_s"], race["cuts"], race["cars"][0]["penalty_s"]) == (3, 5, 3)


# ---------------------------------------------------------------------------- laps, log


def test_a_lap_before_the_first_packet_has_only_what_is_known() -> None:
    live = Live(p.session(300.0), p.lap_data(300.0, {0: {"lap": 4, "metre": 900.0}}))
    times = [(90000, 30000, 30000, 30000), (80000, 26000, 27000, 27000),
             (81000, 26000, 27000, 28000), (0, 0, 0, 0)]
    live.feed(p.history(300.1, 0, times))
    laps = messages.laps(live.board)
    assert [lap["ms"] for lap in laps] == [90000, 80000, 81000]
    assert (laps[0]["counts"], laps[0]["why_not"]) == (False, "first_lap")  # always so
    assert laps[1] == {"lap": 2, "ms": 80000, "s1": 26000, "s2": 27000, "s3": 27000,
                       "counts": None, "why_not": None, "tyre": None, "age": None, "wear": None,
                       "pos": None, "stop": None}


def test_the_log_has_the_newest_60_newest_first() -> None:
    live = Live(p.session(0.0), p.lap_data(0.0, {0: {"lap": 1, "metre": 1.0}}))
    for i in range(70):
        live.feed(p.penalty(1.0 + i, 4, 0, i))
    log = messages.log(live.board)
    assert len(log) == 60 and [e["value"] for e in log[:2]] == [69, 68]
    assert log[0] == {"t": 70.0, "kind": "penalty", "a": 0, "b": None, "value": 69.0}
