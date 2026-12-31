"""Feature 009, T3 -- the notes of deleted drives (design 4.4). Every note is invented."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from rdc.config import Paths
from rdc.ingest.pipeline import run_ingest
from rdc.store import notes as store
from rdc.store.notes import Note, NotesUnreadable, add_note, read_notes, remove_note
from tests.conftest import FIXTURE_LOG_NAME

NOTE = Note("111", "2026-10-24T14:19:04Z", 16, 10, 5959.1, 71)
ASSETTO_CORSA = Note(
    "333", "2026-10-26T09:00:00Z", 1_500_000_000, 0, 60.5, 2, "Circuit - Long", "Practice"
)
OTHER = Note("222", "2026-10-25T09:00:00+00:00", 11, 13, 120, 1)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    paths.ensure()
    return paths


def file(paths: Paths) -> Path:
    return paths.data_dir / "deleted_drives.json"


def test_without_a_file_there_are_no_notes(paths: Paths) -> None:
    assert read_notes(paths) == []
    assert remove_note(paths, "111") is False
    assert not file(paths).exists()


def test_a_note_holds_only_what_the_glossary_lists(paths: Paths) -> None:
    assert add_note(paths, NOTE) is True
    assert json.loads(file(paths).read_text(encoding="utf-8")) == [
        {
            "session_uid": "111",
            "started_at": "2026-10-24T14:19:04Z",
            "track_id": 16,
            "session_type": 10,
            "duration_s": 5959.1,
            "full_laps": 71,
        }
    ]
    assert read_notes(paths) == [NOTE]


def test_a_note_of_assetto_corsa_holds_its_names(paths: Paths) -> None:
    add_note(paths, NOTE)
    [old] = json.loads(file(paths).read_text(encoding="utf-8"))
    add_note(paths, ASSETTO_CORSA)
    assert read_notes(paths) == [NOTE, ASSETTO_CORSA]
    first, second = json.loads(file(paths).read_text(encoding="utf-8"))
    assert first == old, "an old note stays as it was"
    assert (second["track_name"], second["session_type_name"]) == ("Circuit - Long", "Practice")


def test_the_same_drive_has_one_note(paths: Paths) -> None:
    add_note(paths, NOTE)
    before = file(paths).read_bytes()
    assert add_note(paths, replace(NOTE, full_laps=3)) is False
    assert file(paths).read_bytes() == before


def test_a_note_is_removed_and_the_others_stay(paths: Paths) -> None:
    add_note(paths, NOTE)
    add_note(paths, OTHER)
    assert remove_note(paths, "111") is True
    assert read_notes(paths) == [OTHER]
    assert remove_note(paths, "111") is False


def entry(**change: object) -> str:
    return json.dumps([store._entry(NOTE) | change])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[{",
        "{}",
        '"notes"',
        "[1]",
        json.dumps([{"session_uid": "111"}]),
        entry(lap_time_ms=1),  # a key we would lose by writing the file again
        entry(session_uid=111),
        entry(started_at="yesterday"),
        entry(track_id="16"),
        entry(session_type=True),
        entry(duration_s=None),
        entry(full_laps=-1),
        json.dumps([asdict(ASSETTO_CORSA) | {"track_name": 5}]),
        json.dumps([asdict(ASSETTO_CORSA) | {"track_name": None}]),
        "[" + entry()[1:-1].replace("5959.1", "NaN") + "]",
        "\udcff",
    ],
)
def test_a_damaged_file_is_never_overwritten(paths: Paths, text: str) -> None:
    file(paths).write_bytes(text.encode("utf-8", "surrogateescape"))
    before = file(paths).read_bytes()
    for act in (
        lambda: read_notes(paths),
        lambda: add_note(paths, OTHER),
        lambda: remove_note(paths, "111"),
    ):
        with pytest.raises(NotesUnreadable, match=r"deleted_drives\.json"):
            act()
    assert file(paths).read_bytes() == before


def test_a_file_that_cannot_be_opened_counts_as_damaged(paths: Paths) -> None:
    file(paths).mkdir()
    with pytest.raises(NotesUnreadable):
        read_notes(paths)


@pytest.mark.parametrize(
    "bad",
    [{"started_at": ""}, {"duration_s": float("nan")}, {"full_laps": 1.5}, {"session_uid": 7}],
)
def test_a_note_that_could_not_be_read_back_is_not_written(paths: Paths, bad: dict) -> None:
    add_note(paths, NOTE)
    before = file(paths).read_bytes()
    with pytest.raises(ValueError):
        add_note(paths, replace(OTHER, **bad))
    assert file(paths).read_bytes() == before


def test_the_new_file_is_on_disk_before_it_takes_the_place(paths: Paths, monkeypatch) -> None:
    steps = []
    real_sync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (steps.append("fsync"), real_sync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (steps.append("rename"), real_replace(a, b))[1])
    add_note(paths, NOTE)
    assert steps == ["fsync", "rename"]


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_a_write_that_fails_leaves_the_file_as_it_was(paths: Paths, monkeypatch, step: str) -> None:
    add_note(paths, NOTE)
    before = file(paths).read_bytes()

    def fail(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, step, fail)
    with pytest.raises(OSError):
        add_note(paths, OTHER)
    with pytest.raises(OSError):
        remove_note(paths, "111")
    assert file(paths).read_bytes() == before
    assert [p.name for p in paths.data_dir.glob("deleted_drives*")] == ["deleted_drives.json"]


def test_a_reader_that_has_the_file_open_is_waited_for(paths: Paths, monkeypatch) -> None:
    """Windows refuses to replace a file that somebody is reading."""
    real = os.replace
    refusals = [PermissionError(), PermissionError()]

    def replace_when_free(source: Path, target: Path) -> None:
        if refusals:
            raise refusals.pop()
        real(source, target)

    monkeypatch.setattr(os, "replace", replace_when_free)
    assert add_note(paths, NOTE) is True
    assert read_notes(paths) == [NOTE]


def test_a_reader_that_never_lets_go_is_an_error(paths: Paths, monkeypatch) -> None:
    def refuse(*_args: object) -> None:
        raise PermissionError

    monkeypatch.setattr(os, "replace", refuse)
    monkeypatch.setattr(store.layout, "RENAME_FOR_SECONDS", 0.05)
    with pytest.raises(PermissionError):
        add_note(paths, NOTE)


def test_processing_again_does_not_touch_the_notes(paths: Paths, fixture_path: Path) -> None:
    """R7.10: also when `derived/` is removed and built again."""
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    add_note(paths, NOTE)
    before = file(paths).read_bytes()
    run_ingest(paths, compress_logs=False)
    run_ingest(paths, force=True, compress_logs=False)
    shutil.rmtree(paths.derived_dir)
    run_ingest(paths, compress_logs=False)
    assert file(paths).read_bytes() == before
