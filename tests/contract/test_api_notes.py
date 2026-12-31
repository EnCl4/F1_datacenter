"""Feature 009, T3 -- the routes of the notes (design 4.5). Every drive is invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rdc.config import Paths
from rdc.store.lock import write_lock
from rdc.store.notes import Note, add_note, read_notes
from tests.contract.test_api_pages import Library


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(Paths(tmp_path))


def note(uid: str, started_at: str, **change: object) -> Note:
    values = {"track_id": 11, "session_type": 10, "duration_s": 600.5, "full_laps": 7}
    return Note(session_uid=uid, started_at=started_at, **(values | change))


def remove(library: Library, uid: str, status: int = 200):
    response = library.client.delete(f"/api/deleted-drives/{uid}")
    assert response.status_code == status, response.text
    return response.json()


def test_a_library_without_notes(library: Library) -> None:
    assert library.get("/deleted-drives") == {"items": []}


def test_the_notes_come_newest_first_with_their_names(library: Library) -> None:
    add_note(library.paths, note("1", "2026-10-24T14:19:04Z"))
    add_note(library.paths, note("3", "2026-11-02T08:00:00+00:00", track_id=99, session_type=99))
    add_note(library.paths, note("2", "2026-10-24T16:00:00+00:00", track_id=16, session_type=13))
    items = library.get("/deleted-drives")["items"]
    assert [i["session_uid"] for i in items] == ["3", "2", "1"]
    assert items[2] == {
        "session_uid": "1",
        "started_at": "2026-10-24T14:19:04Z",
        "game": "f1_23",
        "track_id": 11,
        "track_name": "Monza",
        "session_type": 10,
        "session_type_name": "Race",
        "duration_s": 600.5,
        "full_laps": 7,
    }
    assert (items[1]["track_name"], items[1]["session_type_name"]) == ("Interlagos", "Time Trial")
    assert items[0]["track_name"] == "unknown track 99"


def test_a_note_of_assetto_corsa_brings_its_names(library: Library) -> None:
    add_note(library.paths, note(
        "1", "2026-10-24T14:19:04Z", track_id=1_500_000_000, session_type=0,
        track_name="Circuit - Long", session_type_name="Practice",
    ))
    [item] = library.get("/deleted-drives")["items"]
    assert (item["game"], item["track_name"], item["session_type_name"]) == (
        "assetto_corsa", "Circuit - Long", "Practice"
    )


def test_a_deleted_drive_keeps_the_name_of_its_circuit(library: Library) -> None:
    """Of Assetto Corsa. The note of an F1 23 drive is the same as before."""
    values = {"session_type": 0, "duration_s": 600.0}
    library.drive("111", {1: 90_000}, track=1_500_000_000, type_name="Practice",
                  session_values=values | {"game": "assetto_corsa", "track_name": "Mine"})
    library.drive("222", {1: 90_000}, track=11, session_values=values)
    for uid, name in (("111", "Mine"), ("222", "Circuit 11")):
        response = library.client.delete(f"/api/sessions/{uid}?confirm={name}")
        assert response.status_code == 200, response.text
    ours, theirs = json.loads((library.paths.data_dir / "deleted_drives.json").read_text("utf-8"))
    assert (ours.pop("track_name"), ours.pop("session_type_name")) == ("Mine", "Practice")
    assert ours.keys() == theirs.keys()


def test_a_drive_in_the_library_hides_its_note(library: Library) -> None:
    """R7.9: only the drive is shown and counted."""
    library.drive("111", {1: 90_000})
    add_note(library.paths, note("111", "2026-01-01T10:00:00+00:00"))
    add_note(library.paths, note("222", "2026-01-02T10:00:00+00:00"))
    assert [i["session_uid"] for i in library.get("/deleted-drives")["items"]] == ["222"]
    assert len(read_notes(library.paths)) == 2  # hidden, not removed


def test_removing_a_note(library: Library) -> None:
    add_note(library.paths, note("1", "2026-10-24T14:19:04Z"))
    add_note(library.paths, note("2", "2026-10-25T14:19:04Z"))
    assert remove(library, "1") == {"removed": True}
    assert [n.session_uid for n in read_notes(library.paths)] == ["2"]
    assert remove(library, "1", 404)["error"]["code"] == "note_not_found"


def test_nothing_is_removed_while_the_library_is_being_written(library: Library) -> None:
    add_note(library.paths, note("1", "2026-10-24T14:19:04Z"))
    with write_lock(library.paths, "a test"):
        error = remove(library, "1", 409)["error"]
    assert error["code"] == "busy"
    assert "a test" in error["message"]
    assert len(read_notes(library.paths)) == 1
    remove(library, "1")


def test_a_damaged_file_gives_a_plain_error_and_is_left_alone(library: Library) -> None:
    file = library.paths.data_dir / "deleted_drives.json"
    file.write_text("[{", encoding="utf-8")
    for body in (library.get("/deleted-drives", 500), remove(library, "1", 500)):
        assert body["error"]["code"] == "notes_unreadable"
        assert "deleted_drives.json" in body["error"]["message"]
    assert file.read_text(encoding="utf-8") == "[{"


def test_a_note_that_cannot_be_saved_is_reported(library: Library, monkeypatch) -> None:
    add_note(library.paths, note("1", "2026-10-24T14:19:04Z"))

    def fail(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    error = remove(library, "1", 500)["error"]
    assert error["code"] == "remove_failed"
    assert "disk full" in error["message"]
