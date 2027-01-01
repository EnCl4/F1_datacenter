"""The memory reader with the stand-in game and the real recorder (spec 012, verification 2.1).

Whatever is lost here is lost for good, so the copies are compared byte for byte with what the
stand-in showed. All names, ports and folders are the tests' own.
"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import random
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path

import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.capture import memory
from rdc.capture.loss import CopyMeter
from rdc.capture.memory import GameRun, MemoryRecorder, MemorySource
from rdc.capture.rawlog import RawLogWriter, iter_records
from rdc.capture.recorder import Recorder, RecorderResult
from rdc.capture.status import read_status
from rdc.cli.main import main
from rdc.live.config import WheelConfig
from rdc.live.engine import LiveEngine
from rdc.live.service import LiveService
from rdc.live.switch import F1_FORMAT, GameSwitch
from rdc.wire.ac import CopyCodec, FileCodec, StateCodec
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_OFF, STATUS_PAUSE, STATUS_REPLAY
from rdc.wire.header import AC_COPY, AC_FILE, AC_FORMAT, AC_STATE, decode_header
from tests import live_packets as make
from tests.ac_game import AcGame, GameProcess, MadeUpDrive, play_recording, write_settings
from tests.ac_recorder import RecorderProcess, StandInSource, f1_packets, free_port
from tests.integration.test_live_service import FakeLink
from tests.live_two_games import MadeUpAc, check_rules, game_of

TEST_DRIVE = Path("C:/RDC-test-data/assetto-corsa/recordings")


def wait_until(predicate: Callable[[], object], timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class Recording:
    """A file that the recorder wrote, read with the parsers."""

    def __init__(self, path: Path) -> None:
        self.path = path
        records = list(iter_records(path))
        self.headers = [decode_header(r.payload) for r in records]
        self.bodies = [r.payload[29:] for r in records]
        self.kinds = [h.packet_id for h in self.headers]
        (self.number,) = {h.session_uid for h in self.headers}
        of = lambda kind: [r for r, k in zip(records, self.kinds, strict=True) if k == kind]  # noqa: E731
        self.times = [r.timestamp for r in of(AC_COPY)]
        self.copy_numbers = [decode_header(r.payload).frame_identifier for r in of(AC_COPY)]
        self.seconds = [decode_header(r.payload).session_time for r in of(AC_COPY)]
        if self.headers[0].packet_version:
            self.copies = [CopyCodec.decode(r.payload) for r in of(AC_COPY)]
            self.states = [StateCodec.decode(r.payload) for r in of(AC_STATE)]
        self.files = dict(FileCodec.decode(r.payload) for r in of(AC_FILE))

    @property
    def laps(self) -> list[int]:
        return [c.graphics.completed_laps for c in self.copies]


class Bench:
    """A stand-in game in this process, a recorder, and their folders."""

    def __init__(self, tmp_path: Path, prefix: str) -> None:
        self.folder = tmp_path
        self.prefix = prefix
        self.raw = tmp_path / "raw"
        self.game_folder = tmp_path / "game"
        self.documents = tmp_path / "documents"
        self.source = StandInSource(prefix, os.getpid(), self.documents, self.game_folder)
        self.port = free_port()
        self.game: AcGame | None = None
        self.drive: MadeUpDrive | None = None
        self.shown: tuple[set[bytes], set[bytes]] = (set(), set())
        self.recorder: Recorder | None = None
        self._thread: threading.Thread | None = None
        self._driver: threading.Thread | None = None
        self._halt = threading.Event()
        self.lock = threading.Lock()

    # the game

    def open_game(self, *, status: int = STATUS_LIVE, **drive) -> MadeUpDrive:
        self.game = AcGame(self.prefix)
        game, write = self.game, self.game.write

        def remembered(**areas) -> None:
            write(**areas)
            self.shown[0].add(bytes(game.physics))
            self.shown[1].add(bytes(game.graphics))

        game.write = remembered
        self.drive = MadeUpDrive(game, **drive)
        if status != STATUS_LIVE:
            game.set(status=status)
        return self.drive

    def go(self) -> None:
        """Let the game drive on by itself, 320 times per second."""

        def run() -> None:
            last = time.perf_counter()
            while not self._halt.wait(0):
                time.sleep(1 / 320)
                now = time.perf_counter()
                with self.lock:
                    self.drive.advance(now - last)
                last = now

        self._driver = threading.Thread(target=run, daemon=True)
        self._driver.start()

    def do(self, action: Callable[[], object]) -> None:
        with self.lock:
            action()

    def set(self, **fields) -> None:
        self.do(lambda: self.game.set(**fields))

    def close_game(self) -> None:
        if self._driver is not None:
            self._halt.set()
            self._driver.join(5)
            self._driver = None
            self._halt = threading.Event()
        if self.game is not None:
            self.game.close()
            self.game = None

    # the recorder

    def open_recorder(self, *, forward_port: int = 0) -> Recorder:
        self.recorder = Recorder(
            self.raw,
            self.folder / "status.json",
            port=self.port,
            host="127.0.0.1",
            forward_port=forward_port,
            memory=self.source,
        )
        self._thread = threading.Thread(target=self.recorder.run, daemon=True)
        self._thread.start()
        assert wait_until(lambda: self.recorder._sock is not None)
        return self.recorder

    @property
    def reader(self) -> MemoryRecorder:
        return self.recorder.memory

    @property
    def session(self):
        return self.recorder.snapshot().session

    def copied(self, more: int = 20) -> None:
        """Wait for some more copies."""
        goal = self.reader.total_copies + more
        assert wait_until(lambda: self.reader.total_copies >= goal), self.reader.message

    def close_recorder(self) -> None:
        if self._thread is not None:
            self.recorder.stop()
            self._thread.join(20)
            assert not self._thread.is_alive()
            self._thread = None

    def recordings(self) -> list[Recording]:
        """Of Assetto Corsa, in the order in which they began. Closes the recorder."""
        self.close_recorder()
        paths = sorted(self.raw.glob("*.f1raw"), key=lambda p: p.stat().st_ctime_ns)
        return [Recording(p) for p in paths if next(iter_records(p)).payload[:2] == b"\1\0"]


@pytest.fixture
def bench(tmp_path: Path, request, monkeypatch) -> Iterator[Bench]:
    monkeypatch.setattr(memory, "LOOK_EVERY_S", 0.1)
    bench = Bench(tmp_path, f"rdc_test_{os.getpid()}_{abs(hash(request.node.name))}")
    yield bench
    bench.close_recorder()
    bench.close_game()


# ---------------------------------------------------------------- what is saved


def test_every_copy_is_what_the_game_showed_at_one_moment(bench: Bench) -> None:
    """R1.5, Q1 to Q3."""
    bench.open_game(sectors_ms=(1000, 1000))
    bench.go()
    bench.open_recorder()
    bench.copied(300)
    (drive,) = bench.recordings()

    assert drive.kinds[:5] == [AC_STATE] + [AC_FILE] * 4
    assert set(drive.kinds[5:]) == {AC_COPY}
    for physics, graphics in drive.copies:
        assert bytes(physics) in bench.shown[0]
        assert bytes(graphics) in bench.shown[1]
        assert physics.packet_id - graphics.packet_id in (0, 1), "two moments in one copy"
    assert bytes(drive.states[0]) == bytes(bench.game.static)

    assert drive.copy_numbers[0] == 1 and drive.times[0] == 0
    meter = CopyMeter()
    for number in drive.copy_numbers:
        meter.observe(number)
    assert meter.frames_lost == bench.reader.skipped
    length = drive.times[-1]
    assert drive.copy_numbers[-1] == pytest.approx(length / 0.016 + 1, abs=1.5)
    assert drive.seconds[-1] == pytest.approx(length, abs=0.03)
    assert len(drive.copies) / length >= 60
    assert max(b - a for a, b in pairwise(drive.times)) <= 0.1
    assert drive.path.stat().st_size / length * 3600 <= 0.25e9

    head = drive.headers[-1]
    assert head.dispatch_key == (1, AC_COPY, 1)
    assert (head.game_major_version, head.game_minor_version) == (1, 7)
    assert 0 < head.session_uid < 2**63
    assert drive.path.stem.endswith(f"_{head.session_uid}")


def test_the_settings_are_saved_as_they_were_at_the_start(bench: Bench) -> None:
    """R1.6 and R1.7."""
    folder = bench.documents / "Assetto Corsa"
    write_settings(folder, car="a_car", track="a_track", layout="short", abs=1)
    ui_car = bench.game_folder / "content/cars/a_car/ui/ui_car.json"
    ui_track = bench.game_folder / "content/tracks/a_track/ui/short/ui_track.json"
    for path in (ui_car, ui_track):
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{"name": "\xe9 ' + path.name.encode() + b'"}\r\n')
    race, assists = folder / "cfg/race.ini", folder / "cfg/assists.ini"
    paths = {"cfg/race.ini": race, "cfg/assists.ini": assists}
    paths |= {"ui_car.json": ui_car, "ui_track.json": ui_track}
    before = {name: path.read_bytes() for name, path in paths.items()}
    times = [path.stat().st_mtime_ns for path in paths.values()]

    bench.open_game(car="a_car", track="a_track", layout="short")
    bench.set(completed_laps=1)
    bench.go()
    bench.open_recorder()
    bench.copied()
    assert times == [path.stat().st_mtime_ns for path in paths.values()]
    race.write_bytes(b"changed")
    assists.unlink()
    bench.copied()
    bench.do(bench.drive.restart)
    bench.copied()

    first, second = bench.recordings()
    assert first.files == before
    assert second.files == before | {"cfg/race.ini": b"changed", "cfg/assists.ini": b""}
    assert race.read_bytes() == b"changed"


def test_files_that_are_missing_or_too_large_are_saved_empty(bench: Bench) -> None:
    folder = bench.documents / "Assetto Corsa/cfg"
    folder.mkdir(parents=True)
    (folder / "race.ini").write_bytes(b"x" * 70_000)  # more than a record can hold
    (folder / "assists.ini").write_bytes(b"x" * 65_000)
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied()
    (drive,) = bench.recordings()
    sizes = {name: len(content) for name, content in drive.files.items()}
    assert sizes == {
        "cfg/race.ini": 0,
        "cfg/assists.ini": 65_000,
        "ui_car.json": 0,
        "ui_track.json": 0,
    }


def test_slow_settings_delay_no_copy(bench: Bench, monkeypatch) -> None:
    """The writing thread reads them, and the copies wait in the queue."""
    files = bench.source.files

    def slow(*args) -> dict[str, bytes]:
        time.sleep(1)
        return files(*args)

    monkeypatch.setattr(bench.source, "files", slow)
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied(100)
    (drive,) = bench.recordings()
    assert drive.kinds[:5] == [AC_STATE] + [AC_FILE] * 4
    assert drive.copy_numbers[0] == 1
    assert max(b - a for a, b in pairwise(drive.times)) <= 0.1


def test_the_memory_is_opened_for_reading_only(bench: Bench) -> None:
    """R1.7: a write through the recorder's own view ends the process that tries it."""
    code = (
        "import ctypes, os, sys\n"
        "from pathlib import Path\n"
        "from tests.ac_recorder import StandInSource\n"
        "source = StandInSource(sys.argv[1], int(sys.argv[2]), Path('none'))\n"
        "assert source.attach() and source.static() and source.copy()\n"
        "print('read', flush=True)\n"
        "ctypes.memset(source._views[sys.argv[3]], 1, 4)\n"
        "print('written', flush=True)\n"
    )
    bench.open_game()
    root = Path(__file__).parents[2]
    env = os.environ | {"PYTHONPATH": os.pathsep.join([str(root / "src"), str(root)])}
    shown = bytes(bench.game.physics)
    for area in ("physics", "graphics", "static"):
        command = [sys.executable, "-c", code, bench.prefix, str(os.getpid()), area]
        done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
        assert done.stdout.split() == ["read"], done.stderr
        assert "access violation writing" in done.stderr
    bench.source.attach()
    assert bench.source.copy()[0] == shown


