"""Feature 010, D4 -- the drive so far is read from the recording, thinned out, and gives the
same as if every packet had been received."""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import zstandard

from f1dc.capture.rawlog import RawLogError, RawLogWriter
from f1dc.config import Paths
from f1dc.live import catch_up, messages
from f1dc.live.catch_up import SoFar, recordings
from f1dc.live.engine import LiveEngine
from f1dc.live.hub import Drive, _Trouble
from f1dc.wire.header import decode_header
from tests import live_packets as make

LAP_S, FPS = 20.0, 60
LAPS = 6
MEDIUM, INTER, SOFT = 17, 7, 16
Packets = list[tuple[float, bytes]]


class _Driver:
    def __init__(self, start_s: float, lap_s: float, stop_on: int | None = None) -> None:
        self.start_s, self.lap_s, self.stop_on = start_s, lap_s, stop_on

    def at(self, t: float) -> dict:
        total = max(0.0, t - self.start_s) / self.lap_s
        lap = int(total) + 1
        part = total % 1
        stop = self.stop_on
        in_pits = stop and ((lap == stop and part > 0.95) or (lap == stop + 1 and part < 0.1))
        clock = part * self.lap_s * 1000
        return {
            "lap": lap, "metre": part * make.LENGTH, "clock_ms": round(clock),
            "last_ms": round(self.lap_s * 1000) if lap > 1 else 0,
            "sector": int(part * 3), "s1": round(self.lap_s * 333) if part >= 1 / 3 else 0,
            "s2": round(self.lap_s * 333) if part >= 2 / 3 else 0,
            "pit": int(bool(in_pits)), "stops": int(bool(stop) and total >= stop + 0.02),
            "driver": 2 if stop == lap else 3 if stop and lap == stop + 1 and part < 0.12 else 4,
            "total": total * make.LENGTH,
        }

    def tyres(self, t: float) -> tuple[int, int]:
        total = max(0.0, t - self.start_s) / self.lap_s
        changed = self.stop_on and total >= self.stop_on + 0.03
        return (SOFT, int(total) - self.stop_on) if changed else (MEDIUM, int(total))


DRIVERS = [_Driver(0, LAP_S, stop_on=3), _Driver(-1.0, LAP_S * 1.01), _Driver(0.7, LAP_S * 0.99, 2)]


def race(laps: float = LAPS) -> Iterator[tuple[float, bytes]]:
    """As the game sends it: what is rare before the LapData of its frame."""
    first = DRIVERS[0].at(0)["lap"]
    for frame in range(1, round(laps * LAP_S * FPS)):
        t = frame / FPS
        cars = {i: d.at(t) for i, d in enumerate(DRIVERS)}
        for place, i in enumerate(sorted(cars, key=lambda i: -cars[i]["total"]), 1):
            cars[i]["pos"] = place
        me = cars[0]
        me["invalid"] = int(me["lap"] == 2 and me["metre"] > 2100)
        me["cuts"] = int(t > 1.1 * LAP_S)
        packets = []
        if frame % 30 == 1:
            out = 2 if 1.4 * LAP_S < t < 1.5 * LAP_S else 0
            packets.append(make.session(t, safety_car=out, laps=LAPS))
        if frame % 300 == 1:
            packets.append(make.participants(t, {i: (f"D{i}", i + 1) for i in cars}, 3))
        if frame % 6 == 0:
            worn = t / 10
            packets.append(make.damage(t, wear=(worn, worn, worn, worn)))
        if frame % 3 == 0:
            i = frame // 3 % 3
            ms = round(DRIVERS[i].lap_s * 1000)
            done = [(ms, 6000, 7000, ms - 13000)] * (cars[i]["lap"] - first)
            packets.append(make.history(t, i, done))
            packets.append(make.tyre_sets(t, 0, [(SOFT, 0, 1, 20, -300)]))
        if frame == round(1.7 * LAP_S * FPS):
            packets.append(make.event(t, "OVTK", bytes([1, 0])))
            packets.append(make.penalty(t, 4, 0, 3))
        packets += [
            make.lap_data(t, cars),
            make.motion(t, {i: (car["metre"], i * 2.0) for i, car in cars.items()}),
            make.telemetry(t, engine=110 + round(10 * me["metre"] / make.LENGTH) + me["lap"]),
            make.status(t, {i: d.tyres(t) for i, d in enumerate(DRIVERS)}, fuel=1.5),
        ]
        yield from ((100 + t, packet) for packet in packets)


