"""Feature 009, design D7, D9 to D11, 4.3, 4.4 and 6 -- deleting drives of the recorder window.

This removes data for good, so most of these tests check that a drive is either fully there or
fully gone, whatever fails and whenever the process is ended. The recordings are a few hundred
packets from the committed fixture, with the session uid rewritten.

``Ended`` stands for a process that is ended: it isn't an ``Exception``, so nothing is undone
and only what is on the disk counts. The tests at the end kill real processes.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

import rdc
from rdc.capture.rawlog import Record
from rdc.capture.status import STATE_RECORDING, RecorderStatus, SessionStatus, write_status
from rdc.cli.main import main
from rdc.config import Paths
from rdc.ingest import recorded
from rdc.ingest.compress import compress_log
from rdc.ingest.pipeline import run_ingest
from rdc.store import catalog, delete, journal, layout, notes
from rdc.store.delete import DeleteError, delete_session, delete_window_drives
from rdc.store.lock import write_lock
from rdc.store.notes import FIELDS, Note, notes_path, read_notes
from tests.integration.test_ingest_child import A, B, C, name_of, write_log

REPO = Path(__file__).parents[2]
THIS = "tests.integration.test_window_delete"
WINDOWS = sys.platform == "win32"

EARLIER, FIRST, SECOND, OTHER, LISTED, LATER = 8, 12, 13, 14, 20, 21
"""Hours: a recording of an earlier window, those of this one, the question, one after it."""


def at(hour: int) -> float:
    return datetime(2026, 9, 4, hour, tzinfo=UTC).timestamp()


SINCE = at(FIRST) - 0.4  # the window opened in the second before


@pytest.fixture(scope="module")
def short(records: list[Record]) -> list[Record]:
    """A drive of 5 full laps in 0.3 MB: its start and its end."""
    return [*records[:150], *records[-250:]]


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


def put_drives(paths: Paths, short: list[Record]) -> None:
    """A with two recordings, the first of them also compressed, and B with one."""
    compress_log(write_log(paths, A, FIRST, short[:200]), remove_original=False)
    write_log(paths, A, SECOND, short[200:])
    write_log(paths, B, OTHER, short)


@pytest.fixture(params=["new", "processed"])
def store(request, paths: Paths, short: list[Record]) -> Paths:
    put_drives(paths, short)
    if request.param == "processed":
        run_ingest(paths, compress_logs=False)
        assert in_library(paths) == [A, B]
    return paths


@pytest.fixture
def new(paths: Paths, short: list[Record]) -> Paths:
    put_drives(paths, short)
    return paths


def in_library(paths: Paths) -> list[str]:
    return list(layout.readable_session_dirs(paths))


def files(paths: Paths, uid: str = "") -> dict[str, str]:
    """Everything about a drive on the disk, hidden or not: name -> digest."""
    return {
        path.relative_to(paths.data_dir).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in (paths.raw_dir, paths.sessions_dir)
        for path in folder.rglob("*")
        if path.is_file() and uid in path.as_posix()
    }


def noted(paths: Paths) -> list[str]:
    return [note.session_uid for note in read_notes(paths)]


def run(paths: Paths, *uids: str, **options) -> list[dict]:
    lines: list[dict] = []
    options = {"listed": at(LISTED), **options}
    delete_window_drives(paths, SINCE, uids, lines.append, **options)
    return lines


def results(paths: Paths, *uids: str, **options) -> dict[str, dict]:
    return {line["session_uid"]: line for line in run(paths, *uids, **options)
            if "session_uid" in line}  # fmt: skip


def refused(paths: Paths, uid: str, reason: str, **options) -> None:
    """Nothing at all has changed, and the driver reads why."""
    before, had = files(paths), noted(paths)
    line = results(paths, uid, **options)[uid]
    assert line["deleted"] is False
    assert reason in line["reason"], line["reason"]
    assert "\\" not in line["reason"] and "/" not in line["reason"]  # no paths
    assert files(paths) == before and noted(paths) == had
    assert not journal.is_pending(paths)


# ---------------------------------------------------------------- it deletes what was chosen


def test_exactly_the_chosen_drive_goes(store: Paths) -> None:
    other, was_there = files(store, B), in_library(store)
    assert run(store, A) == [{"working": True}, {"session_uid": A, "deleted": True}]
    assert files(store, A) == {} and files(store, B) == other
    assert in_library(store) == [uid for uid in was_there if uid != A]
    assert not journal.is_pending(store)
    [note] = read_notes(store)
    assert note.session_uid == A and note.full_laps == 5

    run_ingest(store, force=True, compress_logs=False)
    assert in_library(store) == [B], "it came back"


def test_every_drive_and_one_line_for_each(store: Paths) -> None:
    lines = run(store, B, A, B)
    assert [line.get("session_uid") for line in lines] == [None, B, A]
    assert files(store) == {} and sorted(noted(store)) == [A, B]


def test_a_failure_does_not_stop_the_others(new: Paths) -> None:
    done = results(new, C, "not a uid", B)
    assert [line["deleted"] for line in done.values()] == [False, False, True]
    assert files(new, B) == {} and files(new, A)


def test_a_compressed_drive_of_the_library(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short)
    run_ingest(paths)
    assert [p.suffix for p in layout.raw_logs(paths)] == [".zst"]
    assert results(paths, A)[A] == {"session_uid": A, "deleted": True}
    assert files(paths) == {} and noted(paths) == [A]


# ---------------------------------------------------------------- it refuses


def test_drives_of_an_earlier_window_and_unknown_ones(new: Paths, short) -> None:
    """R4.3."""
    write_log(new, C, EARLIER, short)
    for uid in (C, "15555555555555555555", "1111", ""):
        refused(new, uid, "This window didn't record it.")


def test_a_drive_that_is_kept_permanently(store: Paths) -> None:
    """R4.4."""
    catalog.set_starred(store, A, True)
    refused(store, A, "It is marked to be kept permanently.")
    layout.starred_path(store).write_text(f'["{A}", damaged', encoding="utf-8")
    refused(store, A, "It is marked to be kept permanently.")


def test_a_drive_marked_at_the_last_moment(store: Paths, monkeypatch) -> None:
    """The open library doesn't take the lock for that."""
    real = notes.add_note

    def add(paths, note):
        catalog.set_starred(paths, A, True)
        return real(paths, note)

    monkeypatch.setattr(delete, "add_note", add)
    refused(store, A, "It is marked to be kept permanently.")


