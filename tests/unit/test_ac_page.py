"""Feature 013, T6 -- the live page of Assetto Corsa: its messages, the drive so far, and which
game is shown. Every drive and circuit here is made up; real ones aren't in the repository."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.capture.rawlog import Record, iter_records
from rdc.capture.status import (
    GAME_ASSETTO_CORSA,
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    SessionStatus,
    write_status,
)
from rdc.games.ac_files import NOTHING, Circuit, Section
from rdc.live.ac import drive as module
from rdc.live.hub import Hub
from rdc.store import catalog
from rdc.wire.ac.graphics import STATUS_PAUSE
from rdc.wire.header import AC_FILE, AC_LAYOUT_UNKNOWN, decode_header
from tests.live_two_games import ac_copy, ac_state
from tests.unit.test_ac_engine import FUEL_ON, LAP_MS, LENGTH, RACE, Drive, ingest, records_of
from tests.unit.test_hub import Rig

KINDS = ["state", "drive", "race", "car", "laps", "coach", "fast"]
UID = 7001
RING = Circuit(
    ((0.0, 0.0), (300.0, 10.25), (150.0, 200.0), (1.0, 2.0)),
    (Section("First turn", 0.1, 0.2), Section("Over the line", 0.98, 0.01)),
)


class Page(Rig):
    """A hub that gets the records at their own time, with one turn after each."""

    def __init__(self, folder: Path, circuit: Circuit = RING) -> None:
        super().__init__(folder)
        self.hub = Hub(self.paths, port=0, load_circuit=lambda *_: circuit)
        self.hub._sock = object()
        self.hub._look()
        self.began = self.now

    def play(self, records: Iterable[Record]) -> Page:
        for record in records:
            self.now = max(self.now, self.began + record.timestamp)
            self.hub._on_packet(record.payload, self.now)
            self.hub._turn(self.now)
        return self

    def settle(self) -> None:
        """Until the drive so far and the files of the circuit are read, and the coach is ready."""
        deadline = time.monotonic() + 20
        while (ac := self.hub._ac).reading or (
            (drive := ac.drive) is not None
            and (drive.coach.working or (drive.circuit is not None and drive.files is None))
        ):
            assert time.monotonic() < deadline
            time.sleep(0.005)
            self.turn(0.0)
        self.turn(0.0)

    def all(self) -> dict:
        """Every message, as new as can be."""
        self.settle()
        self.hub._told.clear()
        self.hub._due = dict.fromkeys(self.hub._due, 0.0)
        self.turn(0.0)
        return {kind: self.message(kind) for kind in self.hub._newest if kind != "state"}

    def records(self, uid: int | None) -> None:
        """What the status file says: the drive of Assetto Corsa that is recorded."""
        session = uid and SessionStatus(str(uid), -1, 0, 1, False, game=GAME_ASSETTO_CORSA)
        write_status(self.paths.status_path, RecorderStatus(
            state=STATE_RECORDING, since=time.time() - 100, session=session or None))
        self.hub._look()


@pytest.fixture
def page(tmp_path: Path) -> Iterator[Page]:
    page = Page(tmp_path)
    yield page
    page.hub._ac.cancel()  # no thread goes on reading
    page.hub._drop_catch_up()


# ---------------------------------------------------------------- what is shown


def test_a_practice_shows_by_itself_with_every_value(page: Page) -> None:
    """R3.1 and R3.2. The numbers are those of the made-up drive, in its own places."""
    with Drive(page.paths, shows=FUEL_ON) as d:
        d.fuel_per_lap = 2.0
        d.game.set(
            tyre_temp_inner=[91.04, 92, 93, 94], tyre_temp_middle=[81, 82, 83, 84],
            tyre_temp_outer=[71, 72, 73, 74], tyre_core_temp=[61, 62, 63, 64],
            tyre_pressure=[26.14, 27, 28, 29], tyre_wear=[99.5, 99, 98, 97],
            car_damage=[0, 1.5, 0, 0, 2], brake=0.25, brake_bias=0.585, surface_grip=0.98,
            car_coordinates=[12.34, 5, -6.78],
        )
        d.drive(LAP_MS / 1000 + 4.5)
        page.play(records_of(d))
        found = page.all()
    assert list(page.hub._newest) == KINDS
    assert page.state == ("live", None)
    assert found["drive"] == {
        "uid": str(UID), "game": "assetto_corsa", "kind": "practice", "track": "Test circuit",
        "car": "Test car GT", "length_m": LENGTH, "laps_total": None,
        "shape": [[0, 0], [300, 10.2], [150, 200], [1, 2]], "shape_from": "game",
        "shape_closed": True,
        "corners": [{"name": "First turn", "from_m": 100, "to_m": 200},
                    {"name": "Over the line", "from_m": 980, "to_m": 10}],
        "addon": "missing",
    }
    fast = found["fast"]
    assert fast["t"] == pytest.approx(LAP_MS / 1000 + 4.5, abs=0.05)
    assert fast["lap_ms"] == pytest.approx(4500, abs=50)
    assert fast["dist"] == pytest.approx(300, abs=4)
    assert fast["expect_ms"] == pytest.approx(LAP_MS, abs=30)
    assert abs(fast["delta_ms"]) < 30
    for name in ("t", "lap_ms", "dist", "expect_ms", "delta_ms"):
        fast.pop(name)
    assert fast == {
        "lap": 2, "x": 12.3, "z": -6.8, "counts": True, "why_not": None, "pit": 0, "sector": 1,
        "sectors": [4000, None, None], "brake": 25, "pos": None, "paused": False,
    }
    car = found["car"]
    assert car["tyres"][0] == {
        "in_c": 91.0, "mid_c": 81.0, "out_c": 71.0, "core_c": 61.0, "psi": 26.1, "wear": 0.5}
    assert [t["wear"] for t in car["tyres"]] == [0.5, 1, 2, 3]
    assert car["fuel_laps"] == pytest.approx(car["fuel_l"] / 2, abs=0.05)
    assert {k: v for k, v in car.items() if k not in ("tyres", "fuel_l", "fuel_laps")} == {
        "tyre": "Test tyre (TT)", "tyre_age": 1, "fuel_spare": None, "fuel_off": False,
        "bias": 58.5, "damage": [0, 1.5, 0, 0, 2], "air_c": 26, "track_c": 34, "grip": 98}
    assert found["laps"] == [{
        "lap": 1, "ms": LAP_MS, "sectors": [4000, 5000, 6000], "counts": True, "why_not": None,
        "tyre": "Test tyre (TT)", "age": 0, "pos": None, "stop_s": None}]
    assert found["race"] == {
        "place": None, "place_at": None, "start_place": None, "finished": False,
        "reference": {"ms": LAP_MS, "from": "lap 1 of this drive",
                      "sectors": [4000, 5000, 6000],
                      "differs": found["race"]["reference"]["differs"]},
    }


def test_values_that_arent_there_are_none_and_never_0(page: Page) -> None:
    """R3.3: the first moments, without a car, a lap or a file."""
    with Drive(page.paths, shows={"tyre_pressure": [0.0] * 4, "position": 0}) as d:
        d.drive(0.1)
        state_and_copies = [r for r in records_of(d) if decode_header(r.payload).packet_id != AC_FILE]
        page.play(state_and_copies)
        found = page.all()
    assert found["drive"]["car"] == "rdc_test_car"
    assert [found["fast"][k] for k in ("x", "z", "brake", "delta_ms", "expect_ms", "pos")] == [None] * 6
    car = found["car"]
    assert car.pop("grip") == 100 and car.pop("tyre") == "Test tyre (TT)"
    assert car.pop("fuel_off") is True
    car.pop("tyre_age")
    assert set(car.values()) == {None}
    assert found["laps"] == [] and found["race"]["reference"] is None


def test_before_the_state_is_there_the_car_already_shows(page: Page) -> None:
    page.play([Record(0.1 * i, ac_copy(i)) for i in range(1, 20)])
    found = page.all()
    assert found["drive"]["track"] is None and found["drive"]["length_m"] is None
    assert (found["fast"]["lap"], found["fast"]["t"], found["fast"]["sectors"]) == (None,) * 3
    assert found["laps"] == []


def test_a_race_and_its_finish(page: Page) -> None:
    """After the finish the lap has no values, and the car goes on."""
    with Drive(page.paths, shows=RACE | {"number_of_laps": 2}) as d:
        d.drive(3)
        page.play(records_of(d))
        found = page.all()
        assert found["drive"]["kind"] == "race" and found["drive"]["laps_total"] == 2
        assert found["race"] | {"reference": None} == {
            "place": 7, "place_at": "line", "start_place": 7, "finished": False, "reference": None}
        assert (found["fast"]["pos"], found["fast"]["why_not"]) == (7, "first_lap")

        d.drive_lap()
        d.game.set(position=3)
        d.drive_lap()
        d.game.set(position=5, car_coordinates=[99, 0, 98])
        d.drive(4)
        page.play(records_of(d))
        found = page.all()
    assert page.state == ("live", None)
    assert found["race"]["finished"] is True and found["race"]["place"] == 3
    fast = found["fast"]
    for name in ("lap", "lap_ms", "dist", "delta_ms", "expect_ms", "counts", "why_not", "sector",
                 "sectors"):
        assert fast[name] is None, name
    assert (fast["x"], fast["z"], fast["pos"]) == (99, 98, 3)
    assert fast["t"] == pytest.approx(2 * LAP_MS / 1000 + 4, abs=0.1)  # the clock goes on
    assert found["car"]["tyres"][0]["psi"] == 35
    assert [lap["pos"] for lap in found["laps"]] == [7, 3]


def test_a_stop_is_told_when_it_is_over(page: Page) -> None:
    with Drive(page.paths, shows=RACE) as d:
        d.drive(LAP_MS / 1000 + 14)
        d.pit = (True, True)
        d.drive(3)  # over the line
        page.play(records_of(d))
        assert [lap["stop_s"] for lap in page.message("laps")] == [None, None]
        assert page.message("fast")["pit"] == 2
        d.pit = (False, True)
        d.drive(0.2)
        page.play(records_of(d)[-12:])
        assert [lap["stop_s"] for lap in page.message("laps")] == [None, 3]
        assert page.message("fast")["pit"] == 1


def test_the_laps_are_those_of_the_library(page: Page) -> None:
    """R3.9, also with a lap off the track, one through the pits and one with a hole."""
    with Drive(page.paths, shows=RACE | {"number_of_laps": 9}) as d:
        d.drive_lap()
        d.take_time(4000, 4500, 5000)
        d.drive_lap()
        d.game.set(tyres_out=4)
        d.drive(2)
        d.game.set(tyres_out=0)
        d.drive_lap()
        d.pit = (False, True)
        d.drive(1)
        d.pit = (False, False)
        d.drive_lap()
        d.drive(3)
        d.restart_recorder(3)
        d.drive_lap()
        d.restart_recorder(30)  # laps nobody saw
        d.drive_lap()
        d.drive(1)
        page.play(records_of(d))
        found = page.all()["laps"]
    ingest(page.paths)
    rows = catalog.get_laps(page.paths, str(UID))
    assert len(found) == len(rows) - 1 >= 6  # the last one wasn't finished
    for lap, row in zip(found, rows, strict=False):
        assert lap == {
            "lap": row["lap_number"], "ms": row["lap_time_ms"], "sectors": row["sectors_ms"],
            "counts": row["counts"], "why_not": row["exclusion_reason"],
            "tyre": row["tyre_visual_compound_name"], "age": row["tyre_age_laps"],
            "pos": row["car_position"],
            "stop_s": None if row["pit_box_ms"] is None else round(row["pit_box_ms"] / 1000, 1),
        }
    assert {lap["why_not"] for lap in found} >= {None, "first_lap", "off_track", "pit", "incomplete"}


# ---------------------------------------------------------------- the map


def test_without_a_line_the_map_comes_after_the_first_full_lap(tmp_path: Path) -> None:
    """R3.10."""
    page = Page(tmp_path, NOTHING)
    with Drive(page.paths) as d:
        for _ in range(round(1.1 * LAP_MS / 16)):
            share = d.game.graphics.normalized_position
            d.game.set(car_coordinates=[1000 * share, 0, 50 * share])
            d.drive(0.016)
        records = records_of(d)
        page.play(records[:900])
        found = page.all()["drive"]
        assert (found["shape"], found["shape_from"], found["shape_closed"]) == (None,) * 3
        assert found["corners"] is None
        page.play(records[900:])
    found = page.message("drive")
    assert found["shape_from"] == "lap" and found["shape_closed"] is False
    assert len(found["shape"]) == LENGTH / 8
    assert found["shape"][50] == pytest.approx([400, 20], abs=2)


def test_the_files_of_the_game_are_asked_once_and_delay_nobody(page: Page) -> None:
    asked, go = [], threading.Event()

    def slowly(*place: str) -> Circuit:
        asked.append(place)
        go.wait(20)
        return RING

    page.hub._ac._load_circuit = slowly
    with Drive(page.paths, layout="short") as d:
        d.drive(3)
        page.play(records_of(d))
    assert page.message("drive")["shape"] is None and page.state == ("live", None)
    go.set()
    page.settle()
    assert page.message("drive")["shape_from"] == "game"
    assert asked == [("rdc_test_circuit", "short")]


# ---------------------------------------------------------------- pause, silence, end


def test_a_pause(page: Page) -> None:
    with Drive(page.paths) as d:
        d.drive(5)
        played = len(records_of(d))
        page.play(records_of(d))
        assert page.message("fast")["paused"] is False
        d.pause(5)
        paused = records_of(d)[played:]
        page.play(paused[:1])
        page.turn(0.1)
        assert page.message("fast")["paused"] is True
        assert page.state == ("live", None)
        page.play(paused[1:])
        assert page.state == ("silent", None)
        assert page.message("state")["silent_s"] == pytest.approx(5, abs=0.2)
        page.turn(30)  # the game ends
        assert page.state == ("silent", None)
        assert page.message("fast")["lap_ms"] == pytest.approx(5000, abs=20)

        played = len(records_of(d))
        d.drive(0.1)
        page.began = page.now - d._clock_s
        page.play(records_of(d)[played:])
        assert page.state == ("live", None) and not page.message("fast")["paused"]
        assert not page.hub._ac.reading  # nothing is missing after a pause


def test_the_recorder_closes_and_opens_again(page: Page) -> None:
    with Drive(page.paths) as d:
        d.drive(2)
        page.play(records_of(d))
        page.recorder(STATE_STOPPED)
        page.turn(1.0)
        assert page.state == ("live", None)
        page.turn(1.5)
        assert page.state == ("ended", "recorder")
        page.recorder(STATE_LISTENING)
        page.turn(1.0)
        assert page.state == ("ended", "recorder")
        played = len(records_of(d))
        d.restart_recorder(3)
        d.drive(1)
        page.play(records_of(d)[played:])
        page.settle()
        assert page.state == ("live", None)
        assert page.message("drive")["uid"] == str(UID)
        assert page.message("fast")["t"] == pytest.approx(6, abs=0.1)


def test_a_new_drive_takes_away_all_of_the_last_one(page: Page) -> None:
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 2)
        page.play(records_of(d))
        assert page.message("laps")
    # Its state and files alone change nothing.
    with Drive(page.paths, uid="7002") as d:
        d.drive(0.1)
        records = records_of(d)
        page.began = page.now
        page.play(records[:5])
        assert page.message("drive")["uid"] == str(UID) and page.message("laps")
        page.play(records[5:])
    page.settle()
    assert page.message("drive")["uid"] == "7002"
    assert page.message("laps") == [] and page.message("fast")["lap"] == 1


def test_an_unknown_version_of_the_memory(page: Page) -> None:
    page.records(UID)
    with Drive(page.paths, memory_layout=AC_LAYOUT_UNKNOWN) as d:
        d.drive(3)
        page.play(records_of(d))
    assert page.state == ("waiting", "unsupported")
    assert list(page.hub._newest) == ["state"]
    page.turn(3)
    page.settle()
    assert page.state == ("waiting", None) and page.hub._shown is None


def test_what_cant_be_read_is_left_out(page: Page) -> None:
    good = ac_copy(1)
    newer = bytearray(good)
    newer[6] = 3  # a record that only a newer recorder writes
    records = [good[:20], good + b"x", good[:-1], bytes(newer), ac_copy(1, uid=0)]
    page.send(*records * 5)
    page.turn()
    assert page.state == ("waiting", None) and page.hub._trouble.count == 0


# ---------------------------------------------------------------- the drive so far


def long_drive(page: Page) -> tuple[list[Record], list[float]]:
    """A race with a pause, a stop and a recorder that was started again. And the moments when
    something happens."""
    marks = []
    with Drive(page.paths, shows=RACE | FUEL_ON) as d:
        d.fuel_per_lap = 1.5
        d.drive_lap()
        marks.append(d._clock_s)
        d.drive(4)
        d.pause(4)
        marks.append(d._clock_s - 2)
        d.take_time(4000, 4500, 5000)
        d.drive_lap()
        d.pit = (True, True)
        d.drive(3)
        d.pit = None
        marks.append(d._clock_s)
        d.drive(2)
        d.restart_recorder(2.5)
        marks.append(d._clock_s + 0.1)
        d.drive_lap()
        d.game.set(position=2)
        marks.append(d._clock_s + 1)
        d.drive_lap()
        d.drive(5)
        records, began = [], 0.0
        for log in d.logs:  # one clock for all
            d._log.flush()
            records += [Record(began + r.timestamp, r.payload) for r in iter_records(log)]
            began = records[-1].timestamp + 2.5
    return records, marks


def test_a_page_opened_at_any_moment_shows_the_same(tmp_path: Path) -> None:
    """R3.8: the same laps and values as a page that was open from the start."""
    first = Page(tmp_path)
    records, marks = long_drive(first)
    first.play(records)
    wanted = first.all()
    assert len(wanted["laps"]) == 4 and wanted["fast"]["lap"] == 5
    for opened in [*marks, 1.5, 30.0, records[-20].timestamp]:
        page = Page(tmp_path)
        at = next(i for i, r in enumerate(records) if r.timestamp >= opened)
        page.play(records[at : at + 15])
        assert page.hub._shown is not None  # the car shows before the rest is read
        assert page.message("state")["reading"], opened
        page.settle()
        assert not page.message("state")["reading"]
        page.play(records[at + 15 :])
        assert page.all() == wanted, opened
        assert page.state == ("live", None)


def test_opened_in_a_pause(page: Page) -> None:
    """Once per second a copy comes, and all are the same."""
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 3)
        d.pause(6)
        records = records_of(d)
        page.play(records[-1:])
        assert page.message("fast")["paused"] is True
        page.settle()
        assert [lap["lap"] for lap in page.message("laps")] == [1]
        # It wasn't driven since the pause began, however late the page was opened.
        assert page.state == ("silent", None)
        assert page.message("state")["silent_s"] == pytest.approx(6, abs=0.2)
        played = len(records)
        d.drive(1)
        page.play(records_of(d)[played:])
    page.settle()
    assert page.state == ("live", None)
    assert page.message("fast")["lap_ms"] == pytest.approx(4000, abs=50)


def test_opened_in_a_pause_without_live_records(page: Page) -> None:
    """The live service isn't there: then the recording is all there is."""
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 3)
        records = records_of(d)
        page.records(UID)
        page.service(None)
        page.hub._started_at = page.now
        page.turn(1.0)
        assert not page.hub._ac.reading  # records may still come
        page.turn(1.5)
        assert page.message("state")["reading"]
        page.settle()
        assert page.state == ("silent", "live_service")
        assert page.message("drive")["uid"] == str(UID)
        assert [lap["lap"] for lap in page.message("laps")] == [1]
        assert page.message("state")["silent_s"] > 1000  # the made-up day is long ago

        page.service()
        d.drive(2)
        page.play(records_of(d)[len(records):])  # goes on without a hole, and is read again
        assert page.hub._ac.reading
        page.settle()
    assert page.state == ("live", None)
    assert page.message("fast")["lap_ms"] == pytest.approx(5000, abs=50)