@pytest.fixture(scope="module")
def packets() -> Packets:
    return list(race())


def write(paths: Paths, packets: Packets, second: int = 0, uid: int = make.UID) -> Path:
    paths.ensure()
    path = paths.raw_dir / f"2026-09-04T10-00-{second:02}_{uid}.f1raw"
    with RawLogWriter(path, 20777) as log:
        for at, payload in packets:
            log.write(payload, at)
    return path


def drive() -> Drive:
    return Drive(make.UID, LiveEngine(), _Trouble(), 0.0)


def reader(paths: Paths, state: Drive, until: int | None = None) -> SoFar:
    return SoFar(paths, make.UID, state, until, threading.Event())


def told(state: Drive, now: float) -> dict:
    engine, board = state.engine, state.board
    return {
        "drive": messages.drive(engine, board), "fast": messages.fast(engine, board, now),
        "car": messages.car(engine, board), "race": messages.race(engine, board, now),
        "laps": messages.laps(board), "log": messages.log(board),
        "engine": board.usual_engine_c(),
    }


def split(packets: Packets, t: float) -> tuple[int, int]:
    """The first packet of the first frame after ``t``, and the number of that frame."""
    for i, (_, payload) in enumerate(packets):
        h = decode_header(payload)
        if h.session_time > t:
            return i, h.overall_frame_identifier
    raise AssertionError


# ---------------------------------------------------------------- the same result


@pytest.fixture(scope="module")
def from_the_start(packets: Packets) -> dict:
    state = drive()
    at, _ = split(packets, 5.3 * LAP_S)
    for when, payload in packets[:at]:
        state.feed(payload, when)
    then = told(state, packets[at][0])
    for when, payload in packets[at:]:
        state.feed(payload, when)
    return {"then": then, "at the end": told(state, packets[-1][0])}


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(tmp_path)


def test_joined_on_the_way_it_says_what_a_page_open_from_the_start_says(
    paths, packets, from_the_start, monkeypatch
) -> None:
    # The last 2.4 laps are read whole; the safety car, the overtake and a stop are older.
    whole = sum(len(p) + 12 for _, p in packets[: split(packets, 5.3 * LAP_S)[0]])
    monkeypatch.setattr(catch_up, "LAST_LAPS_BYTES", whole * 2.4 / 5.3)
    at, until = split(packets, 5.3 * LAP_S)
    write(paths, packets[: at + 40])  # the recorder is always a little ahead
    state = drive()
    so_far = reader(paths, state, until)
    assert so_far.run() and so_far.reached
    assert so_far.packets == at

    # The shape is drawn from another lap, so it isn't the same to the decimetre.
    then = told(state, packets[at][0])
    before = copy.deepcopy(from_the_start)
    for one in (then, before["then"], before["at the end"]):
        assert len(one["drive"].pop("shape")) == make.LENGTH / 8
        # 3 minutes are more than those laps here, but not with laps of real length.
        for rival in filter(None, (one["race"]["ahead"], one["race"]["behind"])):
            rival["line"] = rival["line"][-15:]
    # The first live packets bring the newest values of the car.
    assert {k: v for k, v in then.items() if k != "car"} == {
        k: v for k, v in before["then"].items() if k != "car"}
    kinds = [entry["kind"] for entry in then["log"]]
    assert {"stop", "safety_car", "overtake", "penalty", "lap"} <= set(kinds)
    assert [lap["counts"] for lap in then["laps"]] == [False, False, False, False, True]

    for when, payload in packets[at:]:
        state.feed(payload, when)
    end = told(state, packets[-1][0])
    end["drive"].pop("shape")
    for rival in filter(None, (end["race"]["ahead"], end["race"]["behind"])):
        rival["line"] = rival["line"][-15:]
    assert end == before["at the end"]


