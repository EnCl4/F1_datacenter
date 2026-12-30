"""The race around the driver (feature 010, design 5.2 and 5.3), on made-up races whose
answers are known, and on the reference race against what ingest makes of it."""

from __future__ import annotations

import struct
from itertools import pairwise

import pytest

from f1dc.capture.rawlog import iter_records
from f1dc.live.board import Board, Car, Visit, moment_of
from tests import live_packets as p
from tests.live_packets import LENGTH, QUALIFYING, TRIAL, times

ME, HIM = 0, 1


class Drive:
    """Cars at constant speeds. Lap 1 starts at ``t`` 0; ``late`` is the time to the first."""

    def __init__(self, laps_s: dict[int, float], late: dict[int, float] | None = None,
                 type_: int = p.RACE) -> None:
        self.board = Board()
        self.laps_s, self.late, self.type_ = laps_s, late or {}, type_
        self.extra: dict[int, dict] = {}
        self.board.feed(p.session(0.0, type_=type_), 0.0)

    def car(self, i: int, t: float) -> dict:
        done = max(0.0, t - self.late.get(i, 0.0)) / self.laps_s[i]
        lap = int(done + 1e-9)
        ms = round(self.laps_s[i] * 1000)
        return {
            "lap": lap + 1, "metre": max(0.0, done - lap) * LENGTH, "pos": i + 1,
            "clock_ms": round(max(0.0, done - lap) * ms), "last_ms": ms if lap else 0,
            **self.extra.get(i, {}),
        }

    def run(self, start: float, end: float) -> Board:
        for t in times(start, end):
            self.board.feed(p.lap_data(t, {i: self.car(i, t) for i in self.laps_s}), t)
        return self.board


# ---------------------------------------------------------------------------- gaps


def test_a_gap_is_the_time_since_the_car_in_front_was_here() -> None:
    board = Drive({0: 80.0, 1: 80.0, 2: 80.0}, late={0: 3.0, 2: 5.5}).run(0, 60)
    assert board.gap(1) == pytest.approx(3.0, abs=0.001)  # ahead is above 0
    assert board.gap(2) == pytest.approx(-2.5, abs=0.001)
    assert board.gap(ME) is None


def test_a_lapped_car_has_the_gap_to_the_lap_it_is_on() -> None:
    board = Drive({0: 80.0, 1: 100.0}).run(0, 240)  # 3 laps against 2.4
    assert board.gap(HIM) == pytest.approx(-48.0, abs=0.01)


def test_more_than_three_laps_back_isnt_known() -> None:
    board = Drive({0: 80.0, 1: 200.0}).run(0, 480)
    assert board.gap(HIM) is None


def test_no_gap_before_the_driver_is_where_the_other_car_started() -> None:
    drive = Drive({0: 80.0, 1: 80.0})
    drive.extra = {0: {"total": -30.0}, 1: {"total": -10.0}}
    assert drive.run(0, 5).gap(HIM) is None


def test_a_hole_in_the_data_is_not_filled() -> None:
    drive = Drive({0: 80.0, 1: 80.0}, late={0: 3.0})
    drive.run(0, 20)
    drive.run(24, 25)  # the car ahead passed the driver's place in the hole
    assert drive.board.gap(HIM) is None
    assert drive.run(25, 30).gap(HIM) == pytest.approx(3.0, abs=0.001)


@pytest.mark.parametrize("type_", [TRIAL, QUALIFYING, p.PRACTICE])
def test_only_a_race_has_gaps_and_neighbours(type_: int) -> None:
    board = Drive({0: 80.0, 1: 80.0}, late={0: 3.0}, type_=type_).run(0, 20)
    assert board.gap(HIM) is None and board.next_to_me(1) is None


def test_the_change_is_against_the_same_metre_one_lap_before() -> None:
    drive = Drive({0: 80.0, 1: 81.0, 2: 79.5}, late={0: 10.0, 2: 20.0})
    board = drive.run(0, 130)
    assert board.change(1) == pytest.approx(-1.0, abs=0.02)  # the driver catches car 1
    assert board.change(2) == pytest.approx(-0.5, abs=0.02)  # and car 2 the driver