def test_the_recorder_saves_a_second_later(page: Page) -> None:
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 3)
        records = records_of(d)
        path = d.logs[0]
    whole = path.read_bytes()
    path.write_bytes(whole[: len(whole) // 2])
    page.play(records[-5:])
    time.sleep(0.2)
    page.turn(0)
    assert page.message("state")["reading"] and page.message("laps") == []
    path.write_bytes(whole)
    page.settle()
    assert len(page.message("laps")) == 1 and page.state == ("live", None)


@pytest.mark.parametrize("broken", [None, b"", b"not a recording at all", b"half"])
def test_what_is_missing_is_said(page: Page, broken: bytes | None, monkeypatch) -> None:
    monkeypatch.setattr(module, "WAIT_S", 0.0)
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 3)
        records = records_of(d)
        path = d.logs[0]
    if broken is None:
        path.unlink()
    elif broken == b"half":
        path.write_bytes(path.read_bytes()[:600_000])
    else:
        path.write_bytes(broken)
    page.play(records[-100:])
    page.settle()
    page.turn(0.1)
    assert page.state == ("live", "incomplete")
    assert page.message("fast")["lap_ms"] in (None, pytest.approx(3000, abs=50))


def test_if_the_first_copy_wasnt_saved_nothing_is_fed_twice(page: Page, monkeypatch) -> None:
    """The file goes on without it: then it can't show where to stop."""
    monkeypatch.setattr(module, "WAIT_S", 0.0)
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 - 1)
        seen = len(records_of(d))
        d.made_up.advance(0.016)
        d.drive(3)
        records = records_of(d)
    other = bytearray(records[seen].payload)
    other[40] ^= 1  # the page got a copy that the file doesn't have
    page.play([Record(records[seen].timestamp, bytes(other)), *records[seen + 1 :]])
    page.settle()
    assert page.state == ("live", "incomplete")
    assert [(lap["lap"], lap["ms"]) for lap in page.message("laps")] == [(1, LAP_MS)]
    assert page.hub._trouble.count == 0


