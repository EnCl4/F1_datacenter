"""Feature 012, T6 -- the drives of a recorder window in Assetto Corsa, read from the start and
the end of their recordings (``ingest.recorded``).

What counts is that the question says what the library says later, so most tests process the
same recordings and compare. The drives are made up by the stand-in game.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.capture.rawlog import MAGIC
from rdc.config import Paths
from rdc.ingest import recorded
from rdc.ingest.ac import sessions
from rdc.ingest.compress import compress_log
from rdc.ingest.pipeline import run_ingest
from rdc.ingest.recorded import circuit_name, drives_since, whole_drive
from rdc.store import catalog
from rdc.wire.header import AC_LAYOUT_UNKNOWN
from tests.ac_recording import START, AcRecording, settings

UID = "7001"
SINCE = START.timestamp()
TEST_DRIVE = Path("C:/RDC-test-data/assetto-corsa/recordings")


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


def assert_as_library(paths: Paths, **monkeypatched) -> dict:
    """The one drive of the question, and the same drive after processing."""
    [drive] = drives_since(paths, SINCE)
    assert run_ingest(paths, compress_logs=False) == 0
    session = catalog.get_session(paths, drive.session_uid)
    laps = catalog.get_laps(paths, drive.session_uid)
    for name in ("track_id", "track_name", "session_type", "session_type_name"):
        assert getattr(drive, name) == session[name], name
    assert drive.full_laps == session["num_full_laps"]
    assert drive.last_lap == max(lap["lap_number"] for lap in laps)
    assert drive.duration_s == pytest.approx(session["duration_s"], abs=0.051)
    assert drive.started_at == session["started_at"].replace("+00:00", "Z")
    return drive.to_dict()


def test_a_drive(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        for _ in range(3):
            recording.drive_lap()
        recording.drive(4)
    drive = assert_as_library(paths)
    assert (drive["track_name"], drive["session_type_name"]) == ("Test circuit", "Practice")
    assert (drive["full_laps"], drive["last_lap"], drive["locked"]) == (3, 4, None)
    assert drive["duration_s"] == pytest.approx(49, abs=0.2)


def test_only_the_start_and_the_end_are_read(paths: Paths, monkeypatch) -> None:
    """The end then begins in the middle of a record, and nothing between is looked at."""
    with AcRecording(paths) as recording:
        for _ in range(2):
            recording.drive_lap()
        recording.pause(20)
    monkeypatch.setattr(recorded, "START_BYTES", 100_000)
    monkeypatch.setattr(recorded, "AC_END_BYTES", (10_000,))
    drive = assert_as_library(paths)
    assert (drive["full_laps"], drive["last_lap"]) == (2, 3)


@pytest.mark.parametrize("away_s", [2.0, 17.0, 40.0], ids=["in the lap", "a lap", "two laps"])
def test_a_recorder_that_was_started_again(paths: Paths, away_s: float) -> None:
    """Laps finished while nothing was recorded: the game shows the time of the last only."""
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.drive(2)
        recording.restart_recorder(away_s=away_s)
        recording.drive_lap()
        recording.drive(1)
    assert len(recording.logs) == 2
    assert_as_library(paths)


def test_a_recording_that_started_late(paths: Paths) -> None:
    """The lap before it counts: the game still shows its time."""
    with AcRecording(paths, shows={"completed_laps": 5, "last_time_ms": 90_000}) as recording:
        recording.drive_lap()
    drive = assert_as_library(paths)
    assert (drive["full_laps"], drive["last_lap"]) == (2, 7)


def test_a_late_start_without_a_time_of_the_lap_before(paths: Paths) -> None:
    with AcRecording(paths, shows={"completed_laps": 5, "last_time_ms": 0}) as recording:
        recording.drive(3)
    assert assert_as_library(paths)["full_laps"] == 0


@pytest.mark.parametrize("done", [0, 5], ids=["after a restart", "after laps"])
def test_old_values_at_the_start(paths: Paths, done: int) -> None:
    """Measured after a restart: the first copies still show the lap clock and the last lap of
    the drive before, and the builder then begins the drive again."""
    old = {"completed_laps": done, "current_time_ms": 50_829, "last_time_ms": 166_460}
    with AcRecording(paths, shows=old) as recording:
        recording.copy()
        recording.game.set(current_time_ms=40, last_time_ms=0)
        recording.copy()
        recording.drive_lap()
        recording.drive(1)
    drive = assert_as_library(paths)
    assert drive["last_lap"] == done + 2


def test_the_last_record_is_cut(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.drive(3)
    [log] = recording.logs
    with log.open("r+b") as handle:
        handle.truncate(log.stat().st_size - 7)
    assert assert_as_library(paths)["full_laps"] == 1


def test_compressed_recordings(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.restart_recorder(away_s=2)
        recording.drive_lap()
    before = drives_since(paths, SINCE)[0].to_dict()
    for log in recording.logs:
        compress_log(log)
    after = drives_since(paths, SINCE)[0].to_dict()
    assert after.pop("bytes") < before.pop("bytes")
    assert after == before
    assert whole_drive(paths, UID)["full_laps"] == 2


def test_a_drive_of_a_moment_is_a_drive_too(paths: Paths) -> None:
    """Smaller than what F1 23 writes in its menus, but the library shows it."""
    with AcRecording(paths) as recording:
        recording.drive(0.5)
    assert recording.logs[0].stat().st_size < recorded.SMALL_DRIVE_BYTES
    drive = assert_as_library(paths)
    assert (drive["full_laps"], drive["last_lap"], drive["duration_s"]) == (0, 1, 0.5)


@pytest.mark.parametrize("number, name", [(1, "Qualifying"), (2, "Race"), (9, "Unknown")])
def test_a_type_that_waits_is_listed_with_its_name(
    paths: Paths, monkeypatch, number: int, name: str
) -> None:
    # A race without a number of laps waits also after its type was measured (013, R1.9).
    with AcRecording(paths, shows={"session": number, "number_of_laps": 5}) as recording:
        recording.drive_lap()
        recording.drive(2)
    [drive] = drives_since(paths, SINCE)
    assert (drive.session_type, drive.session_type_name) == (number, name)
    assert (drive.track_name, drive.full_laps, drive.last_lap) == ("Test circuit", 1, 2)
    # And it says what the library will say once the type is measured.
    monkeypatch.setattr(sessions, "MEASURED_SESSIONS", frozenset({number}))
    assert_as_library(paths)


@pytest.mark.parametrize("grid_s", [0, 30])
@pytest.mark.parametrize("more_laps", [0, 1])
def test_a_race_ends_at_its_finish(paths: Paths, monkeypatch, grid_s: int, more_laps: int) -> None:
    """Before the start, the time left is infinite. After the finish, the game goes on."""
    monkeypatch.setattr(recorded, "START_BYTES", 1 << 16)  # the start is in a later piece
    with AcRecording(paths, shows={"session": 2, "number_of_laps": 3}) as recording:
        if grid_s:
            recording.game.graphics.session_time_left = float("inf")
            for _ in range(grid_s * 60):
                recording.copy()
            recording.made_up._left = recording.game.graphics.session_time_left = 0.0
        for _ in range(3 + more_laps):
            recording.drive_lap()
        recording.drive(4)
    drive = assert_as_library(paths)
    assert (drive["full_laps"], drive["last_lap"]) == (3, 3)
    assert drive["duration_s"] == pytest.approx(45, abs=0.1)


def test_a_race_that_was_left(paths: Paths) -> None:
    with AcRecording(paths, shows={"session": 2, "number_of_laps": 5}) as recording:
        recording.drive_lap()
        recording.drive_lap()
        recording.drive(4)
    drive = assert_as_library(paths)
    assert (drive["full_laps"], drive["last_lap"]) == (2, 3)


def test_a_layout_of_the_memory_that_is_not_known(paths: Paths) -> None:
    with AcRecording(paths, memory_layout=AC_LAYOUT_UNKNOWN) as recording:
        recording.drive(3)
    [drive] = drives_since(paths, SINCE)
    assert (drive.track_name, drive.session_type_name) == ("Unknown circuit", "Unknown")
    assert (drive.track_id, drive.full_laps, drive.last_lap, drive.duration_s) == (None,) * 4
    assert whole_drive(paths, UID) is None  # so it leaves no note


def test_without_the_name_file_the_circuit_has_the_games_short_name(paths: Paths) -> None:
    with AcRecording(paths, files=settings(track=b""), layout="gp") as recording:
        recording.drive(2)
    assert assert_as_library(paths)["track_name"] == "rdc_test_circuit/gp"


def test_the_whole_drive_is_what_the_list_says(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.restart_recorder(away_s=2)
        recording.drive_lap()
    listed = drives_since(paths, SINCE)[0].to_dict()
    new = whole_drive(paths, UID)
    assert listed.items() >= new.items()
    run_ingest(paths, compress_logs=False)
    processed = whole_drive(paths, UID)
    assert processed == new | {"duration_s": pytest.approx(new["duration_s"], abs=0.05)}


def test_listing_loads_no_database(paths: Paths) -> None:
    """R3.1 of spec 009: loading it would take longer than reading the recordings."""
    with AcRecording(paths) as recording:
        recording.drive(3)
    code = (
        "import sys; from rdc.cli.main import main; "
        f"main(['window', 'list', '--since', '0', '--data-dir', {str(paths.data_dir)!r}]); "
        "print([m for m in ('duckdb', 'pyarrow', 'fastapi', 'numpy') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, env=os.environ
    )
    assert '"track_name": "Test circuit"' in done.stdout
    assert done.stdout.splitlines()[-1] == "[]"


# ---------------------------------------------------------------- the name in the window


def test_the_window_gets_the_name_from_the_recording(paths: Paths) -> None:
    assert circuit_name(paths, UID) is None
    with AcRecording(paths) as recording:
        recording.drive(1)
    assert circuit_name(paths, UID) == "Test circuit"
    assert circuit_name(paths, "7002") is None


@pytest.mark.parametrize("content", [b"", b"not a recording", MAGIC + bytes(40)])
def test_the_window_gets_no_name_from_a_file_that_says_none(paths: Paths, content) -> None:
    (paths.raw_dir / f"2026-01-02T10-00-00_{UID}.f1raw").write_bytes(content)
    assert circuit_name(paths, UID) is None


# ---------------------------------------------------------------- the recorded test drive


@pytest.mark.skipif(not TEST_DRIVE.is_dir(), reason="only on the owner's computer")
def test_the_test_drives_say_what_the_library_says(paths: Paths) -> None:
    for log in TEST_DRIVE.glob("*.f1raw"):
        shutil.copy(log, paths.raw_dir / log.name)
    listed = drives_since(paths, 0)
    assert len(listed) == 2
    assert run_ingest(paths, compress_logs=False) == 0
    for drive in listed:
        session = catalog.get_session(paths, drive.session_uid)
        laps = catalog.get_laps(paths, drive.session_uid)
        for name in ("track_id", "track_name", "session_type", "session_type_name"):
            assert getattr(drive, name) == session[name], name
        assert drive.full_laps == session["num_full_laps"]
        assert drive.last_lap == max(lap["lap_number"] for lap in laps)
        assert drive.duration_s == pytest.approx(session["duration_s"], abs=0.051)