def test_a_drive_that_another_window_records(new: Paths) -> None:
    write_status(new.status_path, RecorderStatus(
        state=STATE_RECORDING, since=at(LISTED),
        session=SessionStatus(A, track_id=16, session_type=10, current_lap=3, started_late=False),
    ))  # fmt: skip
    refused(new, A, "It is being recorded right now.")
    assert results(new, B)[B]["deleted"]


def test_more_was_recorded_after_the_question(store: Paths, short) -> None:
    """Also when that window is closed again, so that nothing is being recorded now."""
    write_log(store, A, LATER, short)
    refused(store, A, "More of it was recorded after you were asked.")


def test_more_is_recorded_while_it_is_deleted(store: Paths, short, monkeypatch) -> None:
    real, later = notes.add_note, store.raw_dir / name_of(A, LATER)
    before = files(store)

    def add(paths, note):
        later.write_bytes(b"the first packets")
        return real(paths, note)

    monkeypatch.setattr(delete, "add_note", add)
    line = results(store, A)[A]
    assert (line["deleted"], line["reason"]) == (
        False, "More of it was recorded after you were asked.")  # fmt: skip
    later.unlink()
    assert files(store) == before and noted(store) == []


def test_a_library_that_does_not_say_what_it_was_built_from(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short)
    run_ingest(paths, compress_logs=False)
    (layout.session_dir(paths, A) / layout.RECORDINGS_FILE).unlink()
    refused(paths, A, "doesn't say which recordings it was made from")


def test_a_recording_that_holds_another_drive(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short)
    run_ingest(paths, compress_logs=False)
    shutil.copytree(layout.session_dir(paths, A), layout.session_dir(paths, B))
    refused(paths, A, "Its recording also holds another drive.")