def test_a_hole_is_filled_from_the_recording(page: Page) -> None:
    """The live service ended and was started again."""
    with Drive(page.paths) as d:
        d.drive(2 * LAP_MS / 1000 + 3)
        records = records_of(d)
    page.play(records[:200])
    page.settle()
    page.play(records[-100:])
    page.settle()
    assert [lap["counts"] for lap in page.message("laps")] == [True, True]
    assert page.state == ("live", None)


def test_from_the_start_nothing_is_read(page: Page, monkeypatch) -> None:
    monkeypatch.setattr(module, "_SoFar", lambda *_: pytest.fail("read the recording"))
    with Drive(page.paths) as d:
        d.drive(3)
        page.play(records_of(d))
    assert page.state == ("live", None)


def test_a_drive_that_ends_while_it_is_read(page: Page) -> None:
    with Drive(page.paths) as d:
        d.drive(LAP_MS / 1000 + 3)
        records = records_of(d)
    page.play(records[-5:])
    page.send(ac_state(8), ac_copy(1, uid=8))
    page.settle()
    assert page.message("drive")["uid"] == "8" and page.message("laps") == []


# ---------------------------------------------------------------- two games


def test_the_game_that_is_driven_is_shown_and_nothing_is_mixed(page: Page) -> None:
    """R2.11, by the rule of the wheel: it stays until 2 s without driving."""
    page.frame(0.1)
    assert page.message("drive")["game"] == "f1_23"
    pause = [ac_state(), *[ac_copy(1, STATUS_PAUSE)] * 3]
    page.send(*pause)
    page.turn(2.5)
    page.send(ac_copy(1, STATUS_PAUSE))
    assert page.state == ("silent", None) and page.message("drive")["game"] == "f1_23"

    for turn in range(2):
        page.send(ac_copy(2 + turn))
        assert page.message("drive")["game"] == "assetto_corsa"
        assert list(page.hub._newest) == KINDS  # no log of the other game
        assert "sectors" in page.message("fast") and "s1" not in page.message("fast")
        page.turn(1.0)
        page.frame(5 + turn)  # both are driven: the shown one stays
        assert page.message("drive")["game"] == "assetto_corsa"
        assert page.state == ("live", None)
        page.turn(1.9)
        page.frame(5.1 + turn)
        assert page.message("drive")["game"] == "f1_23"
        assert list(page.hub._newest) == ["state", "drive", "race", "car", "laps", "log", "fast"]
        assert "s1" in page.message("fast") and "sectors" not in page.message("fast")
        page.turn(2.5)


def test_a_pause_alone_shows_if_no_other_game_has_a_drive(page: Page) -> None:
    page.send(ac_state(), ac_copy(1, STATUS_PAUSE))
    assert page.message("drive")["game"] == "assetto_corsa"
    page.frame(0.1)  # F1 23 is driven
    page.turn(2.1)
    page.frame(0.2)
    assert page.message("drive")["game"] == "f1_23"


def test_the_state_of_a_drive_waits_for_its_first_copy(page: Page) -> None:
    page.send(ac_state())
    page.turn()
    assert page.state == ("waiting", None)