def test_the_change_isnt_known_in_the_first_lap() -> None:
    assert Drive({0: 80.0, 1: 80.0}, late={0: 3.0}).run(0, 60).change(HIM) is None


@pytest.mark.parametrize("who", [ME, HIM])
def test_the_change_isnt_known_with_a_stop_in_between(who: int) -> None:
    drive = Drive({0: 80.0, 1: 80.0}, late={0: 3.0})
    drive.run(0, 100)
    drive.extra = {who: {"pit": 1}}
    drive.run(100, 110)
    drive.extra = {}
    assert drive.run(110, 130).change(HIM) is None
    assert drive.run(130, 195).change(HIM) == pytest.approx(0.0, abs=0.01)


def test_the_change_isnt_known_after_changing_places() -> None:
    board = Drive({0: 78.0, 1: 80.0}, late={0: 3.0}).run(0, 125)
    assert board.gap(HIM) < 0
    assert board.change(HIM) is None


def test_neighbours_are_the_next_cars_still_in_the_race() -> None:
    drive = Drive({0: 80.0, 1: 80.0, 2: 80.0})
    drive.extra = {0: {"pos": 2}, 1: {"pos": 1}, 2: {"pos": 3, "result": 7}}
    board = drive.run(0, 1)
    assert board.next_to_me(-1) == 1 and board.next_to_me(1) is None
    assert board.gap(2) is None and board.cars[2].out


def test_after_the_flag_the_gap_stays_the_one_at_the_line() -> None:
    drive = Drive({0: 80.0, 1: 80.0}, late={1: 2.0})
    drive.run(0, 80)
    line = {"result": 3, "lap": 1, "clock_ms": 0}
    for t in times(80.05, 95):
        cars = {}
        for i, crossed in ((0, 80.0), (1, 82.0)):
            car = drive.car(i, t)
            if t > crossed:
                metre = (t - crossed) * 60
                car |= line | {"metre": metre, "total": LENGTH + metre}
            cars[i] = car
        drive.board.feed(p.lap_data(t, cars), t)
    assert drive.board.gap(HIM) == pytest.approx(-2.0, abs=0.01)


def test_the_line_of_a_gap_has_a_value_every_3_seconds() -> None:
    board = Drive({0: 80.0, 1: 80.0}, late={0: 3.0}).run(0, 200)
    line = board.line(HIM)
    assert len(line) == 61 and line[-1] == pytest.approx(3.0, abs=0.01)


# ---------------------------------------------------------------------------- laps


def test_a_lap_time_is_there_at_the_line_and_the_games_list_replaces_it() -> None:
    board = Drive({0: 80.0, 1: 81.0}).run(0, 82)
    assert board.cars[ME].times == {1: 80000} and board.cars[HIM].times == {1: 81000}
    board.feed(p.history(82.1, HIM, [(81001, 27000, 27000, 27001), (0, 0, 0, 0)]), 82.1)
    assert board.cars[HIM].times == {1: 81001}


def test_pace_leaves_out_laps_with_a_stop_or_a_mistake() -> None:
    car = Car()
    assert car.pace_ms() is None
    car.times = {1: 60000, 2: 80000, 3: 84000, 4: 84001, 5: 81000}
    assert car.pace_ms() == round((80000 + 84000 + 81000) / 3)  # the last 4, lap 1 isn't one


def test_a_best_lap_outside_a_race_must_be_valid() -> None:
    board = Drive({0: 80.0}, type_=QUALIFYING).run(0, 1)
    board.feed(p.history(1.1, ME, [(79000, 1, 1, 1, False), (80000, 1, 1, 1)]), 1.1)
    assert board.cars[ME].best_ms(only_valid=True) == 80000
    assert board.cars[ME].best_ms(only_valid=False) == 79000


