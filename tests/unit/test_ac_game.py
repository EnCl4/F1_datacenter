"""The stand-in game itself: what a reader sees, in this process and from another one."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

import pytest

from rdc.wire.ac import Graphics, Physics, Static

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.wire.ac.settings import parse_assists, parse_race
from tests.ac_game import AcGame, GameProcess, MadeUpDrive, write_settings

FILE_MAP_READ = 0x04


def read_area(name: str, size: int) -> bytes | None:
    """Read as the recorder will: open for reading only, never create."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenFileMappingW.restype = wintypes.HANDLE
    k.MapViewOfFile.argtypes = [wintypes.HANDLE, *[wintypes.DWORD] * 3, ctypes.c_size_t]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k.OpenFileMappingW(FILE_MAP_READ, False, name)
    if not handle:
        return None
    try:
        view = k.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, size)
        assert view, ctypes.WinError(ctypes.get_last_error())
        content = ctypes.string_at(view, size)
        k.UnmapViewOfFile(view)
        return content
    finally:
        k.CloseHandle(handle)


def graphics(prefix: str) -> Graphics:
    return Graphics.parse(read_area(f"{prefix}_graphics", 304))


@pytest.fixture
def prefix(request) -> str:
    return f"rdc_test_{os.getpid()}_{abs(hash(request.node.name))}"


def test_the_names_of_the_real_game_are_refused() -> None:
    for name in ("acpmf", "ACPMF", "Local\\acpmf"):
        with pytest.raises(ValueError):
            AcGame(name)


def test_an_area_that_exists_is_never_written(prefix: str) -> None:
    with AcGame(prefix), pytest.raises(FileExistsError):
        AcGame(prefix)
    assert read_area(f"{prefix}_physics", 592) is None, "gone with the game"


def test_fields_are_set_by_name(prefix: str) -> None:
    with AcGame(prefix) as game:
        game.set(tyres_out=4, tyre_wear=[1, 2, 3, 4], completed_laps=7, track="monza")
        assert Physics.parse(read_area(f"{prefix}_physics", 592)).tyres_out == 4
        assert list(Physics.parse(read_area(f"{prefix}_physics", 592)).tyre_wear) == [1, 2, 3, 4]
        assert graphics(prefix).completed_laps == 7
        assert Static.parse(read_area(f"{prefix}_static", 684)).text("track") == "monza"
        with pytest.raises(AttributeError):
            game.set(no_such_field=1)


def test_a_made_up_drive_has_laps_a_pause_and_a_restart(prefix: str) -> None:
    with AcGame(prefix) as game:
        drive = MadeUpDrive(game, sectors_ms=(1000, 1500), pit_box_ms=200, pit_lane_ms=400)
        laps, sectors, before = [], [], graphics(prefix)
        assert (before.is_in_pit, before.is_in_pit_lane) == (1, 1)
        for _ in range(600):
            drive.advance(0.01)
            now = graphics(prefix)
            if (now.completed_laps, now.current_sector) != (
                before.completed_laps,
                before.current_sector,
            ):
                sectors.append(now.last_sector_time_ms)
            if now.completed_laps > before.completed_laps:
                laps.append(now.last_time_ms)
            before = now
        assert laps == [2500, 2500]
        assert sectors == [1000, 1500, 1000, 1500, 1000]
        assert before.is_in_pit_lane == 0
        assert before.session_time_left == pytest.approx(-6000)

        drive.pause()
        physics = read_area(f"{prefix}_physics", 592)
        drive.advance(5)
        assert graphics(prefix).session_time_left == before.session_time_left
        assert read_area(f"{prefix}_physics", 592) == physics

        drive.resume()
        drive.restart()
        now = graphics(prefix)
        assert (now.completed_laps, now.session_time_left, now.last_time_ms) == (0, 0, 2500)
        drive.advance(0.01)
        assert graphics(prefix).last_time_ms == 0


def test_the_game_as_a_process_can_be_told_what_to_do_and_can_crash(prefix: str) -> None:
    with GameProcess(prefix, speed=20, sectors_ms=[1000, 1000]) as process:
        assert process.pid != os.getpid()
        deadline = time.monotonic() + 10
        while graphics(prefix).completed_laps < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert graphics(prefix).completed_laps >= 2
        process.do("pause")
        left = graphics(prefix).session_time_left
        process.set(session=2, tyres_out=4)
        assert (graphics(prefix).status, graphics(prefix).session) == (3, 2)
        assert graphics(prefix).session_time_left == left
        with pytest.raises(RuntimeError):
            process.set(no_such_field=1)
        process.do("restart")
        assert graphics(prefix).status == 2
        process.kill()
        assert read_area(f"{prefix}_graphics", 304) is None


def test_settings_are_written_where_the_game_keeps_them(tmp_path) -> None:
    write_settings(tmp_path, car="a", track="b", abs=1)
    assert parse_assists((tmp_path / "cfg" / "assists.ini").read_bytes()).abs == 1
    race = parse_race((tmp_path / "cfg" / "race.ini").read_bytes())
    assert (race.car, race.track, race.track_layout) == ("a", "b", None)