def test_what_cannot_be_put_in_order_first(new: Paths) -> None:
    journal.journal_path(new).write_text("[{", encoding="utf-8")
    before = files(new)
    line = results(new, A)[A]
    assert not line["deleted"] and "couldn't be put in order" in line["reason"]
    assert files(new) == before
    assert journal.journal_path(new).read_text(encoding="utf-8") == "[{"


# ---------------------------------------------------------------- a part from an earlier window


def test_an_earlier_part_that_is_not_processed(paths: Paths, short) -> None:
    """R2.5: only the new part goes, and no note says that the drive was deleted."""
    old = write_log(paths, A, EARLIER, short[:200])
    write_log(paths, A, FIRST, short[200:])
    assert results(paths, A)[A] == {"session_uid": A, "deleted": True}
    assert list(files(paths)) == [f"raw/{old.name}"] and noted(paths) == []


def test_an_earlier_part_that_is_in_the_library(paths: Paths, short) -> None:
    old = write_log(paths, A, EARLIER, short)
    run_ingest(paths, compress_logs=False)
    before = files(paths)
    write_log(paths, A, FIRST, short[200:])
    assert results(paths, A)[A]["deleted"]
    assert files(paths) == before and noted(paths) == []

    old.unlink()  # pruned: then the library is all there is of it
    before = files(paths)
    write_log(paths, A, FIRST, short[200:])
    assert results(paths, A)[A]["deleted"]
    assert files(paths) == before and noted(paths) == []


def test_an_earlier_part_processed_together_with_the_new_one(paths: Paths, short) -> None:
    """D10."""
    write_log(paths, A, EARLIER, short[:200])
    write_log(paths, A, FIRST, short[200:])
    run_ingest(paths, compress_logs=False)
    refused(paths, A, "You can delete it in the library.")
    assert delete_session(paths, A, "Interlagos").has_note
    assert files(paths) == {} and noted(paths) == [A]


def test_an_earlier_part_that_the_library_does_not_know(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short)
    run_ingest(paths, compress_logs=False)
    old = write_log(paths, A, EARLIER, short)
    assert results(paths, A)[A]["deleted"]
    assert list(files(paths)) == [f"raw/{old.name}"] and noted(paths) == []


# ---------------------------------------------------------------- the note


def by_window(paths: Paths) -> None:
    assert results(paths, A)[A]["deleted"]


def by_command(paths: Paths) -> None:
    assert main(["delete", A, "--confirm", "Interlagos", "--data-dir", str(paths.data_dir)]) == 0


def by_page(paths: Paths) -> None:
    from fastapi.testclient import TestClient

    from rdc.api.main import create_app

    answer = TestClient(create_app(paths)).delete(f"/api/sessions/{A}?confirm=Interlagos")
    assert answer.status_code == 200
    assert answer.json().keys() == {"deleted", "session_uid", "removed", "left_behind"}


def test_the_note_is_the_same_in_every_way(tmp_path: Path, short) -> None:
    """R7.1, also before and after processing, and for every state of the recordings."""

    def without(paths: Paths) -> None: ...

    def processed(paths: Paths) -> None:
        run_ingest(paths, compress_logs=False)

    def compressed(paths: Paths) -> None:
        for log in layout.raw_logs(paths):
            compress_log(log)

    def both(paths: Paths) -> None:
        run_ingest(paths)

    def first_part_only(paths: Paths) -> None:
        second = paths.raw_dir / name_of(A, SECOND)
        second.rename(paths.data_dir / "aside")
        run_ingest(paths, compress_logs=False)
        (paths.data_dir / "aside").rename(second)

    found = {}
    for prepare in (without, processed, compressed, both, first_part_only):
        for way in (by_window, by_command, by_page):
            if way is not by_window and prepare in (without, compressed):
                continue  # those two only know the library
            paths = Paths(tmp_path / f"{prepare.__name__}-{way.__name__}")
            paths.ensure()
            write_log(paths, A, FIRST, short[:200])
            write_log(paths, A, SECOND, short[200:])
            prepare(paths)
            way(paths)
            assert files(paths) == {}
            found[prepare.__name__, way.__name__] = json.loads(notes_path(paths).read_text())
    assert len(found) == 11
    [note] = found["without", "by_window"]
    assert all(other == [note] for other in found.values()), found
    assert note.keys() == {
        "session_uid", "started_at", "track_id", "session_type", "duration_s", "full_laps"
    }  # fmt: skip
    assert note["started_at"] == "2026-09-04T12:00:00Z"
    assert (note["track_id"], note["session_type"], note["full_laps"]) == (16, 10, 5)