def test_nothing_is_created_without_a_game(bench: Bench) -> None:
    """R1.3 and "never created": looking for the areas doesn't make them."""
    assert bench.source.attach() is None
    with AcGame(bench.prefix):  # refuses an area that exists
        assert bench.source.attach() is not None
        bench.source.pid = 0  # the areas are there, but the program isn't: another game
        assert bench.source.attach() is None
        assert bench.source._views == {}


def test_the_recorder_finds_the_program_by_name(bench: Bench) -> None:
    with GameProcess(bench.prefix) as game:
        name = Path(sys.base_prefix, "python.exe").name
        run = MemorySource(prefix=bench.prefix, program=name.upper(), pid=game.pid).attach()
        assert run.pid == game.pid and (run.folder / name).exists()
        assert MemorySource(prefix=bench.prefix, program="rdc-no-such.exe").attach() is None
        again = MemorySource(prefix=bench.prefix, program=name, pid=game.pid).attach()
        assert again.started == run.started


def test_the_record_command_looks_for_the_real_game(tmp_path: Path, monkeypatch) -> None:
    """R1.1: without a choice by the driver. Nothing is opened here."""
    made = []
    monkeypatch.setattr(Recorder, "run", lambda self: made.append(self) or RecorderResult())
    monkeypatch.setattr("signal.signal", lambda *_: None)
    assert main(["record", "--data-dir", str(tmp_path), "--port", str(free_port())]) == 0
    source = made[0].memory.source
    assert (source.prefix, source.program, source.pid) == ("acpmf", "acs.exe", None)
    assert made[0].memory.state_path == tmp_path / "recorder-ac.json"