def test_what_is_fed_keeps_the_order_of_the_recording(paths, packets, monkeypatch) -> None:
    """Something older after something newer would be taken for a flashback."""
    monkeypatch.setattr(catch_up, "LAST_LAPS_BYTES", 2_000_000)
    write(paths, packets)
    state = drive()
    order = {payload: i for i, (_, payload) in enumerate(packets)}
    fed: list[int] = []
    feed = state.board.feed
    monkeypatch.setattr(
        state.board, "feed", lambda p, now: (fed.append(order[p]), feed(p, now)))
    assert reader(paths, state).run()
    assert fed == sorted(fed) and len(set(fed)) == len(fed)
    assert len(fed) < len(packets) / 5  # and it is thinned out


def test_a_flashback_across_the_line_is_read_as_it_was_driven(paths) -> None:
    before = [p for p in race(2.2)]
    again = []
    for at, payload in race(3.0):
        t = decode_header(payload).session_time
        if t > 1.8 * LAP_S:  # back into lap 2, and the frames go on counting
            frame = decode_header(payload).overall_frame_identifier + 24 * FPS
            again.append((at + 20, payload[:23] + frame.to_bytes(4, "little") + payload[27:]))
    write(paths, before + again)
    state, all_of_it = drive(), drive()
    assert reader(paths, state).run()
    for at, payload in before + again:
        all_of_it.feed(payload, at)
    assert messages.laps(state.board) == messages.laps(all_of_it.board)
    assert messages.log(state.board) == messages.log(all_of_it.board)
    assert sum(entry["kind"] == "lap" for entry in messages.log(state.board)) == 2


# ---------------------------------------------------------------- the files


def test_the_parts_of_a_drive_are_read_oldest_first(paths, packets) -> None:
    third = len(packets) // 3
    first = write(paths, packets[:third], 1)
    write(paths, packets[third : 2 * third], 2)
    write(paths, packets[2 * third :], 3)
    write(paths, packets[:10], 4, uid=make.UID * 10)  # another drive
    # The first one was processed meanwhile, so it is compressed.
    first.with_name(first.name + ".zst").write_bytes(
        zstandard.ZstdCompressor(level=1).compress(first.read_bytes()))
    assert [p.name[17:19] for p in recordings(paths, make.UID)] == ["01", "02", "03"]
    first.unlink()

    state = drive()
    so_far = reader(paths, state)
    assert so_far.run()
    assert so_far.packets == len(packets)
    assert [lap["lap"] for lap in messages.laps(state.board)] == list(range(1, LAPS))


def test_it_waits_for_the_block_that_the_recorder_still_holds(
    paths, packets, monkeypatch
) -> None:
    monkeypatch.setattr(catch_up, "LOOK_AGAIN_S", 0.02)
    at, until = split(packets, 2.5 * LAP_S)
    log = RawLogWriter(paths.raw_dir / f"2026-09-04T10-00-00_{make.UID}.f1raw", 20777)
    log.open()
    state = drive()
    so_far = reader(paths, state, until)
    result: list[bool] = []
    thread = threading.Thread(target=lambda: result.append(so_far.run()))
    thread.start()
    try:
        for when, payload in packets[: at + 5]:  # blocks end in the middle of a packet
            log.write(payload, when)
        time.sleep(0.1)
        assert not so_far.reached
        log.flush()
        thread.join(timeout=20)
    finally:
        log.close()
    assert result == [True]
    assert so_far.packets == at