def test_the_lap_now_is_judged_by_the_rule_of_the_library() -> None:
    drive = Drive({0: 80.0}, type_=TRIAL)
    assert drive.run(0, 10).lap_now() == (True, None)
    drive.extra = {0: {"invalid": 1}}
    drive.run(10, 11)
    drive.extra = {}
    assert drive.run(11, 20).lap_now() == (False, "invalidated")
    assert drive.run(20, 81).lap_now() == (True, None)
    assert Drive({0: 80.0}).run(0, 10).lap_now() == (False, "first_lap")
    assert Board().lap_now() == (None, None)


def test_laps_are_those_of_the_library(fixture_path, ingested) -> None:
    """The same recording, live and after ingest (R7.3, R7.4)."""
    import pyarrow.parquet as pq

    from f1dc.store import layout
    from tests.conftest import REFERENCE_UID

    board = Board()
    for record in iter_records(fixture_path):
        board.feed(record.payload, record.timestamp)
    folder = layout.readable_session_dir(ingested, REFERENCE_UID)
    rows = pq.read_table(folder / layout.LAPS_FILE, partitioning=None).to_pylist()
    laps = board.laps()
    assert len(laps) == len(rows) == 5
    for lap, row in zip(laps, rows, strict=True):
        for name in ("lap_number", "lap_time_ms", "sector1_ms", "sector2_ms", "sector3_ms",
                     "counts", "exclusion_reason", "tyre_visual_compound", "tyre_age_laps"):
            assert getattr(lap, name) == row[name], (row["lap_number"], name)


# ---------------------------------------------------------------------------- stops


def stopped(new_tyres: bool = True, safety_car: bool = False, lap_in: int = 5,
            until: float = 480.0) -> Board:
    """The driver's laps are 80 s; the lap in and the lap out are 10 and 15 s longer."""
    drive = Drive({0: 80.0})
    board = drive.board
    enter = lap_in * 80.0 - 5
    board.feed(p.status(0.0, {ME: (16, 0)}), 0.0)
    drive.run(0, enter - 5)
    board.feed(p.status(enter - 5, {ME: (16, lap_in - 1)}), 0.0)
    if safety_car:
        board.feed(p.session(enter - 4, safety_car=2), 0.0)
    drive.extra = {0: {"pit": 1}}
    drive.run(enter, enter + 15)
    drive.extra = {0: {"stops": 1}}
    drive.run(enter + 15.05, enter + 17)
    board.feed(p.status(enter + 17, {ME: (16, 0 if new_tyres else lap_in)}), 0.0)
    drive.run(enter + 17.05, max(until, (lap_in + 1) * 80.0 + 1))
    laps = [(80000, 1, 1, 1)] * (lap_in - 1) + [(90000, 1, 1, 1), (95000, 1, 1, 1), (0, 0, 0, 0)]
    board.feed(p.history(board.t, ME, laps), 0.0)
    return board


def test_time_lost_is_lap_in_and_lap_out_against_normal_laps() -> None:
    board = stopped()
    [(car, visit, ms)] = board.stop_losses_ms()
    assert (car, visit.lap, visit.new_tyre, ms) == (ME, 5, 16, 25000)
    assert [(e.kind, e.a, e.value) for e in board.events if e.kind == "stop"] == [("stop", 0, 16)]


def test_the_same_tyres_are_a_penalty_not_a_stop() -> None:
    board = stopped(new_tyres=False)
    assert board.stop_losses_ms() == []
    assert not [e for e in board.events if e.kind == "stop"]


def test_time_lost_isnt_known_behind_a_safety_car() -> None:
    assert stopped(safety_car=True).stop_losses_ms() == []


def test_time_lost_needs_three_normal_laps_before() -> None:
    assert stopped(lap_in=4).stop_losses_ms() == []  # lap 1 isn't a normal lap
    assert len(stopped(lap_in=5).stop_losses_ms()) == 1


def test_laps_joined_on_the_way_are_no_measure() -> None:
    car = Car()
    car.whole_from = 3
    car.times = dict.fromkeys(range(1, 8), 80000)
    car.visits = [Visit(0.0, 5, 0, 16, 4, out=1.0, new_tyre=17)]
    assert car.stop_loss_ms(car.visits[0]) is None  # only laps 3 and 4 are known
    car.whole_from = 2
    assert car.stop_loss_ms(car.visits[0]) == 0


