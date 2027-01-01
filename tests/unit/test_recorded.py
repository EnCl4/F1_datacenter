"""The drives of a recorder window, read from the end of their recordings (feature 009, D3)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rdc.capture.rawlog import RawLogWriter, Record
from rdc.cli.main import build_parser, main
from rdc.config import Paths
from rdc.ingest import recorded
from rdc.ingest.compress import compress_log
from rdc.ingest.laps import build
from rdc.ingest.pipeline import SMALL_SESSION_BYTES, run_ingest
from rdc.ingest.recorded import drives_since
from rdc.ingest.sessionizer import scan
from rdc.store import catalog
from rdc.wire.f1_2023.session_history import SessionHistoryCodec
from rdc.wire.header import HEADER, HEADER_SIZE, decode_header
from tests.conftest import FIXTURE_LOG_NAME, REFERENCE_UID

STARTED = datetime(2026, 9, 4, 11, 4, 12, tzinfo=UTC).timestamp()
LATER_NAME = f"2026-09-04T11-30-00_{REFERENCE_UID}.f1raw"
LATER = datetime(2026, 9, 4, 11, 30, tzinfo=UTC).timestamp()


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    paths.ensure()
    return paths


def write(paths: Paths, name: str, records: list[Record]) -> Path:
    path = paths.raw_dir / name
    with RawLogWriter(path, 20777) as log:
        for record in records:
            log.write(record.payload, record.timestamp)
    return path


def packet(pid: int, size: int, *, uid: int = 42, packet_format: int = 2023) -> bytes:
    head = HEADER.pack(packet_format, 23, 1, 21, 1, pid, uid, 1.0, 60, 60, 0, 255)
    return head + bytes(size - HEADER_SIZE)


def lap_number(record: Record) -> int | None:
    """The lap of the player in a LapData packet."""
    header = decode_header(record.payload)
    if header.packet_id != 2 or header.session_uid == 0:
        return None
    return record.payload[HEADER_SIZE + header.player_car_index * 50 + 31]


def start_of_lap(records: list[Record], lap: int) -> int:
    return next(i for i, record in enumerate(records) if lap_number(record) == lap)


def in_library(records: list[Record]) -> tuple[int, int, float]:
    """Full laps, last lap and length, as processing these records gives them."""
    result = build(scan(iter(records), datetime(2026, 9, 4, tzinfo=UTC))[0], "x")
    full = sum(bool(lap.lap_time_ms) for lap in result.laps)
    return full, max(lap.lap_number for lap in result.laps), result.session.duration_s


def assert_as_library(drive, records: list[Record]) -> None:
    full, last, duration = in_library(records)
    assert (drive.full_laps, drive.last_lap) == (full, last)
    assert drive.duration_s == pytest.approx(duration, abs=0.1)


# ---------------------------------------------------------------- what a drive says


def test_a_real_race(paths, fixture_path, ingested) -> None:
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    [drive] = drives_since(paths, STARTED)
    session = catalog.get_session(ingested, REFERENCE_UID)
    assert drive.to_dict() == {
        "session_uid": REFERENCE_UID,
        "started_at": "2026-09-04T11:04:12Z",
        "game": "f1_23",
        "track_id": 16,
        "track_name": "Interlagos",
        "session_type": 10,
        "session_type_name": session["session_type_name"],
        "duration_s": pytest.approx(session["duration_s"], abs=0.1),
        "full_laps": 5,
        "last_lap": 5,
        "bytes": fixture_path.stat().st_size,
        "locked": None,
    }
    assert drive.recordings == (paths.raw_dir / FIXTURE_LOG_NAME,)


def test_cut_at_the_start(paths, records) -> None:
    """The game lists the laps from before the recording too, and so does the library."""
    third = [i for i, record in enumerate(records) if lap_number(record) == 3]
    rest = records[third[len(third) // 2] :]
    write(paths, FIXTURE_LOG_NAME, rest)
    [drive] = drives_since(paths, STARTED)
    assert_as_library(drive, rest)
    assert drive.full_laps == 5


@pytest.mark.parametrize("lap", [1, 2, 4])
def test_cut_at_the_end_in_the_middle_of_a_packet(paths, records, lap: int) -> None:
    """The recorder is always ended from outside."""
    of_lap = [i for i, record in enumerate(records) if lap_number(record) == lap]
    kept = records[: of_lap[len(of_lap) // 2]]
    path = write(paths, FIXTURE_LOG_NAME, kept)
    with path.open("r+b") as handle:
        handle.truncate(path.stat().st_size - 7)
    [drive] = drives_since(paths, STARTED)
    assert_as_library(drive, kept[:-1])
    assert drive.last_lap == lap


def test_a_lap_finished_after_the_last_list_counts(paths, records) -> None:
    """Its time is then only in the first packet of the next lap."""
    first_of_third = start_of_lap(records, 3)
    kept = [
        record
        for i, record in enumerate(records[: first_of_third + 1])
        if i < first_of_third - 2000 or decode_header(record.payload).packet_id != 11
    ]
    write(paths, FIXTURE_LOG_NAME, kept)
    [drive] = drives_since(paths, STARTED)
    assert_as_library(drive, kept)


def test_hours_in_the_menus_after_the_drive(paths, fixture_path, monkeypatch) -> None:
    """Menu packets go into the recording that is open, and can fill what is read first."""
    path = paths.raw_dir / FIXTURE_LOG_NAME
    shutil.copy(fixture_path, path)
    monkeypatch.setattr(recorded, "END_BYTES", (1 << 16, 64 << 20))
    with RawLogWriter(paths.raw_dir / "menu", 20777) as log:
        for i in range(3000):
            log.write(packet(3, 45, uid=0), 10_000.0 + i)
    menu = paths.raw_dir / "menu"
    with path.open("ab") as handle:
        handle.write(menu.read_bytes()[16:])
    menu.unlink()
    [drive] = drives_since(paths, STARTED)
    assert (drive.full_laps, drive.last_lap) == (5, 5)


# ---------------------------------------------------------------- which drives


def test_recordings_of_one_session_are_one_drive(paths, records) -> None:
    """R2.4: the start is in the first, the end in the last."""
    split = start_of_lap(records, 3)
    write(paths, FIXTURE_LOG_NAME, records[:split])
    write(paths, LATER_NAME, records[split:])
    [drive] = drives_since(paths, STARTED)
    assert drive.started_at == "2026-09-04T11:04:12Z"
    assert_as_library(drive, records)
    assert [path.name for path in drive.recordings] == [FIXTURE_LOG_NAME, LATER_NAME]
    assert drive.bytes == sum(path.stat().st_size for path in drive.recordings)


def test_a_last_recording_without_a_list_of_laps(paths, records) -> None:
    split = [i for i, record in enumerate(records) if lap_number(record) == 5][100]
    tail = [r for r in records[split:] if decode_header(r.payload).packet_id != 11][:50]
    write(paths, FIXTURE_LOG_NAME, records[:split])
    write(paths, LATER_NAME, tail)
    [drive] = drives_since(paths, STARTED)
    assert_as_library(drive, records[:split] + tail)


def test_an_empty_last_recording(paths, fixture_path) -> None:
    """A recorder that is ended at once leaves a file without even a header."""
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    (paths.raw_dir / LATER_NAME).touch()
    [drive] = drives_since(paths, STARTED)
    assert (drive.full_laps, len(drive.recordings)) == (5, 2)


def test_only_recordings_of_this_window(paths, records, fixture_path) -> None:
    """R4.3. The name holds whole seconds, so the second of the start is included."""
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    shutil.copy(fixture_path, paths.raw_dir / "copy of a drive.f1raw")
    assert drives_since(paths, STARTED + 1) == []
    assert len(drives_since(paths, STARTED + 0.9)) == 1

    split = start_of_lap(records, 4)
    later = write(paths, LATER_NAME, records[split:])
    [drive] = drives_since(paths, LATER)
    assert drive.recordings == (later,)
    assert drive.started_at == "2026-09-04T11:30:00Z"


def test_the_oldest_drive_is_first(paths, fixture_path) -> None:
    other = "2026-09-04T10-00-00_77.f1raw"
    for name in (FIXTURE_LOG_NAME, other):
        shutil.copy(fixture_path, paths.raw_dir / name)
    assert [drive.session_uid for drive in drives_since(paths, 0)] == ["77", REFERENCE_UID]


def test_recordings_of_the_menus_are_not_drives(paths) -> None:
    """R3.8"""
    assert recorded.SMALL_DRIVE_BYTES == SMALL_SESSION_BYTES
    assert drives_since(paths, 0) == []
    write(paths, "2026-09-04T11-00-00_42.f1raw", [Record(1.0, packet(3, 45))] * 100)
    (paths.raw_dir / "2026-09-04T11-00-01_43.f1raw").touch()
    assert drives_since(paths, 0) == []


# ---------------------------------------------------------------- what can't be read


def assert_unreadable(paths: Paths) -> None:
    [drive] = drives_since(paths, 0)
    assert drive.track_name == "Unknown circuit"
    assert drive.bytes >= SMALL_SESSION_BYTES
    for name in ("track_id", "session_type", "session_type_name", "duration_s", "full_laps",
                 "last_lap", "locked"):
        assert getattr(drive, name) is None, name


def test_a_format_that_is_not_known(paths) -> None:
    write(
        paths,
        "2026-09-04T11-00-00_42.f1raw",
        [Record(i / 60, packet(1 + i % 2, 1200, packet_format=2031)) for i in range(200)],
    )
    assert_unreadable(paths)


@pytest.mark.parametrize("name", ["2026-09-04T11-00-00_42.f1raw", "2026-09-04T11-00-00_42.f1raw.zst"])
@pytest.mark.parametrize("content", [b"\0", b"not a recording "])
def test_a_file_that_is_not_a_recording(paths, name: str, content: bytes) -> None:
    (paths.raw_dir / name).write_bytes(content * (200_000 // len(content)))
    assert_unreadable(paths)


def test_packets_of_a_wrong_size_are_skipped(paths, records) -> None:
    broken = [Record(9999.0, packet(pid, 60, uid=int(REFERENCE_UID))) for pid in (1, 2, 11)]
    write(paths, FIXTURE_LOG_NAME, records + broken)
    [drive] = drives_since(paths, STARTED)
    assert drive.full_laps == 5


# ---------------------------------------------------------------- compressed recordings


def test_a_compressed_recording(paths, fixture_path) -> None:
    path = paths.raw_dir / FIXTURE_LOG_NAME
    shutil.copy(fixture_path, path)
    [before] = drives_since(paths, STARTED)
    copy = compress_log(path, remove_original=False)
    [both] = drives_since(paths, STARTED)
    assert set(both.recordings) == {path, copy}, "both have to go when the drive is deleted"
    path.unlink()
    [after] = drives_since(paths, STARTED)
    assert after.recordings == (copy,)
    different = {"bytes"}
    for drive in (both, after):
        assert {k: v for k, v in drive.to_dict().items() if k not in different} == {
            k: v for k, v in before.to_dict().items() if k not in different
        }


def test_a_compressed_recording_isnt_read_if_the_library_has_the_drive(
    paths, fixture_path, monkeypatch
) -> None:
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    [before] = drives_since(paths, STARTED)
    run_ingest(paths)
    monkeypatch.setattr(recorded, "_from_recordings", lambda *_: pytest.fail("was read"))
    [after] = drives_since(paths, STARTED)
    assert after.recordings[0].name.endswith(".zst")
    for name in ("track_id", "track_name", "session_type", "session_type_name", "full_laps",
                 "last_lap", "started_at", "locked"):
        assert getattr(after, name) == getattr(before, name), name
    assert after.duration_s == pytest.approx(before.duration_s, abs=0.1)


def test_a_recording_that_is_compressed_meanwhile(paths, fixture_path, monkeypatch) -> None:
    path = paths.raw_dir / FIXTURE_LOG_NAME
    shutil.copy(fixture_path, path)
    end_of = recorded._end_of

    def compressed_now(*args):
        if path.exists():
            compress_log(path)
        return end_of(*args)

    monkeypatch.setattr(recorded, "_end_of", compressed_now)
    [drive] = drives_since(paths, STARTED)
    assert (drive.full_laps, drive.recordings[0].suffix) == (5, ".zst")


# ---------------------------------------------------------------- drives that can't be deleted


def test_a_starred_drive_is_locked(paths, fixture_path) -> None:
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    catalog.set_starred(paths, REFERENCE_UID, True)
    assert drives_since(paths, STARTED)[0].locked == "starred"
    catalog.set_starred(paths, REFERENCE_UID, False)
    assert drives_since(paths, STARTED)[0].locked is None


def test_a_drive_with_a_part_from_an_earlier_window(paths, records) -> None:
    """D10: locked only once the library entry holds both parts."""
    split = start_of_lap(records, 3)
    write(paths, FIXTURE_LOG_NAME, records[:split])
    run_ingest(paths, compress_logs=False)
    assert drives_since(paths, STARTED)[0].locked is None, "all of it is from this window"

    write(paths, LATER_NAME, records[split:])
    assert drives_since(paths, LATER)[0].locked is None, "the new part isn't processed"

    run_ingest(paths, compress_logs=False)
    assert drives_since(paths, LATER)[0].locked == "earlier_part"
    assert drives_since(paths, STARTED)[0].locked is None


# ---------------------------------------------------------------- the command


def test_the_command_prints_the_drives(paths, fixture_path, capsys) -> None:
    command = ["window", "list", "--data-dir", str(paths.data_dir), "--since"]
    assert main([*command, "0"]) == 0
    assert json.loads(capsys.readouterr().out) == {"drives": []}
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    assert main([*command, str(STARTED)]) == 0
    [drive] = json.loads(capsys.readouterr().out)["drives"]
    assert drive == drives_since(paths, STARTED)[0].to_dict()


@pytest.mark.parametrize("program", ["python.exe", "pythonw.exe"])
@pytest.mark.parametrize("processed", [False, True])
def test_as_the_recorder_window_calls_it(paths, fixture_path, program, processed: bool) -> None:
    """`launcher/app.py`: stdin is held open, and stdout holds the JSON alone."""
    executable = Path(sys.executable).with_name(program)
    if not executable.exists():
        pytest.skip(f"no {program} here")
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    if processed:
        run_ingest(paths, compress_logs=False)
    child = subprocess.Popen(
        [str(executable), "-m", "rdc.cli.main", "window", "list", "--since", str(int(STARTED)),
         "--data-dir", str(paths.data_dir)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        # Not `communicate`: it would close stdin.
        out = child.stdout.read()
        assert child.wait(timeout=30) == 0
        assert child.stderr.read() == b""
    finally:
        child.kill()
        for pipe in (child.stdin, child.stdout, child.stderr):
            pipe.close()
    [drive] = json.loads(out)["drives"]
    assert drive == drives_since(paths, STARTED)[0].to_dict()


def test_the_command_is_not_in_the_help() -> None:
    text = build_parser().format_help()
    assert "window list" not in text
    assert "\n    window" not in text
    assert "window," not in text
    assert "\n    launch" in text


def test_listing_a_new_drive_loads_no_database(paths, fixture_path) -> None:
    """R3.1: loading it would take longer than reading the recordings."""
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    code = (
        "import sys; from rdc.cli.main import main; "
        f"main(['window', 'list', '--since', '0', '--data-dir', {str(paths.data_dir)!r}]); "
        "print([m for m in ('duckdb', 'pyarrow', 'fastapi', 'numpy') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, env=os.environ
    )
    assert done.stdout.splitlines()[-1] == "[]"


def test_the_list_of_laps_is_the_one_the_library_reads(by_packet_id, player_index) -> None:
    """The car of a list is its first byte: the other cars' lists are skipped unread."""
    for record in by_packet_id[11][:50]:
        assert SessionHistoryCodec.decode(record.payload).car_idx == record.payload[HEADER_SIZE]