def test_no_note_without_a_full_lap(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short[:150])
    assert results(paths, A)[A] == {"session_uid": A, "deleted": True}
    write_log(paths, A, FIRST, short[:150])
    run_ingest(paths, compress_logs=False)
    assert not delete_session(paths, A, "Interlagos").has_note
    assert files(paths) == {} and not notes_path(paths).exists()


def test_a_drive_that_has_a_note_keeps_that_one(new: Paths, monkeypatch) -> None:
    """From a part that was deleted before. It isn't this deletion's to take back."""
    old = Note(A, "2026-09-04T06:00:00Z", 16, 10, 60.0, 1)
    notes.add_note(new, old)
    before = files(new)
    with monkeypatch.context() as patch:
        patch.setattr(journal, "make_final", fail)
        assert not results(new, A)[A]["deleted"]
    assert files(new) == before and read_notes(new) == [old]
    assert results(new, A)[A]["deleted"]
    assert read_notes(new) == [old]


def test_damaged_notes_refuse_every_deletion(paths: Paths, short) -> None:
    write_log(paths, A, FIRST, short)
    write_log(paths, B, OTHER, short[:150])  # it would need no note
    run_ingest(paths, compress_logs=False)
    notes_path(paths).write_text("[", encoding="utf-8")
    before = files(paths)
    for uid in (A, B):
        line = results(paths, uid)[uid]
        assert not line["deleted"] and "deleted_drives.json is damaged" in line["reason"]
        with pytest.raises(DeleteError) as exc:
            delete_session(paths, uid, "Interlagos")
        assert exc.value.code == "notes_unreadable"
    assert files(paths) == before and notes_path(paths).read_text() == "["


def test_the_command_says_that_a_note_stays(paths: Paths, short, capsys) -> None:
    write_log(paths, A, FIRST, short)
    write_log(paths, B, OTHER, short[:150])
    run_ingest(paths, compress_logs=False)
    by_command(paths)
    assert "a note of the drive stays in the calendar" in capsys.readouterr().out
    main(["delete", B, "--confirm", "Interlagos", "--data-dir", str(paths.data_dir)])
    assert "a note" not in capsys.readouterr().out


# ---------------------------------------------------------------- every step fails in turn


class Ended(BaseException):
    """The process is ended here."""


def fail(*_args, **_kwargs):
    raise OSError(28, "No space left on device", r"C:\a\very\long\path")


class Steps:
    """Counts everything that changes a file, and stops at one of them."""

    def __init__(self, monkeypatch, stop_at: int, error: Callable[[], BaseException]) -> None:
        self.count, self.stop_at, self.error = 0, stop_at, error
        self.names: list[str] = []
        self.on = False
        for owner, name in (
            (os, "fsync"), (os, "replace"), (Path, "rename"), (Path, "unlink"), (shutil, "rmtree"),
        ):  # fmt: skip
            monkeypatch.setattr(owner, name, self._watched(name, getattr(owner, name)))

    def _watched(self, name: str, real):
        def step(*args, **kwargs):
            if not self.on:
                return real(*args, **kwargs)
            self.names.append(f"{name} {Path(str(args[0])).name}")
            self.count += 1
            if self.count - 1 == self.stop_at:
                if name == "rmtree":  # half of it is gone already
                    next(Path(args[0]).iterdir()).unlink()
                raise self.error()
            return real(*args, **kwargs)

        return step