# ---------------------------------------------------------------------------- events


def test_events_that_matter_to_the_driver() -> None:
    drive = Drive({i: 80.0 for i in range(6)}, late={i: i * 1.0 for i in range(6)})
    board = drive.run(0, 5)
    for payload in (
        p.event(5.1, "OVTK", bytes([1, 2])),
        p.event(5.2, "OVTK", bytes([5, 4])),  # places 5 and 6: far from place 1
        p.event(5.3, "FTLP", struct.pack("<Bf", 3, 79.123)),
        p.penalty(5.4, 5, ME), p.penalty(5.5, 5, HIM),  # warnings: only the driver's
        p.penalty(5.6, 4, HIM, 3), p.penalty(5.7, 16, 2), p.event(5.8, "RTMT", bytes([2])),
        p.event(5.9, "SPTP", bytes(12)), p.event(6.0, "RCWN", bytes([1])),
    ):
        board.feed(payload, 0.0)
    assert [(e.kind, e.a, e.b, e.value) for e in board.events] == [
        ("overtake", 1, 2, None), ("fastest", 3, None, 79123), ("warning", 0, None, None),
        ("penalty", 1, None, 3.0), ("retired", 2, None, None), ("winner", 1, None, None),
    ]


def test_the_safety_car_is_an_event_when_it_comes_and_goes() -> None:
    board = Board()
    for t, state in ((1, 3), (2, 0), (3, 2), (4, 2), (5, 1), (6, 0)):  # 3 is the formation lap
        board.feed(p.session(float(t), safety_car=state), 0.0)
    assert [(e.t, e.value) for e in board.events] == [(3, 2), (5, 1), (6, 0)]


# ---------------------------------------------------------------------------- time goes back


def test_a_flashback_takes_back_what_is_newer() -> None:
    drive = Drive({0: 80.0, 1: 80.0}, late={0: 3.0})
    drive.run(0, 70)
    drive.board.feed(p.penalty(70.1, 5, ME), 0.0)
    drive.extra = {ME: {"pit": 1}}
    drive.run(75, 90)  # over the line, in the pits
    board = drive.board
    assert board.cars[ME].times and board.cars[ME].visits and board.events
    changes = board.lap_changes, board.log_changes
    drive.extra = {}
    drive.run(60, 60.2)
    assert not board.cars[ME].times and not board.cars[ME].visits and not board.events
    assert board.lap_changes > changes[0] and board.log_changes > changes[1]
    assert board.gap(HIM) == pytest.approx(3.0, abs=0.001)
    assert max(board.cars[HIM].trace.at) <= 60.2 + 1e-6


def test_a_flashback_into_the_pits_keeps_the_lap_in() -> None:
    board = stopped()
    board.feed(p.lap_data(401.0, {0: {"lap": 6, "metre": 60.0, "pit": 1}}), 0.0)
    [visit] = board.cars[ME].visits
    assert (visit.lap, visit.out, visit.new_tyre) == (5, None, None)


def test_a_lap_started_again_doesnt_leave_the_old_try() -> None:
    drive = Drive({0: 80.0}, type_=TRIAL)
    drive.run(0, 50)
    for t in times(50.05, 60):
        drive.board.feed(p.lap_data(t, {0: {"lap": 1, "metre": (t - 50) * 60}}), t)
    me = drive.board.cars[ME]
    assert me.distance == pytest.approx(600, abs=5)
    assert me.trace.metres[0] < 10 and me.trace.metres == sorted(me.trace.metres)


# ---------------------------------------------------------------------------- the rest


def test_another_drive_starts_empty_and_a_menu_changes_nothing() -> None:
    board = Drive({0: 80.0, 1: 80.0}).run(0, 90)
    board.feed(p.event(91.0, "SSTA", uid=0), 0.0)
    assert board.session_uid == p.UID and board.cars[ME].times
    board.feed(p.session(0.0, uid=8), 0.0)
    assert board.session_uid == 8 and board.count == 0 and not board.cars[ME].times