# ---------------------------------------------------------------- when a drive begins and ends


@pytest.mark.parametrize("game_first", [True, False])
def test_both_games_in_any_order(bench: Bench, game_first: bool) -> None:
    """R1.1, R1.3 and the status of both."""
    if game_first:
        bench.open_game(car="a_car", track="a_track", layout="short")
        bench.go()
        bench.open_recorder()
    else:
        bench.open_recorder()
        time.sleep(0.3)
        assert bench.recorder.snapshot().state == "listening"
        bench.open_game(car="a_car", track="a_track", layout="short")
        bench.go()
    bench.copied()
    status = bench.recorder.snapshot()
    assert status.state == "recording" and status.message is None
    assert status.sessions_recorded == 1 and status.packets > 0 and status.bytes > 0
    session = status.session
    assert (session.game, session.circuit, session.car) == (
        "assetto_corsa",
        "a_track/short",
        "a_car",
    )
    assert (session.track_id, session.session_type) == (-1, 0)
    assert (session.current_lap, session.started_late) == (1, False)
    bench.set(completed_laps=4)
    assert wait_until(lambda: bench.session.current_lap == 5)

    packets = f1_packets()[:3000]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for i, packet in enumerate(packets):
            sender.sendto(packet, ("127.0.0.1", bench.port))
            if i % 50 == 49:
                time.sleep(0.004)
        assert wait_until(lambda: bench.recorder.total_packets == len(packets))
        assert bench.session.game == "f1_23", "F1 23 if both get data"
        assert (bench.session.circuit, bench.session.car) == (None, None)
        assert bench.recorder.snapshot().sessions_recorded == 2
        assert wait_until(lambda: bench.session.game == "assetto_corsa", 3), "F1 23 is silent"

    (drive,) = bench.recordings()
    assert drive.number == int(session.uid)
    (f1,) = bench.recorder.sessions
    assert [r.payload for r in iter_records(f1.path)] == packets