def stop_everywhere(store: Paths, tmp_path: Path, monkeypatch, error, check, act) -> list[str]:
    """Do ``act`` on copies of the store, stopped at the first step, at the second, and so on.
    Returns the names of all steps."""
    for stop_at in range(100):
        copy = Paths(tmp_path / f"stop-{stop_at}")
        shutil.copytree(store.data_dir, copy.data_dir)
        with monkeypatch.context() as patch:
            steps = Steps(patch, stop_at, error)
            steps.on = True
            try:
                answer = act(copy)
            except Ended:
                answer = None
            steps.on = False
        if steps.count <= stop_at:
            return steps.names
        check(copy, answer, steps.names[-1])
        shutil.rmtree(copy.data_dir)
    raise AssertionError("it never ends")


def there_or_gone(paths: Paths, before: dict[str, str]) -> bool:
    """True if the drive A is whole and has no note, False if it is gone and has one."""
    after = files(paths, A)
    if after:
        assert after == before
        assert noted(paths) == []
    else:
        assert noted(paths) == [A]
    assert not journal.is_pending(paths)
    return bool(after)


@pytest.mark.parametrize("way", ["window", "library"])
def test_a_step_that_fails(store: Paths, tmp_path, monkeypatch, way: str) -> None:
    """Design 6: before the deletion counts, all is undone; after it, the rest is hidden."""
    if way == "library" and not in_library(store):
        pytest.skip("it isn't in the library")
    monkeypatch.setattr(delete, "RENAME_FOR_SECONDS", 0.0)
    before, other = files(store, A), files(store, B)
    outcomes = []

    def act(paths: Paths) -> dict:
        if way == "window":
            return results(paths, A)[A]
        try:
            delete_session(paths, A, "Interlagos")
        except DeleteError as exc:
            assert ("nothing was deleted" in exc.message) == (exc.code != "partial_delete")
            deleted = exc.code == "partial_delete"
            assert bool(exc.report and exc.report.left_behind) == deleted
            return {"deleted": deleted, "reason": exc.reason}
        return {"deleted": True}

    def check(paths: Paths, answer: dict, step: str) -> None:
        assert files(paths, B) == other
        if answer["deleted"]:
            assert A not in in_library(paths) and not delete.raw_logs_for(paths, A)
            assert noted(paths) == [A]
            if "reason" in answer and way == "window":
                assert "couldn't be removed yet" in answer["reason"]
            layout.recover(paths)  # the next start removes what stayed behind
            assert not there_or_gone(paths, before)
        else:
            assert there_or_gone(paths, before), step  # at once, not only after a recovery
            assert "No space left" in answer["reason"] and "\\" not in answer["reason"]
        outcomes.append(answer["deleted"])

    names = stop_everywhere(
        store, tmp_path, monkeypatch, lambda: OSError(28, "No space left on device"), check, act
    )
    assert sorted(outcomes) == outcomes, "a step after the deletion counted undid it"
    # Three recordings and perhaps a folder, each renamed and then removed.
    moves = 4 if in_library(store) else 3
    assert sum(name.startswith("rename ") for name in names) == moves
    assert outcomes.count(False) >= moves + 4 and outcomes.count(True) >= moves


def test_ended_at_every_step(store: Paths, tmp_path, monkeypatch) -> None:
    """Between any two steps, and in the middle of removing a folder."""
    before, other = files(store, A), files(store, B)
    whole = []

    def check(paths: Paths, _answer, step: str) -> None:
        layout.recover(paths)
        whole.append(there_or_gone(paths, before))
        assert files(paths, B) == other, step

    names = stop_everywhere(store, tmp_path, monkeypatch, Ended, check, lambda p: run(p, A))
    assert whole == sorted(whole, reverse=True)
    assert True in whole and False in whole and len(whole) == len(names)


