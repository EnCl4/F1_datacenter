"""Feature 012, T3 -- the drives that this version can't show yet (R2.8). All are invented."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from rdc.config import Paths
from rdc.store import layout
from rdc.store.waiting import WaitingDrive, count_waiting, read_waiting, set_waiting, waiting_path

RACE = WaitingDrive("assetto_corsa", "Race", "Circuit A")
HOTLAP = WaitingDrive("assetto_corsa", "Hotlap", "Circuit B")


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    paths.ensure()
    return paths


def record(paths: Paths, uid: str, ending: str = ".f1raw.zst") -> Path:
    file = paths.raw_dir / f"2026-01-01T10-00-00_{uid}{ending}"
    file.touch()
    return file


def test_nothing_waits(paths: Paths) -> None:
    assert (read_waiting(paths), count_waiting(paths)) == ({}, [])
    set_waiting(paths, "1", None)
    assert not waiting_path(paths).exists()


def test_the_drives_are_counted_by_type(paths: Paths) -> None:
    for uid, drive in (("1", RACE), ("2", HOTLAP), ("3", RACE), ("3", RACE)):
        record(paths, uid, ".f1raw" if uid == "1" else ".f1raw.zst")
        set_waiting(paths, uid, drive)
    assert read_waiting(paths) == {"1": RACE, "2": HOTLAP, "3": RACE}
    assert count_waiting(paths) == [
        {"game": "assetto_corsa", "session_type_name": "Hotlap", "drives": 1},
        {"game": "assetto_corsa", "session_type_name": "Race", "drives": 2},
    ]
    set_waiting(paths, "2", None)
    assert [found["drives"] for found in count_waiting(paths)] == [2]


def test_a_deleted_or_processed_drive_is_not_counted(paths: Paths) -> None:
    for uid in ("1", "2", "3"):
        file = record(paths, uid)
        set_waiting(paths, uid, RACE)
    file.unlink()
    layout.session_dir(paths, "2").mkdir()
    assert [found["drives"] for found in count_waiting(paths)] == [1]


@pytest.mark.parametrize("text", ["", "[]", "[{", '{"1": 5}', '{"1": {"game": "x"}}'])
def test_a_damaged_list_counts_as_empty_and_can_be_written_again(paths: Paths, text: str) -> None:
    record(paths, "1")
    waiting_path(paths).write_text(text, encoding="utf-8")
    assert count_waiting(paths) == []
    set_waiting(paths, "1", RACE)
    assert read_waiting(paths) == {"1": RACE}


def test_a_write_that_fails_leaves_the_list_as_it_was(paths: Paths, monkeypatch) -> None:
    set_waiting(paths, "1", RACE)

    def fail(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        set_waiting(paths, "2", HOTLAP)
    assert read_waiting(paths) == {"1": RACE}