@pytest.mark.parametrize("status", [STATUS_OFF, STATUS_REPLAY])
def test_no_drive_in_a_menu_or_a_replay(bench: Bench, status: int) -> None:
    """R1.10."""
    bench.open_game(status=status)
    bench.go()
    bench.open_recorder()
    time.sleep(1.5)
    assert bench.session is None and list(bench.raw.glob("*.f1raw")) == []
    bench.set(status=STATUS_LIVE, completed_laps=3)
    bench.copied()
    assert not bench.session.started_late, "it began while the recorder watched"


@pytest.mark.parametrize("fields", [{"completed_laps": 1}, {"clock": 31_000}, {}])
def test_started_late(bench: Bench, fields: dict) -> None:
    """R1.4 with correction C3. A drive that begins later isn't late."""
    bench.open_game(sectors_ms=(60_000,))
    if "clock" in fields:
        bench.drive.advance(fields["clock"] / 1000)
    else:
        bench.set(**fields)
    bench.go()
    bench.open_recorder()
    bench.copied()
    assert bench.session.started_late == bool(fields)
    bench.do(bench.drive.restart)
    bench.copied()
    assert not bench.session.started_late


def test_a_pause_is_no_driving(bench: Bench) -> None:
    """R2.3: one copy per second, and neither the number nor the seconds go on."""
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied()
    bench.do(bench.drive.pause)
    time.sleep(2.5)
    bench.do(bench.drive.resume)
    bench.copied()
    (drive,) = bench.recordings()
    paused = [i for i, c in enumerate(drive.copies) if c.graphics.status == STATUS_PAUSE]
    assert len(paused) == 3
    first, last = paused[0], paused[-1]
    assert drive.times[last] - drive.times[first] == pytest.approx(2, abs=0.1)
    assert len({drive.copy_numbers[i] for i in (first - 1, *paused)}) == 1
    assert drive.copy_numbers[last + 1] == drive.copy_numbers[last] + 1
    assert drive.seconds[last + 1] - drive.seconds[first - 1] < 0.1
    assert bench.reader.skipped == drive.copy_numbers[-1] - len(set(drive.copy_numbers))


def test_a_restart_and_each_change_begin_a_new_drive(bench: Bench) -> None:
    """R2.1 and R2.2."""
    bench.open_game(sectors_ms=(300, 300))
    bench.go()
    bench.open_recorder()
    assert wait_until(lambda: bench.session is not None and bench.session.current_lap == 3)
    bench.do(bench.drive.restart)
    changes = [{"session": 2}, {"car_model": "other"}, {"track": "other"}]
    changes += [{"track_configuration": "short"}]
    for change in changes:
        bench.copied()
        bench.set(**change)
    bench.copied()
    assert bench.recorder.snapshot().sessions_recorded == 6

    drives = bench.recordings()
    assert len(drives) == len({d.number for d in drives}) == 6
    assert drives[0].laps[-1] == 2, "the laps before the restart are kept"
    for drive in drives[1:]:
        assert drive.copy_numbers[0] == 1 and drive.times[0] == 0
        assert drive.kinds[:5] == [AC_STATE] + [AC_FILE] * 4
    assert drives[1].laps[0] == 0
    assert drives[2].copies[0].graphics.session == 2
    assert drives[3].states[0].text("car_model") == "other"
    assert drives[5].states[0].text("track_configuration") == "short"