def test_the_recovery_is_ended_too(store: Paths, tmp_path, monkeypatch) -> None:
    before = files(store, A)
    for moment in ("make_final", "finish"):  # to be undone, and to be finished
        broken = Paths(tmp_path / moment)
        shutil.copytree(store.data_dir, broken.data_dir)
        with monkeypatch.context() as patch:
            patch.setattr(journal, moment, lambda *_: (_ for _ in ()).throw(Ended()))
            with pytest.raises(Ended):
                run(broken, A)
        assert journal.is_pending(broken) and not delete.raw_logs_for(broken, A)

        def check(paths: Paths, _answer, step: str, moment=moment) -> None:
            layout.recover(paths)
            assert there_or_gone(paths, before) == (moment == "make_final"), step

        stop_everywhere(
            broken, tmp_path / f"{moment}-copies", monkeypatch, Ended, check, layout.recover
        )


def test_the_next_processing_recovers_also_without_any_recording(paths: Paths, short) -> None:
    """The only drive is hidden at that moment, so it looks as if there were nothing to do."""
    write_log(paths, A, FIRST, short)
    before = files(paths, A)
    end_at_rename(paths)
    assert layout.raw_logs(paths) == [] and noted(paths) == [A]
    run_ingest(paths, compress_logs=False)
    assert in_library(paths) == [A] and noted(paths) == []
    assert files(paths).items() >= before.items()


def end_at_rename(paths: Paths) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(journal, "make_final", lambda *_: (_ for _ in ()).throw(Ended()))
        with pytest.raises(Ended):
            run(paths, A)


