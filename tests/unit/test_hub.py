"""Feature 010 -- the library's live part: which state it says, what it sends, and what it does
when something fails. Without a network: packets and moments are given to it one by one."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import sys
import time
from pathlib import Path

import pytest

from rdc.capture.status import (
    GAME_ASSETTO_CORSA,
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    SessionStatus,
    write_status,
)
from rdc.config import Paths
from rdc.live import hub as module
from rdc.live.board import Board
from rdc.live.config import STATUS_FILE
from rdc.live.earlier import Earlier
from rdc.live.hub import Hub, to_json
from tests import live_packets as make
from tests.unit.test_catch_up import race, write

HERE = Earlier(engine_c=120.0, engine_from="5 drives here", stop_loss_s=22.0, stop_from="real F1")
NEVER = 1e9


class Rig:
    """A hub whose moments are given by the test."""

    def __init__(self, tmp_path: Path, earlier: Earlier = HERE) -> None:
        self.paths = Paths(tmp_path)
        self.paths.ensure()
        self.hub = Hub(self.paths, port=0, load_earlier=lambda *_: earlier)
        self.hub._sock = object()  # as if it had its port
        self.now = time.monotonic()
        self.recorder(STATE_LISTENING)
        self.service()

    def recorder(self, state: str | None, since: float = 100.0, uid: int | None = None) -> None:
        if state is None:
            self.paths.status_path.unlink()
        else:
            session = uid and SessionStatus(str(uid), 3, 10, 1, False)
            write_status(self.paths.status_path, RecorderStatus(
                state=state, since=time.time() - since, session=session or None))
        self.hub._look()

    def service(self, ago: float | None = 0.0) -> None:
        path = self.paths.data_dir / STATUS_FILE
        if ago is None:
            path.unlink()
        else:
            path.write_text(json.dumps({"updated_at": time.time() - ago}), encoding="utf-8")
        self.hub._look()

    def send(self, *packets: bytes) -> None:
        for packet in packets:
            self.now += 0.001
            self.hub._on_packet(packet, self.now)
        self.turn(0.0)

    def frame(self, t: float, uid: int = make.UID, lap: int = 1, **car) -> None:
        cars = {0: {"lap": lap, "metre": 50 * t, "clock_ms": round(1000 * t), **car}}
        self.send(make.session(t, uid=uid), make.lap_data(t, cars, uid=uid),
                  make.motion(t, {0: (t, 0.0)}, uid=uid), make.telemetry(t, uid=uid),
                  make.status(t, {0: (16, 1)}, uid=uid))

    def turn(self, after: float = 1.0) -> None:
        self.now += after
        self.hub._turn(self.now)

    def message(self, kind: str):
        _, message = self.hub._newest[kind]
        return json.loads(message.split(b"\ndata: ")[1])

    @property
    def state(self) -> tuple:
        message = self.message("state")
        return message["state"], message["problem"]

    def settle(self) -> None:
        """Until the drive so far and the earlier drives are read."""
        deadline = time.monotonic() + 20
        while self.hub._catch_up is not None or (
                self.hub._drive is not None and self.hub._drive.earlier is None):
            assert time.monotonic() < deadline
            time.sleep(0.01)
            self.turn(0.0)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# ---------------------------------------------------------------- the state


def test_without_a_recorder_and_then_without_a_drive(rig: Rig) -> None:
    rig.recorder(None)
    rig.turn()
    assert rig.state == ("no_recorder", None)
    rig.recorder(STATE_LISTENING)
    rig.turn()
    assert rig.state == ("waiting", None)
    assert rig.message("state")["silent_s"] is None


def test_a_drive_shows_by_itself_and_everything_comes_in_order(rig: Rig) -> None:
    rig.frame(0.1)
    assert rig.state == ("live", None)
    assert list(rig.hub._newest) == ["state", "drive", "race", "car", "laps", "log", "fast"]
    numbers = [seq for seq, _ in rig.hub._newest.values()]
    assert len(set(numbers)) == 7
    kind, seq = rig.hub._newest["fast"][1].split(b"\n")[:2]
    assert (kind, seq) == (b"event: fast", b"id: %d" % numbers[-1])
    assert rig.message("drive")["uid"] == str(make.UID)


def test_silence_is_told_every_second_and_ends_at_once(rig: Rig) -> None:
    rig.frame(0.1)
    rig.turn(1.9)
    assert rig.state == ("live", None)
    rig.turn(1.0)
    assert rig.state == ("silent", None)
    assert rig.message("state")["silent_s"] == pytest.approx(2.9, abs=0.1)
    rig.turn(1.0)
    assert rig.message("state")["silent_s"] == pytest.approx(3.9, abs=0.1)
    # A button in the game's pause menu isn't data.
    rig.send(make.event(0.1, "BUTN"))
    rig.turn(1.0)
    assert rig.state == ("silent", None)
    assert rig.message("fast")["t"] == 0.1
    rig.frame(0.2)
    assert rig.state == ("live", None)


def test_the_state_is_also_sent_while_waiting(rig: Rig) -> None:
    """So the server notices a page that is gone, and the page a library that is gone."""
    rig.turn()
    first = rig.hub._newest["state"][0]
    rig.turn(1.0)
    assert rig.hub._newest["state"][0] > first


@pytest.mark.parametrize("end", [make.event(0.2, "SEND"), b""])
def test_the_game_ends_the_drive(rig: Rig, end: bytes) -> None:
    rig.frame(0.1)
    rig.send(end or make.header(8, 0.2) + bytes(1020 - 29))
    assert rig.state == ("ended", None)
    assert rig.message("fast")["lap"] == 1  # the last values stay
    rig.send(make.event(0.0, "BUTN", uid=0))
    rig.turn(60.0)
    assert rig.state == ("ended", None)


def test_the_recorder_closes_during_a_drive(rig: Rig) -> None:
    rig.frame(0.1)
    rig.recorder(STATE_STOPPED)
    rig.turn(1.0)
    assert rig.state == ("live", None)
    rig.turn(1.5)
    assert rig.state == ("ended", "recorder")
    rig.recorder(STATE_LISTENING)  # opened again: that drive is still over
    rig.turn(1.0)
    assert rig.state == ("ended", "recorder")
    rig.frame(0.5)
    assert rig.state == ("live", None)


def test_the_live_service_is_gone(rig: Rig) -> None:
    rig.service(None)
    rig.turn()
    assert rig.state == ("waiting", "live_service")
    rig.service(4.0)
    rig.turn()
    assert rig.state == ("waiting", None)
    rig.frame(0.1)
    rig.service(6.0)  # ended by force: the file stays
    rig.turn(2.5)
    assert rig.state == ("silent", "live_service")


def test_a_recorder_that_has_just_started_may_still_wait_for_the_live_service(rig: Rig) -> None:
    rig.service(None)
    rig.recorder(STATE_LISTENING, since=3.0)
    rig.turn()
    assert rig.state == ("waiting", None)


def test_the_port_is_taken_and_then_free(tmp_path: Path) -> None:
    paths = Paths(tmp_path)
    paths.ensure()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        other.bind(("127.0.0.1", 0))
        port = other.getsockname()[1]
        hub = Hub(paths, port=port)
        hub._bind()
        hub._turn(1.0)
        state = json.loads(hub._newest["state"][1].split(b"\ndata: ")[1])
        assert (state["state"], state["problem"], state["port"]) == ("no_recorder", "port", port)
    hub._bind()
    assert hub._sock is not None
    hub._sock.close()


# ---------------------------------------------------------------- drives


def test_a_new_drive_takes_away_all_of_the_last_one(rig: Rig) -> None:
    rig.frame(0.1, lap=3)
    rig.settle()
    assert rig.message("fast")["lap"] == 3
    rig.frame(0.1, uid=8)
    assert rig.message("drive")["uid"] == "8"
    assert rig.message("fast")["lap"] == 1


def test_a_lone_packet_of_a_drive_that_never_comes_changes_nothing(rig: Rig) -> None:
    """The game sends such drives of two packets between two real ones."""
    rig.frame(0.1)
    drive = rig.hub._drive
    rig.send(make.event(0.0, "SSTA", uid=99), make.event(0.0, "SEND", uid=99))
    rig.frame(0.2)
    assert rig.hub._drive is drive
    assert rig.message("drive")["uid"] == str(make.UID)
    assert rig.state == ("live", None)


def test_what_isnt_a_packet_of_this_game(rig: Rig) -> None:
    good = make.session(0.1)
    rig.send(b"", b"x", good[:-1], good + b"x", make.header(99, 0.1))
    rig.turn()
    assert rig.state == ("waiting", None)
    rig.send(*[make.header(1, 0.1, format_=2024) + bytes(100)] * 10)
    rig.turn(0.1)
    assert rig.state == ("waiting", "unsupported")
    assert rig.hub._drive is None
    rig.frame(0.1)
    assert rig.state == ("live", None)


def test_what_earlier_drives_say_is_read_beside_and_told_again(rig: Rig) -> None:
    rig.frame(0.1)
    rig.settle()
    rig.turn(0.0)
    earlier = rig.message("drive")["earlier"]
    assert earlier == {"engine_c": 120.0, "engine_from": "5 drives here", "stop_loss_s": 22.0,
                       "stop_from": "real F1"}


def test_earlier_drives_that_cant_be_read(tmp_path: Path) -> None:
    rig = Rig(tmp_path)

    def fail(*_args) -> Earlier:
        raise OSError("no")

    rig.hub._load_earlier = fail
    rig.frame(0.1)
    rig.settle()
    rig.turn(module.FAILED_S + 1)
    rig.frame(0.2)
    assert rig.state == ("live", None)
    assert rig.message("drive")["earlier"]["engine_c"] is None


def test_on_a_new_circuit_the_usual_engine_temperature_is_the_one_of_this_drive(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, Earlier(stop_loss_s=20.0, stop_from="real F1"))
    for _, packet in race(1.1):
        rig.send(packet)
    rig.settle()
    rig.turn(0.1)
    e = rig.message("drive")["earlier"]
    assert (e["engine_c"], e["engine_from"], e["stop_loss_s"]) == (None, None, 20.0)

    rig.hub._drive.board.usual_engine_c = lambda: 117.0
    rig.hub._drive.board.lap_changes += 1
    rig.turn(0.1)
    e = rig.message("drive")["earlier"]
    assert (e["engine_c"], e["engine_from"], e["stop_loss_s"]) == (117.0, "this drive", 20.0)


# ---------------------------------------------------------------- the drive so far


def test_a_page_opened_on_the_way_gets_the_laps_before(rig: Rig) -> None:
    packets = list(race(3.4))
    at = next(i for i, (_, p) in enumerate(packets) if make.HEADER.unpack_from(p)[7] > 64)
    write(rig.paths, packets)
    rig.send(packets[at][1])
    for _, packet in packets[at + 1 : at + 40]:
        rig.send(packet)
    assert rig.state[0] == "live" and rig.hub._newest  # before the recording is read
    rig.send(make.event(0.0, "SSTA", uid=99))  # a drive that never comes doesn't stop it
    rig.settle()
    rig.turn(0.1)
    assert not rig.message("state")["reading"]
    assert rig.state == ("live", None)
    assert [lap["stop"] for lap in rig.message("laps")] == [False, False, True]
    before = len(rig.message("log"))
    for _, packet in packets[at + 40 :]:
        rig.send(packet)
    rig.turn(0.1)
    assert len(rig.message("log")) >= before
    assert rig.message("fast")["t"] == pytest.approx(3.4 * 20, abs=0.1)


@pytest.mark.parametrize("broken", [None, b"not a recording at all"])
def test_a_recording_that_cant_be_read(rig: Rig, broken: bytes | None, monkeypatch) -> None:
    monkeypatch.setattr("rdc.live.catch_up.WAIT_S", 0.0)
    if broken is not None:
        (rig.paths.raw_dir / f"2026-09-04T10-00-00_{make.UID}.f1raw").write_bytes(broken)
    for t in (50.0, 50.02, 50.04):
        rig.frame(t, lap=3)
    rig.settle()
    rig.frame(50.06, lap=3)
    rig.turn(0.1)
    assert rig.state == ("live", "incomplete")
    assert rig.message("fast")["t"] == 50.06


def test_a_hole_in_the_drive_is_filled_from_the_recording(rig: Rig) -> None:
    """The live service ended and started again: the recorder has what the page has missed."""
    packets = list(race(3.4))
    write(rig.paths, packets)
    for _, packet in packets:
        t = make.HEADER.unpack_from(packet)[7]
        if t < 2 or t > 64:
            rig.send(packet)
    rig.settle()
    rig.turn(0.1)
    assert [lap["stop"] for lap in rig.message("laps")] == [False, False, True]
    assert rig.state == ("live", None)


def test_opened_in_a_pause_the_drive_so_far_shows(rig: Rig, monkeypatch) -> None:
    packets = list(race(2.5))
    write(rig.paths, packets[:-200])  # the recorder still has the end
    rig.recorder(STATE_RECORDING, since=200.0, uid=make.UID)
    rig.hub._started_at = rig.now
    rig.turn(1.0)
    assert rig.hub._catch_up is None  # packets may still come
    rig.turn(1.5)
    assert rig.message("state")["reading"]
    rig.settle()
    rig.turn(0.1)
    assert rig.state == ("silent", None)
    assert rig.message("state")["silent_s"] == pytest.approx(200 - 150, abs=3)
    assert [lap["lap"] for lap in rig.message("laps")] == [1, 2]

    write(rig.paths, packets + list(race(2.7))[len(packets):])
    for _, packet in list(race(2.7))[len(packets):]:
        rig.send(packet)
    rig.turn(1.0)
    assert rig.state == ("live", None)
    # The end was still with the recorder, so the recording is read again.
    assert rig.message("state")["reading"] or rig.hub._catch_up_at > 0
    rig.settle()
    rig.turn(0.1)
    assert [lap["lap"] for lap in rig.message("laps")] == [1, 2]
    assert not rig.hub._drive.incomplete


# ---------------------------------------------------------------- Assetto Corsa (feature 012)


def ac_records(rig: Rig, state: str = STATE_RECORDING) -> None:
    """What the recorder writes while it records a drive in Assetto Corsa."""
    session = SessionStatus(
        "4611686018427387905", -1, 0, 2, False, game=GAME_ASSETTO_CORSA, circuit="mugello"
    )
    write_status(rig.paths.status_path, RecorderStatus(
        state=state, since=time.time() - 100,
        session=session if state == STATE_RECORDING else None))
    rig.hub._look()


def test_assetto_corsa_is_said_to_be_not_supported_yet(rig: Rig, monkeypatch) -> None:
    ac_records(rig)
    rig.turn()
    assert rig.state == ("waiting", "assetto_corsa")
    assert rig.message("state")["silent_s"] is None
    assert list(rig.hub._newest) == ["state"]
    # Its recording is none that this page reads, also not to fill in a drive so far.
    monkeypatch.setattr(module, "SoFar", lambda *_: pytest.fail("read the recording"))
    rig.hub._started_at = rig.now - 60
    rig.turn()
    assert rig.hub._catch_up is None
    ac_records(rig, STATE_LISTENING)  # the drive ended
    rig.turn()
    assert rig.state == ("waiting", None)


def test_also_in_the_place_of_an_older_f1_23_drive_which_comes_back(rig: Rig) -> None:
    rig.frame(0.1)
    rig.settle()
    ac_records(rig)
    rig.turn(1.0)
    assert rig.state == ("live", None)  # the last values of F1 23 are only a second old
    rig.turn(1.5)
    assert rig.state == ("waiting", "assetto_corsa")
    rig.send(make.event(0.1, "BUTN"))  # a button in the pause menu of F1 23 isn't data
    assert rig.state == ("waiting", "assetto_corsa")

    rig.frame(0.2)  # F1 23 sends again, before the recorder's status says so
    rig.turn(0.1)
    assert rig.state == ("live", None)
    assert rig.message("fast")["lap_ms"] == 200
    rig.recorder(STATE_RECORDING, uid=make.UID)
    rig.turn(3.0)
    assert rig.state == ("silent", None)


def test_f1_23_stays_live_while_both_games_are_driven(rig: Rig) -> None:
    ac_records(rig)
    rig.frame(0.1)
    for i in range(2, 30):
        rig.turn(0.5)
        rig.frame(i / 10)
        assert rig.state == ("live", None)


def test_an_ended_f1_23_drive_shows_again_when_assetto_corsa_ends(rig: Rig) -> None:
    rig.frame(0.1)
    rig.send(make.event(0.2, "SEND"))
    rig.settle()
    ac_records(rig)
    rig.turn(3.0)
    assert rig.state == ("waiting", "assetto_corsa")
    ac_records(rig, STATE_LISTENING)
    rig.turn(1.0)
    assert rig.state == ("ended", None)


@pytest.mark.parametrize("trouble", ["no live service", "no port"])
def test_it_says_so_also_without_what_only_f1_23_needs(rig: Rig, trouble: str) -> None:
    ac_records(rig)
    if trouble == "no port":
        rig.hub._sock = None
    else:
        rig.service(None)
    rig.turn()
    assert rig.state == ("waiting", "assetto_corsa")


# ---------------------------------------------------------------- errors


def test_an_error_in_the_board_is_logged_once_and_the_next_packet_goes_on(
    rig: Rig, monkeypatch, caplog
) -> None:
    rig.frame(0.1)
    rig.settle()

    def fail(self, payload: bytes, now: float) -> None:
        raise ZeroDivisionError

    with monkeypatch.context() as patch, caplog.at_level(logging.ERROR):
        patch.setattr(Board, "feed", fail)
        for i in range(5):
            rig.frame(0.2 + i / 10)
        rig.turn(0.1)
        assert rig.state == ("live", "error")
        assert rig.message("fast")["lap_ms"] == 600  # the rest of the page goes on
    assert len(caplog.records) == 5  # one for each of the 5 kinds of packets
    rig.hub._trouble.last_at = -NEVER
    rig.frame(0.9)
    rig.turn(0.1)
    assert rig.state == ("live", None)


def test_a_message_that_cant_be_made_leaves_the_others(rig: Rig, monkeypatch) -> None:
    def fail(*_args) -> None:
        raise KeyError("x")

    monkeypatch.setattr(module.messages, "race", fail)
    rig.frame(0.1)
    assert "race" not in rig.hub._newest and "fast" in rig.hub._newest


def test_a_number_that_isnt_one_is_not_known() -> None:
    assert to_json({"a": [1.5, float("nan")], "b": (float("inf"),)}) == b'{"a":[1.5,null],"b":[null]}'


# ---------------------------------------------------------------- pages


def test_a_page_that_reads_slowly_gets_the_newest_and_delays_nobody(rig: Rig) -> None:
    async def run() -> None:
        slow, quick = rig.hub.stream(), rig.hub.stream()
        rig.frame(0.1)
        for page in (slow, quick):
            assert await anext(page) == b"retry: 2000\n\n"
            assert (await anext(page)).count(b"event: ") == 7
        for i in range(100):
            rig.now += 0.1
            rig.frame(0.2 + i / 10)
            assert b"event: fast" in await anext(quick)
        late = await anext(slow)
        assert late.count(b"event: fast") == 1
        assert b'"t":10.1' in late
        waiting = asyncio.ensure_future(anext(slow))
        await asyncio.sleep(0.01)
        assert not waiting.done()  # nothing had queued up
        assert len(rig.hub._pages) == 2
        rig.hub.end_pages()
        for page in (waiting, asyncio.ensure_future(anext(quick))):
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(page, timeout=1)
        assert rig.hub._pages == ()

    asyncio.run(run())


def test_a_closed_page_is_forgotten(rig: Rig) -> None:
    async def run() -> None:
        page = rig.hub.stream()
        await anext(page)
        assert len(rig.hub._pages) == 1
        await page.aclose()
        assert rig.hub._pages == ()

    asyncio.run(run())


def test_the_thread_that_receives_isnt_kept_waiting(tmp_path: Path) -> None:
    before = sys.getswitchinterval()
    hub = Hub(Paths(tmp_path), port=0)
    hub.start()
    assert sys.getswitchinterval() == pytest.approx(module.SWITCH_S)
    hub.stop()
    assert sys.getswitchinterval() == before