def test_a_change_of_the_other_rules_is_saved_in_the_same_drive(bench: Bench) -> None:
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied()
    bench.set(max_fuel=55.0)
    bench.copied()
    (drive,) = bench.recordings()
    assert [s.max_fuel for s in drive.states] == [90, 55]


def test_off_ends_a_drive_only_after_a_while(bench: Bench, monkeypatch) -> None:
    monkeypatch.setattr(memory, "OFF_ENDS_AFTER_S", 1.0)
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied()
    bench.do(bench.drive.menu)
    time.sleep(0.4)
    assert bench.session is not None
    bench.do(bench.drive.resume)
    bench.copied()
    bench.do(bench.drive.menu)
    assert wait_until(lambda: bench.session is None, 3)
    (drive,) = bench.recordings()
    assert {c.graphics.status for c in drive.copies} == {STATUS_LIVE}, "nothing while off (C4)"


def test_another_process_is_another_drive_and_is_found_at_once(bench: Bench) -> None:
    """R2.1, R1.8: a crash of the game leaves a readable recording."""
    bench.source.pid = 0
    recorder = bench.open_recorder()
    for _ in range(2):
        with GameProcess(bench.prefix) as game:
            bench.source.pid = game.pid
            bench.copied(100)
            game.kill()
            killed = time.monotonic()
            assert wait_until(lambda: recorder.snapshot().session is None, 3)
            assert killed - bench.reader.last_copy_at < 0.1
            assert wait_until(lambda: bench.source._views == {}, 1), "the memory is let go"
    drives = bench.recordings()
    assert len({d.number for d in drives}) == len(drives) == 2
    assert all(len(d.copies) >= 100 for d in drives)


def test_the_test_drive_gives_two_drives(bench: Bench) -> None:
    """R2.2 and R2.3 with the real values, 25 times faster."""
    paths = sorted(TEST_DRIVE.glob("*.f1raw"))
    if not paths:
        pytest.skip("needs the recorded test drive")
    bench.game = AcGame(bench.prefix)
    bench.open_recorder()
    for path in paths:
        play_recording(bench.game, path, speed=25)
    first, second = bench.recordings()
    assert (max(first.laps), max(second.laps)) == (2, 1)
    assert first.number != second.number
    driven = first.copies[0].graphics.session_time_left - first.copies[-1].graphics.session_time_left
    assert first.seconds[-1] == pytest.approx(driven / 1000, abs=0.2)


# ---------------------------------------------------------------- started again, killed, failing


def test_the_recorder_started_again_goes_on_with_the_drive(bench: Bench) -> None:
    """R2.4."""
    bench.open_game()
    bench.go()
    for _ in range(2):
        bench.open_recorder()
        bench.copied(80)
        bench.close_recorder()
        time.sleep(1.1)
    bench.do(bench.drive.restart)
    bench.open_recorder()
    bench.copied(80)
    bench.close_recorder()
    first, second, third = bench.recordings()
    assert first.number == second.number != third.number
    assert second.copy_numbers[0] == third.copy_numbers[0] == 1
    assert second.seconds[0] == 0


def test_a_recorder_that_is_killed_loses_less_than_three_seconds(bench: Bench) -> None:
    """R1.8, and R2.4 after a kill."""
    chance = random.Random(12)
    with GameProcess(bench.prefix) as game:
        numbers = set()
        for part in range(3):
            began = time.monotonic()
            with RecorderProcess(bench.folder, bench.prefix, game.pid) as recorder:
                time.sleep(2 + 2 * chance.random())
                recorder.kill()
            lived = time.monotonic() - began
            paths = sorted(bench.raw.glob("*.f1raw"))
            assert len(paths) == part + 1
            drive = Recording(paths[-1])
            numbers.add(drive.number)
            assert lived - drive.times[-1] < 3, "with the start of the recorder"
            time.sleep(1.1)
        assert len(numbers) == 1


def test_a_failing_reader_leaves_f1_23_alone_and_comes_back(bench: Bench, monkeypatch) -> None:
    """R1.9."""
    monkeypatch.setattr(memory, "RETRY_AFTER_S", 1.2)
    bench.open_game()
    bench.set(completed_laps=2)
    bench.go()
    bench.open_recorder()
    packets = f1_packets()
    sent = threading.Thread(target=_send, args=(bench.port, packets, 4.0))
    sent.start()
    bench.copied()
    copy, calls = bench.source.copy, []

    def broken():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("made to fail")
        return copy()

    monkeypatch.setattr(bench.source, "copy", broken)
    assert wait_until(lambda: bench.reader.snapshot() is None)
    assert "made to fail" in bench.recorder.snapshot().message
    assert wait_until(lambda: bench.reader.snapshot() is not None)
    assert bench.reader.snapshot().started_late, "still the same drive"
    bench.copied()
    sent.join(30)
    assert wait_until(lambda: bench.recorder.total_packets == len(packets))
    assert bench.recorder.snapshot().sessions_recorded == 2
    first, second = bench.recordings()
    assert first.number == second.number
    (f1,) = bench.recorder.sessions
    assert [r.payload for r in iter_records(f1.path)] == packets
    assert bench.recorder.dropped_by_backpressure == 0