def test_what_cannot_be_put_back_is_said_and_comes_back_later(store: Paths, monkeypatch) -> None:
    before = files(store, A)
    real = Path.rename

    def rename(self, target):
        if "deleting" in self.name or self.name.endswith(".deleted"):
            raise OSError(5, "Input/output error")
        return real(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(journal, "make_final", fail)
        patch.setattr(Path, "rename", rename)
        line = results(store, A)[A]
        assert not line["deleted"] and "comes back the next time" in line["reason"]
        # Until then nothing else is deleted: the first drive has to be whole again.
        assert not results(store, B)[B]["deleted"]
    assert not delete.raw_logs_for(store, A)
    layout.recover(store)
    assert there_or_gone(store, before)


def test_what_was_left_behind_does_not_block_a_later_deletion(new: Paths, short) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(journal, "finish", lambda _paths, d: [move[1] for move in d.moves])
        line = results(new, A)[A]
    assert line["deleted"] and f"{name_of(A, FIRST)}.deleted" in line["reason"]
    write_log(new, A, FIRST, short)
    assert results(new, A)[A] == {"session_uid": A, "deleted": True}
    assert files(new, A) == {} and not journal.is_pending(new)


@pytest.mark.parametrize(
    "text",
    ["{", "[1]", '[{"session_uid": "1"}]', "null",
     '[{"session_uid": "1", "final": true, "adds_note": false, "moves": [["raw/a", "raw/a"]]}]',
     '[{"session_uid": "1", "final": true, "adds_note": false,'
     ' "moves": [["raw/a", "../a.deleted"]]}]',
     '[{"session_uid": "1", "final": 1, "adds_note": false, "moves": []}]'],
)  # fmt: skip
def test_a_damaged_journal_changes_nothing(new: Paths, text: str) -> None:
    """A guess could remove what nobody chose."""
    (new.raw_dir / "a").write_bytes(b"x")
    (new.data_dir / "a.deleted").write_bytes(b"x")
    journal.journal_path(new).write_text(text, encoding="utf-8")
    before = files(new)
    with pytest.raises(OSError, match="is damaged"):
        layout.recover(new)
    assert files(new) == before and (new.data_dir / "a.deleted").exists()
    assert journal.journal_path(new).read_text(encoding="utf-8") == text


def test_hidden_files_from_before_this_feature_are_left_alone(new: Paths) -> None:
    (new.raw_dir / "old.f1raw.deleted").write_bytes(b"x")
    (new.sessions_dir / ".deleting-9").mkdir()
    layout.recover(new)
    assert (new.raw_dir / "old.f1raw.deleted").exists()
    assert (new.sessions_dir / ".deleting-9").exists()


# ---------------------------------------------------------------- real processes


def command(paths: Paths, *uids: str, listed: float | None = None) -> list[str]:
    return [
        sys.executable, "-m", "rdc.cli.main", "window", "delete",
        "--since", str(int(SINCE)), "--listed", str(listed or at(LISTED)), *uids,
        "--data-dir", str(paths.data_dir),
    ]  # fmt: skip


class Process:
    """A command as the recorder window starts it: with a stdin that stays open."""

    def __init__(self, command: list[str]) -> None:
        self.proc = subprocess.Popen(
            command,
            cwd=REPO,
            env={**os.environ, "PYTHONPATH": str(Path(rdc.__file__).parents[1])},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.lines: queue.Queue[dict | None] = queue.Queue()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(json.loads(line))  # nothing else may be there
        self.lines.put(None)

    def __enter__(self) -> Process:
        return self

    def __exit__(self, *_exc) -> None:
        self.proc.kill()
        self.proc.wait(30)
        self._reader.join(10)
        for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            pipe.close()


HOLD = "import sys, time; f = open(sys.argv[1], 'rb'); print('true', flush=True); time.sleep(60)"


@pytest.mark.skipif(not WINDOWS, reason="only Windows refuses to rename an open file")
@pytest.mark.parametrize("hour", [FIRST, SECOND])
def test_a_recording_open_in_another_program(store: Paths, hour: int) -> None:
    """R4.2: the first recording or the last one, and the other drive still goes."""
    before = files(store, A)
    held = store.raw_dir / name_of(A, hour)
    with Process([sys.executable, "-c", HOLD, str(held)]) as holder:
        assert holder.lines.get(timeout=10) is True
        with Process(command(store, A, B)) as deleting:
            said = [deleting.lines.get(timeout=20) for _ in range(4)]
            assert deleting.proc.wait(10) == 3
        assert said == [
            {"working": True},
            {"session_uid": A, "deleted": False,
             "reason": "It couldn't be deleted: it is open in another program."},
            {"session_uid": B, "deleted": True},
            None,
        ]  # fmt: skip
        assert files(store, A) == before and files(store, B) == {}
        assert noted(store) == [B] and not journal.is_pending(store)
    assert results(store, A)[A]["deleted"]


def test_it_waits_five_seconds_for_the_library(store: Paths) -> None:
    with write_lock(store, "ingest"):
        before = files(store)
        with Process(command(store, A)) as deleting:
            assert "ingest" in deleting.lines.get(timeout=20)["waiting"]
            time.sleep(5)
            assert deleting.lines.empty() and files(store) == before
            deleting.proc.kill()  # "Keep everything"
            deleting.proc.wait(10)
        assert files(store) == before and noted(store) == [] and not journal.is_pending(store)
    with Process(command(store, A)) as deleting:
        assert deleting.lines.get(timeout=20) == {"working": True}
        assert deleting.lines.get(timeout=20) == {"session_uid": A, "deleted": True}
        assert deleting.lines.get(timeout=20) is None and deleting.proc.wait(10) == 0


def test_it_goes_on_when_the_library_is_done(store: Paths) -> None:
    said: list[tuple[float, dict]] = []
    holding = write_lock(store, "ingest")
    holding.__enter__()
    before = files(store)
    worker = threading.Thread(target=lambda: delete_window_drives(
        store, SINCE, [A], lambda line: said.append((time.monotonic(), line)), listed=at(LISTED)
    ))  # fmt: skip
    worker.start()
    time.sleep(0.6)
    assert [list(line) for _, line in said] == [["waiting"]]
    holding.__exit__(None, None, None)
    while len(said) < 2:
        time.sleep(0.005)
    assert said[1][1] == {"working": True}
    time.sleep(delete.BUTTON_GONE_AFTER_SECONDS - 0.2)
    assert files(store) == before  # the window has time to drop its button
    worker.join(10)
    assert said[2][1] == {"session_uid": A, "deleted": True} and len(said) == 3


def test_a_library_that_stays_busy(store: Paths) -> None:
    before = files(store)
    start = time.monotonic()
    with write_lock(store, "ingest"):
        lines = run(store, A, B, lock_for_s=1.0)
    assert 1.0 <= time.monotonic() - start < 3
    assert "waiting" in lines[0] and [line.get("session_uid") for line in lines] == [None, A, B]
    assert all("still busy" in line["reason"] for line in lines[1:])
    assert files(store) == before and noted(store) == [] and not journal.is_pending(store)


def test_the_command_ends_when_the_window_is_gone(store: Paths) -> None:
    before = files(store)
    with write_lock(store, "ingest"):
        with Process(command(store, A)) as deleting:
            assert "waiting" in deleting.lines.get(timeout=20)
            deleting.proc.stdin.close()
            assert deleting.proc.wait(5) == 9
    assert files(store) == before


KILLS = 60


def _delete_when_told(data_dir: str) -> None:
    """What the command does, with everything loaded before, so that the time of the kill counts
    from the first step."""
    paths = Paths(Path(data_dir))
    recorded.whole_drive(paths, A)
    print(json.dumps("ready"), flush=True)
    sys.stdin.readline()
    delete_window_drives(
        paths, SINCE, [A, B], lambda line: print(json.dumps(line), flush=True), listed=at(LISTED)
    )
    print(json.dumps("done"), flush=True)
    time.sleep(60)


def test_killed_at_many_moments(tmp_path: Path, short) -> None:
    """R4.1: a real process, killed from outside while it deletes two drives. Half of the times
    they are in the library."""
    stores = []
    for kind in ("new", "processed"):
        base = Paths(tmp_path / kind)
        base.ensure()
        put_drives(base, short)
        if kind == "processed":
            run_ingest(base, compress_logs=False)
        stores.append((base, files(base, A), files(base, B)))

    def delete_and_kill(number: int, after: float | None) -> tuple[float, tuple[bool, bool]]:
        base, *before = stores[number % 2]
        paths = Paths(tmp_path / f"kill-{number}")
        shutil.copytree(base.data_dir, paths.data_dir)
        with Process([sys.executable, "-m", THIS, str(paths.data_dir)]) as deleting:
            assert deleting.lines.get(timeout=30) == "ready"
            start = time.perf_counter()
            deleting.proc.stdin.write(b"go\n")
            deleting.proc.stdin.flush()
            if after is None:
                while deleting.lines.get(timeout=30) != "done":
                    pass
            else:
                while time.perf_counter() - start < after:
                    time.sleep(0.0005)
            took = time.perf_counter() - start
        layout.recover(paths)
        # Each drive is whole without a note, or gone with one.
        found = [files(paths, uid) for uid in (A, B)]
        for uid, left, was in zip((A, B), found, before, strict=True):
            assert left in ({}, was), f"half of {uid} after {after}: {sorted(left)}"
            assert (uid in noted(paths)) == (not left)
        assert not journal.is_pending(paths)
        shutil.rmtree(paths.data_dir)
        return took, (bool(found[0]), bool(found[1]))

    # The first one of each kind only warms up the disk cache.
    whole = [delete_and_kill(number, None)[0] for number in range(4)][2:]
    moments = [whole[number % 2] * 1.2 * number / KILLS for number in range(KILLS)]
    with ThreadPoolExecutor(3) as pool:
        ends = [end for _, end in pool.map(delete_and_kill, range(KILLS), moments)]
    print(f"\n{KILLS} kills in {whole[0]:.2f} and {whole[1]:.2f} s of work: "
          + ", ".join(f"{ends.count(e)} x {e}" for e in sorted(set(ends))))  # fmt: skip
    assert set(ends) <= {(True, True), (False, True), (False, False)}
    assert (True, True) in ends and (False, False) in ends


def test_the_note_has_the_values_of_the_list(new: Paths) -> None:
    """What the driver reads in the question is what the note says."""
    listed = {drive.session_uid: drive.to_dict() for drive in recorded.drives_since(new, SINCE)}
    run(new, A, B)
    for note in read_notes(new):
        # The names are only in a note of Assetto Corsa (feature 012).
        values = {name: v for name, v in asdict(note).items() if v is not None}
        assert values.keys() == FIELDS and listed[note.session_uid].items() >= values.items()


if __name__ == "__main__":
    _delete_when_told(sys.argv[1])