def test_a_recording_that_never_catches_up(paths, packets, monkeypatch) -> None:
    monkeypatch.setattr(catch_up, "LOOK_AGAIN_S", 0.01)
    monkeypatch.setattr(catch_up, "WAIT_S", 0.03)
    at, _ = split(packets, 2 * LAP_S)
    write(paths, packets[:at])
    so_far = reader(paths, drive(), until=round(2 * LAP_S * FPS) + 300)
    assert not so_far.run()
    assert so_far.missing_s(2 * LAP_S + 5) == pytest.approx(5, abs=0.1)


def test_without_a_recording_everything_is_missing(paths, monkeypatch) -> None:
    monkeypatch.setattr(catch_up, "WAIT_S", 0.0)
    paths.ensure()
    so_far = reader(paths, drive(), until=100)
    assert not so_far.run()
    assert so_far.missing_s(1.0) == float("inf")


def test_a_damaged_recording_says_so(paths, packets) -> None:
    path = write(paths, packets[:500])
    data = bytearray(path.read_bytes())
    data[16:20] = b"\xff\xff\xff\xff"
    path.write_bytes(data)
    with pytest.raises(RawLogError):
        reader(paths, drive()).run()


def test_the_recording_can_be_deleted_while_it_is_waited_for(paths, packets, monkeypatch) -> None:
    path = write(paths, packets[:500])
    so_far = reader(paths, drive(), until=1 << 30)
    thread = threading.Thread(target=so_far.run, daemon=True)
    thread.start()
    time.sleep(0.2)
    path.unlink()  # Windows refuses that for an open file
    so_far._stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_nothing_waits_for_a_slow_close(paths, packets, monkeypatch) -> None:
    """A virus scanner can hold each close of a new file. One per block made 28 s out of 4 s."""
    write(paths, packets)
    monkeypatch.setattr(catch_up, "READ_BYTES", 1 << 17)
    closed = []
    opened = Path.open

    class SlowToClose:
        def __init__(self, file) -> None:
            self.seek, self.read, self._file = file.seek, file.read, file

        def close(self) -> None:
            time.sleep(0.5)
            self._file.close()
            closed.append(self)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", lambda *a, **k: SlowToClose(opened(*a, **k)))
        parts = len(list(catch_up._blocks(next(paths.raw_dir.iterdir()), 0)))
        start = time.monotonic()
        assert parts > 20
        assert reader(paths, drive()).run()
        assert time.monotonic() - start < parts * 0.5 / 2
        until = time.monotonic() + 5
        while len(closed) < 2 * parts and time.monotonic() < until:
            time.sleep(0.05)
    assert len(closed) >= 2 * parts  # none stays open


def test_other_packets_are_left_out(paths, packets) -> None:
    foreign = [(at, b"\xe8\x07" + p[2:]) for at, p in packets[:200]]  # format 2024
    menu = [(100.0, make.event(0.0, "BUTN", uid=0))]
    write(paths, foreign + menu + [(100.0, b"short")] + packets[:2000])
    state = drive()
    assert reader(paths, state).run()
    assert state._trouble.count == 0
    assert state.board.session is not None


def test_real_bytes(fixture_path: Path, records, tmp_path: Path) -> None:
    """The committed part of a real race."""
    paths = Paths(tmp_path)
    paths.ensure()
    uid = decode_header(records[2000].payload).session_uid
    (paths.raw_dir / f"2026-09-04T11-04-12_{uid}.f1raw").write_bytes(fixture_path.read_bytes())
    read, fed = (Drive(uid, LiveEngine(), _Trouble(), 0.0) for _ in range(2))
    assert SoFar(paths, uid, read, None, threading.Event()).run()
    for record in records:
        if decode_header(record.payload).session_uid == uid:
            fed.feed(record.payload, record.timestamp)
    assert messages.laps(read.board) == messages.laps(fed.board)
    assert messages.laps(read.board)