def test_a_failing_disk_ends_only_this_recording(bench: Bench, monkeypatch) -> None:
    monkeypatch.setattr(memory, "RETRY_AFTER_S", 1.2)
    full = threading.Event()

    class Writer(RawLogWriter):
        def write(self, payload: bytes, timestamp: float) -> None:
            if full.is_set():
                raise OSError(errno.ENOSPC, "No space left on device")
            super().write(payload, timestamp)

    monkeypatch.setattr(memory, "RawLogWriter", Writer)
    bench.open_game()
    bench.go()
    bench.open_recorder()
    packets = f1_packets()[:2000]
    bench.copied()
    full.set()
    assert wait_until(lambda: bench.reader.snapshot() is None)
    assert "No space left" in bench.recorder.snapshot().message
    monkeypatch.setattr(memory, "MIN_FREE_BYTES", 2**60)
    time.sleep(1.5)
    assert len(list(bench.raw.glob("*.f1raw"))) == 1, "no useless files on a full disk"
    _send(bench.port, packets, 0.5)
    assert wait_until(lambda: bench.recorder.total_packets == len(packets))
    monkeypatch.setattr(memory, "MIN_FREE_BYTES", 0)
    full.clear()
    bench.copied()
    first, second = bench.recordings()
    assert first.number == second.number
    (f1,) = bench.recorder.sessions
    assert [r.payload for r in iter_records(f1.path)] == packets


def test_a_disk_that_is_too_slow_is_reported(bench: Bench, monkeypatch) -> None:
    monkeypatch.setattr(memory, "MAX_WAITING", 10)
    files = bench.source.files
    monkeypatch.setattr(bench.source, "files", lambda *a: (time.sleep(0.6), files(*a))[1])
    bench.open_game()
    bench.go()
    bench.open_recorder()
    bench.copied(60)
    dropped = bench.reader.dropped_by_backpressure
    assert dropped > 10 and "could not keep up" in bench.recorder.snapshot().message
    assert bench.recorder.snapshot().loss_pct > 0
    (drive,) = bench.recordings()
    missing = drive.copy_numbers[-1] - len(drive.copy_numbers)
    assert missing == dropped + bench.reader.skipped


# ---------------------------------------------------------------- passed on (feature 013)


class Listener:
    """In the place of the live service: everything that arrives at a port."""

    def __init__(self) -> None:
        self.got: list[bytes] = []
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.settimeout(0.3)
        self.port = self._socket.getsockname()[1]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._halt = threading.Event()
        self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                self.got.append(self._socket.recv(65536))
            except TimeoutError:
                if self._halt.is_set():
                    return

    def close(self) -> list[bytes]:
        self._halt.set()
        self._thread.join(10)
        self._socket.close()
        return self.got


def saved(drives: list[Recording]) -> list[bytes]:
    return [r.payload for drive in drives for r in iter_records(drive.path)]


def test_every_record_is_passed_on_as_it_is_saved(bench: Bench) -> None:
    """Spec 013, design 4.1, over the real socket: a pause, another state and a new drive too."""
    listener = Listener()
    write_settings(bench.documents / "Assetto Corsa", car="a_car", track="a_track")
    bench.open_game(car="a_car", track="a_track")
    bench.go()
    bench.open_recorder(forward_port=listener.port)
    bench.copied(50)
    bench.do(bench.drive.pause)
    bench.copied(2)
    bench.do(bench.drive.resume)
    bench.set(max_fuel=55.0)
    bench.copied(50)
    bench.do(bench.drive.restart)
    bench.copied(50)
    drives = bench.recordings()
    got = listener.close()
    assert len(drives) == 2
    assert got == saved(drives)
    assert (bench.reader.forwarded, bench.reader.forward_errors) == (len(got), 0)
    assert bench.recorder.forwarded == 0, "the socket of F1 23 isn't used"