def test_packets_of_another_format_or_size_are_left_out() -> None:
    board = Board()
    good = p.session(1.0)
    for payload in (b"", good[:20], good[:-1], p.session(1.0, format_=2024)):
        board.feed(payload, 0.0)
    assert board.session is None and board.session_uid is None
    board.feed(good, 0.0)
    assert board.session is not None


def heated(laps: dict[int, int], until: float = 105) -> Drive:
    """Laps of 20 s with this highest temperature each; the first one never counts."""
    drive = Drive({0: 20.0})
    for i in range(int(until / 0.5)):
        t = i * 0.5
        drive.run(t, t + 0.5)
        lap = int(t / 20) + 1
        drive.board.feed(p.telemetry(t, engine=laps[lap] if i % 40 == 20 else 90), t)
        # The car beside it is hotter, and isn't the driver's.
        drive.board.feed(p.telemetry(t, 1, engine=140), t)
    return drive


def test_the_usual_engine_temperature_needs_three_laps_that_count() -> None:
    laps = {1: 130, 2: 112, 3: 118, 4: 110, 5: 125, 6: 99}
    assert heated(laps, 75).board.usual_engine_c() is None  # laps 2 and 3
    assert heated(laps, 85).board.usual_engine_c() == 112  # of 112, 118 and 110


def test_a_flashback_takes_back_the_heat_of_the_laps_after_it() -> None:
    drive = heated({1: 100, 2: 112, 3: 118, 4: 110, 5: 125, 6: 99}, 85)
    drive.run(45, 46)  # back into lap 3
    assert set(drive.board._hottest) <= {1, 2, 3}


def test_the_same_moments_are_looked_at_wherever_one_starts() -> None:
    """So a page that joins later says the same (design 5.1)."""
    ts = [i / 60 for i in range(600)]

    def looks(ts: list[float]) -> list[float]:
        return [t for a, t in pairwise(ts) if moment_of(a, 0.05) != moment_of(t, 0.05)]

    whole, later = looks(ts), looks(ts[301:])
    assert whole[-len(later):] == later
    assert len(whole) == pytest.approx(200, abs=1)


def test_names_stay_when_a_car_is_out() -> None:
    """The game then sends a smaller number of cars, as measured in real races."""
    board = Drive({0: 80.0, 1: 80.0, 2: 80.0}).run(0, 1)
    names = {0: ("A", 5), 1: ("", 6), 2: ("C", 7), 3: ("OLD", 8)}
    board.feed(p.participants(1.1, names, active=3), 0.0)
    before = dict(board.names)
    assert before == {0: ("A", 5), 1: ("Driver #6", 6), 2: ("C", 7)}
    changes = board.drive_changes
    board.feed(p.participants(1.2, names, active=2), 0.0)
    assert board.names == before and board.drive_changes == changes


def test_the_circuit_comes_from_the_first_full_lap() -> None:
    drive = Drive({0: 80.0}, type_=TRIAL)
    for t in times(0, 81):
        metre = drive.car(0, t)["metre"]
        drive.board.feed(p.motion(t, {0: (metre, -metre)}), t)
        drive.run(t, t)
        assert (drive.board.shape is None) == (t < 80)
    shape = drive.board.shape
    assert len(shape) == LENGTH / 8
    assert shape[100] == pytest.approx([800, -800], abs=0.2)


def test_a_lap_with_a_hole_or_through_the_pits_isnt_the_circuit() -> None:
    for extra in ({"pit": 1}, None):
        drive = Drive({0: 80.0}, type_=TRIAL)
        for t in times(0, 81):
            if 40 < t < 42:
                if extra is None:
                    continue
                drive.extra = {0: extra}
            else:
                drive.extra = {}
            drive.board.feed(p.motion(t, {0: (t, t)}), t)
            drive.run(t, t)
        assert drive.board.shape is None