def test_a_record_is_passed_on_before_it_is_saved_and_by_the_writing_thread(
    bench: Bench, monkeypatch
) -> None:
    done: list[tuple[str, bytes, str]] = []

    def note(what: str, payload: bytes) -> None:
        done.append((what, payload, threading.current_thread().name))

    class Writer(RawLogWriter):
        def write(self, payload: bytes, timestamp: float) -> None:
            note("save", payload)
            super().write(payload, timestamp)

    monkeypatch.setattr(memory, "RawLogWriter", Writer)
    bench.raw.mkdir()
    bench.open_game()
    bench.go()
    reader = MemoryRecorder(
        bench.raw,
        bench.folder / "state.json",
        bench.source,
        forward=lambda payload: note("pass on", payload),
    )
    reader.start()
    try:
        assert wait_until(lambda: reader.total_copies >= 30)
    finally:
        reader.stop()
    assert [what for what, _, _ in done] == ["pass on", "save"] * (len(done) // 2)
    assert [p for _, p, _ in done[::2]] == [p for _, p, _ in done[1::2]]
    assert {thread for _, _, thread in done} == {"rdc-ac-writer"}


@pytest.mark.parametrize("receiver", ["none", "ends", "never reads", "no such port", "error"])
def test_whoever_listens_the_recording_is_whole(bench: Bench, monkeypatch, receiver: str) -> None:
    """Spec 013, Q6 and "never waits, retries or raises"."""
    listening = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listening.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    listening.bind(("127.0.0.1", 0))
    port = 99_999 if receiver == "no such port" else listening.getsockname()[1]
    if receiver == "none":
        listening.close()
    bench.open_game()
    bench.go()
    recorder = bench.open_recorder(forward_port=port)
    if receiver == "error":

        def fail(_payload: bytes) -> None:
            raise RuntimeError("made to fail")

        bench.copied(1)
        monkeypatch.setattr(bench.reader, "forward", fail)
    bench.copied(50)
    listening.close()
    bench.copied(50)
    assert recorder.snapshot().message is None
    (drive,) = bench.recordings()
    assert drive.kinds[:5] == [AC_STATE] + [AC_FILE] * 4
    assert drive.copy_numbers[-1] == len(drive.copies) + bench.reader.skipped
    reader = bench.reader
    assert reader.dropped_by_backpressure == 0
    assert reader.forwarded + reader.forward_errors == len(drive.kinds)
    if receiver in ("no such port", "error"):
        assert reader.forward_errors >= 100


def test_a_socket_that_cant_be_made_costs_nothing_but_the_wheel(bench: Bench, monkeypatch) -> None:
    class Broken(socket.socket):
        def setblocking(self, flag: bool) -> None:
            if threading.current_thread() is not threading.main_thread() and opened:
                raise OSError("made to fail")
            opened.append(1)  # the one of F1 23 comes first
            super().setblocking(flag)

    opened: list[int] = []
    monkeypatch.setattr("rdc.capture.recorder.socket.socket", Broken)
    bench.open_game()
    bench.go()
    bench.open_recorder(forward_port=free_port())
    bench.copied(20)
    assert (bench.reader.forwarded, bench.reader.forward_errors) == (0, 0)
    monkeypatch.undo()
    assert len(bench.recordings()) == 1


def test_a_record_that_is_too_large_is_saved_but_not_passed_on(bench: Bench) -> None:
    folder = bench.documents / "Assetto Corsa/cfg"
    folder.mkdir(parents=True)
    (folder / "race.ini").write_bytes(b"x" * 60_001)
    fits = 60_000 - 29 - 2 - len("cfg/assists.ini")
    (folder / "assists.ini").write_bytes(b"x" * fits)
    listener = Listener()
    bench.open_game()
    bench.go()
    bench.open_recorder(forward_port=listener.port)
    bench.copied()
    drives = bench.recordings()
    got = listener.close()
    records = saved(drives)
    assert [len(r) for r in records[1:3]] == [60_001 + 29 + 2 + len("cfg/race.ini"), 60_000]
    assert got == [records[0], *records[2:]]
    assert bench.reader.forward_errors == 0


def test_from_the_game_to_the_wheel_with_both_games(bench: Bench) -> None:
    """R2.1, R2.10 and R2.11 with the real recorder and the real service, and a service that
    ends and starts again meanwhile (Q6)."""

    class Wheel(FakeLink):
        def send(self, data: bytes) -> bool:
            self.frames.extend((time.monotonic(), k, f) for k, _, f in self.decoder.feed(data))
            return True

        def shows(self, game: int | None) -> Callable[[], bool]:
            return lambda: bool(self.frames) and game_of(*self.frames[-1][1:]) == game

    live_port, page = free_port(), Listener()

    def serve() -> tuple[Wheel, LiveService, threading.Thread]:
        wheel = Wheel()
        engines = GameSwitch({F1_FORMAT: LiveEngine(), AC_FORMAT: MadeUpAc()})
        config = WheelConfig(listen_port=live_port, page_port=page.port)
        service = LiveService(bench.folder, config, engines, wheel)
        thread = threading.Thread(target=service.run, daemon=True)
        thread.start()
        return wheel, service, thread

    wheel, service, thread = serve()
    try:
        assert wait_until(wheel.shows(None))
        bench.open_game()
        bench.go()
        bench.open_recorder(forward_port=live_port)
        assert wait_until(wheel.shows(1), 5)
        bench.copied(100)
        service.stop()
        thread.join(5)
        assert check_rules(wheel.frames) == [1]
        bench.copied(50)
        wheel, service, thread = serve()
        assert wait_until(wheel.shows(1), 5)
        bench.do(bench.drive.pause)
        time.sleep(3)
        assert wheel.shows(1)(), "a pause keeps it"
        packets = [make.status(1.0, {0: (16, 1)}), make.session(1.0),
                   make.lap_data(1.0, {0: {"lap": 1, "metre": 10.0}}), make.telemetry(1.0)]
        _send(bench.port, packets * 30, 1.5)
        assert wait_until(wheel.shows(0), 5)
        bench.do(bench.drive.resume)
        assert wait_until(wheel.shows(1), 5)
        status = service.status(time.monotonic())
        assert status["session_active"] and status["page"]["errors"] == 0
    finally:
        service.stop()
        thread.join(5)
    assert check_rules(wheel.frames) == [1, 0, 1]
    (drive,) = bench.recordings()
    assert drive.copy_numbers[-1] == len({*drive.copy_numbers}) + bench.reader.skipped
    passed_on = page.close()
    assert set(packets) <= set(passed_on)
    records = [p for p in passed_on if p[:2] == b"\1\0"]
    assert len(records) > 150 and set(records) <= set(saved([drive]))


# ---------------------------------------------------------------- another version


@pytest.mark.parametrize("version", ["1.8", "1.7.1", ""])
def test_an_unknown_version_is_saved_whole(bench: Bench, version: str) -> None:
    """R1.11: more than the known areas, and no parser takes it for the known layout."""
    bench.open_game()
    bench.set(sm_version=version)
    bench.go()
    bench.open_recorder()
    bench.copied()
    assert (version or "unnamed") in bench.recorder.snapshot().message
    (drive,) = bench.recordings()
    assert {h.packet_version for h in drive.headers} == {0}
    assert drive.headers[0].game_minor_version == {"1.8": 8, "1.7.1": 7, "": 0}[version]
    copies = [b for b, kind in zip(drive.bodies, drive.kinds, strict=True) if kind == AC_COPY]
    for body in copies:
        assert body[:4] == (4096).to_bytes(2, "little") * 2
        assert body[4 : 4 + 592] in bench.shown[0]
        assert body[4 + 4096 : 4 + 4096 + 304] in bench.shown[1]


# ---------------------------------------------------------------- the files next to it


def test_the_status_and_the_state_file(bench: Bench) -> None:
    bench.open_game(car="a_car")
    bench.go()
    bench.open_recorder()
    bench.copied(100)
    status = read_status(bench.folder / "status.json")
    assert status["recording"] and status["session"]["car"] == "a_car"
    state = json.loads((bench.folder / "recorder-ac.json").read_text("utf-8"))
    assert str(state["number"]) == status["session"]["uid"]
    assert (state["pid"], state["car"], state["completed_laps"]) == (os.getpid(), "a_car", 0)
    assert time.time() - state["at"] < 3
    assert not (bench.folder / "recorder-ac.json.tmp").exists()


def test_a_name_that_exists_is_never_written_over(tmp_path: Path) -> None:
    source = StandInSource("rdc_test_none", 0, tmp_path)
    recorder = MemoryRecorder(tmp_path, tmp_path / "state.json", source)
    seen = memory.Seen(1, 1, 0, "", "", "", 0, 0.0)
    for _ in range(3):
        drive = memory.Drive(7, GameRun(1, 1, None), seen, bytes(684), 1e9, 0.0, False)
        recorder._open_file(drive)
        recorder._close()
    assert len(list(tmp_path.glob("*_7.f1raw"))) == 3


def _send(port: int, packets: list[bytes], seconds: float) -> None:
    pause = seconds / len(packets) * 40
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for i, packet in enumerate(packets):
            sender.sendto(packet, ("127.0.0.1", port))
            if i % 40 == 39:
                time.sleep(pause)


def test_windows_is_asked_where_documents_is() -> None:
    """Correction C5. The folder is there, wherever it was moved to."""
    source = MemorySource(prefix="rdc_test_none")
    assert source.attach() is None  # loads the functions
    documents = source._documents()
    assert documents.is_absolute() and documents.is_dir()
    assert ctypes.sizeof(memory.DOCUMENTS_ID) == 16
