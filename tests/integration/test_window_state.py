"""Feature 009, design D4, D5, 4.1 and 5.4 -- drives that are left out of the processing.

From the rule alone to a real `f1dc open` whose recorder window is played by the test: it
writes the status and ``window.json``, and deletes recordings while it holds the write lock.
No window is opened, no real browser is used, and no port is a port of the real app.
"""

# ruff: noqa: F811 -- pytest passes the imported fixtures by their names

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from f1dc.capture import status as status_module
from f1dc.capture.rawlog import Record
from f1dc.capture.status import (
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    SessionStatus,
    write_status,
)
from f1dc.config import Paths
from f1dc.ingest import pipeline
from f1dc.ingest.pipeline import EXIT_OK, run_ingest
from f1dc.store import layout, window
from f1dc.store.lock import write_lock
from f1dc.store.recorder import recorder_status
from f1dc.store.window import (
    STATE_CHOOSING,
    WindowState,
    clear_window,
    left_out,
    read_window,
    window_path,
    write_window,
)
from tests.integration.test_after_drive import (  # noqa: F401 -- with fixtures
    at,
    library,
    paths,
    put,
    put_recording,
    put_session,
    recorder,
    stale,
    store,
    summary_of,
)
from tests.integration.test_ingest_child import (  # noqa: F401 -- with fixtures
    SESSION_RECORDS,
    SMALL_RECORDS,
    A,
    B,
    C,
    D,
    events_of,
    name_of,
    recordings_table,
    start,
    write_log,
)
from tests.integration.test_open import (  # noqa: F401 -- with fixtures
    SRC,
    free_port,
    launcher,
    processing_of,
    session_uids,
    until,
)
from tests.unit.test_processing import (  # noqa: F401 -- with fixtures
    END,
    START,
    event,
    fake,
    spawned,
    stays,
)


def id_of(uid: str, hour: int) -> str:
    return name_of(uid, hour).removesuffix(".f1raw")


def left(uid: str, hour: int) -> dict:
    return {"event": "left_out", "recordings": [id_of(uid, hour)]}


@pytest.fixture(scope="module")
def real(records: list[Record]) -> list[Record]:
    return records[:SESSION_RECORDS]


def in_library(paths: Paths) -> list[str]:
    return list(layout.readable_session_dirs(paths))


# ---------------------------------------------------------------- the file


def test_what_is_written_can_be_read(paths) -> None:
    write_window(paths, 1000.65, [B, A, B])
    assert read_window(paths) == WindowState(1000.65, frozenset({A, B}))
    assert json.loads(window_path(paths).read_text()) == {"opened_at": 1000.65, "unwanted": [A, B]}
    assert window_path(paths) == paths.data_dir / "window.json"

    write_window(paths, 1000.65, iter(()))
    assert read_window(paths) == WindowState(1000.65, frozenset())
    assert [p.name for p in paths.data_dir.glob("window*")] == ["window.json"]


def test_clearing_works_also_without_a_file(paths) -> None:
    clear_window(paths)
    write_window(paths, 1.0, [])
    clear_window(paths)
    assert read_window(paths) is None and not window_path(paths).exists()


@pytest.mark.parametrize(
    "text",
    [
        "", "{", "[]", "5", "null", "{}", "[" * 100_000,
        '{"opened_at": 1.0}',
        '{"unwanted": []}',
        '{"opened_at": "1", "unwanted": []}',
        '{"opened_at": true, "unwanted": []}',
        '{"opened_at": NaN, "unwanted": []}',
        '{"opened_at": 1.0, "unwanted": "12"}',
        '{"opened_at": 1.0, "unwanted": [12]}',
    ],
    ids=lambda text: text[:40],
)  # fmt: skip
def test_a_damaged_file_is_none(paths, text) -> None:
    window_path(paths).write_text(text, encoding="utf-8")
    assert read_window(paths) is None


def test_bytes_that_are_not_text_are_none(paths) -> None:
    window_path(paths).write_bytes(b"\xff\xfe\x00")
    assert read_window(paths) is None


def test_a_write_that_fails_leaves_the_old_file_and_no_error(paths, monkeypatch) -> None:
    write_window(paths, 1.0, [A])

    def refuse(*_args):
        raise PermissionError("in use")

    monkeypatch.setattr(window.os, "replace", refuse)
    write_window(paths, 1.0, [B])
    assert read_window(paths) == WindowState(1.0, frozenset({A}))


def test_a_file_that_is_in_use_for_a_moment_is_still_replaced(paths) -> None:
    """Windows refuses to replace an open file."""
    write_window(paths, 1.0, [A])
    handle = window_path(paths).open("rb")
    threading.Timer(0.05, handle.close).start()
    write_window(paths, 1.0, [B])
    assert read_window(paths) == WindowState(1.0, frozenset({B}))


def test_reading_while_it_is_written_never_fails(paths) -> None:
    write_window(paths, 1.0, [A])
    ended = threading.Event()

    def write() -> None:
        while not ended.is_set():
            write_window(paths, 1.0, [A])

    thread = threading.Thread(target=write)
    thread.start()
    try:
        assert all(read_window(paths) is not None for _ in range(500))
    finally:
        ended.set()
        thread.join()


def test_it_loads_only_the_standard_library_and_the_config() -> None:
    probe = (
        "import sys, f1dc.store.window\n"
        "print(sorted(m for m in sys.modules if m.startswith('f1dc')))\n"
        "print([m for m in ('duckdb', 'pyarrow', 'numpy', 'zstandard') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe], env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    assert done.stdout.splitlines() == [
        "['f1dc', 'f1dc.config', 'f1dc.store', 'f1dc.store.window']", "[]"
    ]


def test_the_stopped_state_is_the_one_of_the_recorder() -> None:
    assert window._STATE_STOPPED == STATE_STOPPED


# ---------------------------------------------------------------- the status


def test_a_status_that_cannot_be_read_for_a_moment_is_not_stopped(paths, monkeypatch) -> None:
    recorder(paths, STATE_CHOOSING)
    real, failures = Path.read_text, []

    def read_text(self, *args, **kwargs):
        if self == paths.status_path and len(failures) < 3:
            failures.append(True)
            raise PermissionError("being replaced")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(status_module.Path, "read_text", read_text)
    assert recorder_status(paths.status_path)["state"] == STATE_CHOOSING
    assert len(failures) == 3


def test_a_missing_old_or_broken_status_is_stopped(paths) -> None:
    assert recorder_status(paths.status_path)["state"] == STATE_STOPPED
    stale(paths, since=1.0)
    assert recorder_status(paths.status_path)["state"] == STATE_STOPPED
    paths.status_path.write_text("{", encoding="utf-8")
    assert recorder_status(paths.status_path)["state"] == STATE_STOPPED


# ---------------------------------------------------------------- the rule

OPENED = WindowState(at(10, 0.65), frozenset({A}))


@pytest.mark.parametrize("state", [STATE_LISTENING, STATE_RECORDING, "error", None])
def test_while_the_window_is_open_only_unwanted_drives_are_left_out(state) -> None:
    rule = left_out(state, OPENED)
    assert rule(A, [id_of(A, 11)])
    assert rule(A, [id_of(A, 9)]), "a part from an earlier window belongs to the same drive"
    assert not rule(B, [id_of(B, 11)])


def test_while_the_driver_chooses_all_drives_of_the_window_are_left_out() -> None:
    rule = left_out(STATE_CHOOSING, OPENED)
    assert rule(A, [id_of(A, 9)])
    assert rule(B, [id_of(B, 11)])
    assert rule(B, [id_of(B, 9), id_of(B, 11)])
    assert rule(B, [id_of(B, 10)]), "the name has whole seconds, opened_at doesn't"
    assert not rule(B, [id_of(B, 9)])
    assert not rule(B, ["copy", "not-a-time_5"])


def test_without_a_window_or_a_recorder_nothing_is_left_out() -> None:
    assert not left_out(STATE_CHOOSING, None)(A, [id_of(A, 11)])
    assert not left_out(STATE_STOPPED, OPENED)(A, [id_of(A, 11)])


# ---------------------------------------------------------------- one run


def test_only_the_unwanted_drive_is_left_out_and_not_counted(paths, real, capsys) -> None:
    write_log(paths, A, 11, real)
    write_log(paths, B, 12, real)
    recorder(paths, STATE_LISTENING, since=at(10))
    write_window(paths, at(10), [A])

    assert events_of(paths) == (
        EXIT_OK,
        [{"event": "start", "total": 1}, left(A, 11), {"event": "session", "uid": B, "done": 1}],
    )
    assert in_library(paths) == [B]
    assert (paths.raw_dir / name_of(A, 11)).exists(), "not even compressed"
    out = capsys.readouterr()
    assert f"session {A} left out while the recorder window is open" in out.out
    assert out.err == ""

    recorder(paths, STATE_STOPPED)  # window.json is still there, as after a crash
    assert events_of(paths) == (
        EXIT_OK,
        [{"event": "start", "total": 1}, {"event": "session", "uid": A, "done": 1}],
    )
    assert in_library(paths) == [A, B]


def test_f1dc_ingest_leaves_it_out_too(paths, real) -> None:
    """Without events, and also when the recording is named."""
    log = write_log(paths, A, 11, real)
    recorder(paths, STATE_LISTENING, since=at(10))
    write_window(paths, at(10), [A])
    assert run_ingest(paths) == EXIT_OK
    assert run_ingest(paths, explicit=[log]) == EXIT_OK
    assert run_ingest(paths, force=True) == EXIT_OK
    assert in_library(paths) == []
    stale(paths, since=at(10))
    assert run_ingest(paths) == EXIT_OK
    assert in_library(paths) == [A]


def test_while_choosing_the_child_leaves_out_every_drive_of_the_window(
    paths, records, real, start
) -> None:
    write_log(paths, A, 9, real)  # before the window opened
    write_log(paths, B, 11, real)
    write_log(paths, C, 12, records[:SMALL_RECORDS])
    write_window(paths, at(10, 0.5), [])
    with Window(paths, STATE_CHOOSING, since=at(10, 0.6)):
        code, events = start(paths).finish()
    assert code == EXIT_OK
    assert events == [
        left(C, 12),
        {"event": "start", "total": 1},
        {"event": "session", "uid": A, "done": 1},
        left(B, 11),
        {"event": "end", "exit_code": 0},
    ]
    assert in_library(paths) == [A]


@pytest.mark.parametrize("text", [None, "{"], ids=["missing", "damaged"])
def test_without_a_readable_window_file_nothing_is_left_out(paths, real, text) -> None:
    write_log(paths, A, 11, real)
    recorder(paths, STATE_CHOOSING, since=at(10))
    if text:
        window_path(paths).write_text(text)
    run_ingest(paths, compress_logs=False)
    assert in_library(paths) == [A]


@pytest.mark.parametrize("why", ["force", "new version"])
def test_an_unwanted_session_in_the_library_stays_as_it_is(paths, real, monkeypatch, why) -> None:
    write_log(paths, A, 9, real)
    run_ingest(paths, compress_logs=False)
    before = recordings_table(paths, A)
    write_log(paths, A, 11, real)  # it went on in this window
    recorder(paths, STATE_LISTENING, since=at(10))
    write_window(paths, at(10), [A])
    if why == "new version":
        monkeypatch.setattr(pipeline, "INGEST_VERSION", pipeline.INGEST_VERSION + "-next")

    code, events = events_of(paths, force=why == "force")

    assert code == EXIT_OK
    assert events == [
        {"event": "start", "total": 0},
        {"event": "left_out", "recordings": [id_of(A, 9), id_of(A, 11)]},
    ]
    assert recordings_table(paths, A) == before


def test_the_window_is_closed_during_a_run(paths, real, monkeypatch) -> None:
    """The drives that were still to come are left out, and the count still ends."""
    write_log(paths, A, 9, real)
    write_log(paths, B, 11, real)
    recorder(paths, STATE_LISTENING, since=at(10))
    write_window(paths, at(10), [])
    build = pipeline.ingest_recordings

    def then_close(*args, **kwargs):
        recorder(paths, STATE_CHOOSING, since=at(10))
        return build(*args, **kwargs)

    monkeypatch.setattr(pipeline, "ingest_recordings", then_close)
    assert events_of(paths)[1] == [
        {"event": "start", "total": 2},
        {"event": "session", "uid": A, "done": 1},
        left(B, 11),
        {"event": "skipped", "done": 2},
    ]
    assert in_library(paths) == [A]


def test_the_question_is_answered_during_a_run(paths, real, monkeypatch) -> None:
    """What the total left out stays out, so the count never passes it."""
    write_log(paths, A, 9, real)
    write_log(paths, B, 11, real)
    recorder(paths, STATE_CHOOSING, since=at(10))
    write_window(paths, at(10), [])
    build = pipeline.ingest_recordings

    def then_answer(*args, **kwargs):
        recorder(paths, STATE_STOPPED)
        return build(*args, **kwargs)

    monkeypatch.setattr(pipeline, "ingest_recordings", then_answer)
    assert events_of(paths)[1] == [
        {"event": "start", "total": 1},
        {"event": "session", "uid": A, "done": 1},
        left(B, 11),
    ]


# ---------------------------------------------------------------- recordings that disappear


def test_recordings_deleted_before_the_lock_was_free(paths, real, monkeypatch, capsys) -> None:
    gone = write_log(paths, A, 11, real)
    write_log(paths, A, 10, real)  # its part from an earlier window stays
    lock = pipeline.write_lock

    def delete_first(*args):
        gone.unlink()
        return lock(*args)

    monkeypatch.setattr(pipeline, "write_lock", delete_first)
    assert events_of(paths)[1] == [
        {"event": "start", "total": 1},
        {"event": "session", "uid": A, "done": 1},
    ]
    assert capsys.readouterr().err == ""


def test_a_recording_deleted_during_a_run_is_no_problem(
    paths, real, monkeypatch, capsys
) -> None:
    write_log(paths, A, 10, real)
    gone = [write_log(paths, B, 11, real), write_log(paths, C, 13, real)]
    write_log(paths, B, 12, real)  # what stays of B has to be built later
    build = pipeline.ingest_recordings

    def then_delete(*args, **kwargs):
        for path in gone:
            path.unlink(missing_ok=True)
        return build(*args, **kwargs)

    monkeypatch.setattr(pipeline, "ingest_recordings", then_delete)
    assert events_of(paths)[1] == [
        {"event": "start", "total": 3},
        {"event": "session", "uid": A, "done": 1},
        left(B, 12),
        {"event": "skipped", "done": 2},
        {"event": "skipped", "done": 3},
    ]
    assert capsys.readouterr().err == ""


# ---------------------------------------------------------------- when the library looks again


def leaves_out(uid: str, hour: int) -> str:
    return event("left_out", recordings=[id_of(uid, hour)])


def test_the_first_run_waits_for_the_choice(store, paths, library) -> None:
    put_recording(store, paths, B)
    recorder(paths, STATE_CHOOSING, since=at(10))
    it = library()
    until(lambda: not it.processing.state().running)
    stays(lambda: it.fake.runs == 0 and not it.processing.state().running and it.opened == [])

    put_session(store, paths, B)
    recorder(paths, STATE_STOPPED)
    until(lambda: it.opened == [B])
    stays(lambda: it.opened == [B] and it.fake.runs == 1)


def test_stopping_the_library_while_it_waits(paths, library) -> None:
    recorder(paths, STATE_CHOOSING, since=at(10))
    it = library()
    until(lambda: not it.processing.state().running)
    before = time.monotonic()
    it.processing.stop()
    assert time.monotonic() - before < 1
    assert it.fake.runs == 0


@pytest.mark.parametrize("first", [True, False], ids=["first run", "later run"])
def test_what_a_run_left_out_is_not_remembered_as_seen(store, paths, fake, library, first) -> None:
    """The status was too old when the library looked, and fresh when the child did: the PC
    woke up. The child leaves the drive out, and ends after the window has closed."""
    it = None
    if not first:
        it = library()
        it.first_run_done()
    fake.plan(lines=[event("start", total=7), leaves_out(B, 10)], hold=True, after=[END])
    put_recording(store, paths, B)
    runs = 1 if first else 2
    it = it or library()

    until(lambda: it.processing.state().total == 7)
    fake.plan(lines=[START, END])
    fake.go(runs)
    until(lambda: fake.runs == runs + 1)
    stays(lambda: fake.runs == runs + 1)
    assert it.processing.state().problems == ()


def test_a_recorder_seen_open_after_the_run_means_one_more(store, paths, fake, library) -> None:
    """The drive that is being recorded was left out without a word."""
    put_recording(store, paths, B)
    fake.plan(lines=[event("start", total=7)], hold=True, after=[END])
    it = library()
    until(lambda: it.processing.state().total == 7)
    recorder(paths, STATE_RECORDING, since=at(10))
    fake.plan(lines=[START, END])
    fake.go(1)
    until(lambda: not it.processing.state().running)
    stays(lambda: fake.runs == 1)
    recorder(paths, STATE_STOPPED)
    until(lambda: fake.runs == 2)


def test_a_left_out_event_of_nonsense_changes_nothing(paths, fake, library, caplog) -> None:
    fake.plan(lines=[START, event("left_out"), event("left_out", recordings=[1, None]), END])
    it = library()
    it.first_run_done()
    stays(lambda: fake.runs == 1)
    assert it.processing.state().problems == ()
    assert "ignored" not in caplog.text


# ---------------------------------------------------------------- the summary


def test_no_summary_while_choosing_then_the_newest_kept_drive_once(store, paths, library) -> None:
    it = library()
    it.first_run_done()
    recorder(paths, STATE_RECORDING, since=at(10))
    put(store, paths, B, C)  # both shown already, C the newest
    time.sleep(0.3)
    recorder(paths, STATE_CHOOSING, since=at(10))
    stays(lambda: it.opened == [] and it.nothing == [])

    layout.session_dir(paths, C).rename(paths.sessions_dir / ".deleting")
    (paths.raw_dir / name_of(C, 11)).unlink()
    recorder(paths, STATE_STOPPED)
    until(lambda: it.opened == [B])
    stays(lambda: it.opened == [B] and it.nothing == [])


def test_a_library_that_only_saw_the_choice_opens_the_summary(store, paths, library) -> None:
    """It needs ``since`` in the status of the window."""
    recorder(paths, STATE_CHOOSING, since=at(10))
    it = library()
    time.sleep(0.3)
    put(store, paths, B)
    recorder(paths, STATE_STOPPED)
    until(lambda: it.opened == [B])


def test_with_every_drive_deleted_no_summary_opens(store, paths, library) -> None:
    put(store, paths, A)  # older than the window
    it = library()
    it.first_run_done()
    recorder(paths, STATE_CHOOSING, since=at(10))
    put_recording(store, paths, B)
    time.sleep(0.3)
    (paths.raw_dir / name_of(B, 10)).unlink()
    recorder(paths, STATE_STOPPED)
    until(lambda: it.nothing == [True])
    stays(lambda: it.opened == [] and it.nothing == [True])


# ---------------------------------------------------------------- the whole thing


class Window:
    """The recorder window: it keeps its status fresh, as the real one does."""

    def __init__(self, paths: Paths, state: str, since: float, live: str | None = None) -> None:
        self.paths, self.since = paths, since
        self._ended = threading.Event()
        self.say(state, live)
        self._thread = threading.Thread(target=self._write, daemon=True)
        self._thread.start()

    def say(self, state: str, live: str | None = None) -> None:
        self.state = state, live
        self._once()

    def _once(self) -> None:
        state, live = self.state
        session = live and SessionStatus(live, 16, 10, 1, False)
        write_status(
            self.paths.status_path, RecorderStatus(state=state, since=self.since, session=session)
        )

    def _write(self) -> None:
        while not self._ended.wait(0.5):
            self._once()

    def crash(self) -> None:
        """Nothing is written any more, and nothing is cleaned up."""
        self._ended.set()
        self._thread.join()

    def close(self) -> None:
        """Step 6 of design 5.2."""
        self.crash()
        clear_window(self.paths)
        write_status(self.paths.status_path, RecorderStatus(state=STATE_STOPPED))

    def __enter__(self) -> Window:
        return self

    def __exit__(self, *_exc) -> None:
        self.crash()


def delete(paths: Paths, uid: str, hour: int) -> None:
    """As `f1dc window delete` does: with the write lock, first renamed, then removed."""
    until(lambda: _delete(paths, uid, hour))


def _delete(paths: Paths, uid: str, hour: int) -> bool:
    try:
        with write_lock(paths, "window"):
            for log in paths.raw_dir.glob(id_of(uid, hour) + ".f1raw*"):
                log.rename(log.with_name(log.name + ".deleted")).unlink()
    except Exception:
        return False
    return True


@pytest.fixture
def data(launcher) -> Paths:
    paths = Paths(launcher.data_dir())
    paths.ensure()
    return paths


def test_a_library_open_all_the_time(launcher, data, real) -> None:
    """R5.1 to R5.3: two drives, the newer one unwanted and deleted."""
    port = free_port()
    launcher.library(port, data.data_dir)
    until(lambda: len(launcher.browser_calls()) == 1)
    until(lambda: not processing_of(port)["running"])

    write_window(data, at(10), [])
    with Window(data, STATE_LISTENING, since=at(10, 0.5)) as recording:
        write_log(data, B, 11, real)
        write_log(data, C, 12, real)
        write_window(data, at(10), [C])
        recording.say(STATE_CHOOSING)
        stays(lambda: session_uids(port) == [] and len(launcher.browser_calls()) == 1, for_s=11)
        delete(data, C, 12)
        recording.close()

    until(lambda: len(launcher.browser_calls()) == 2)
    assert launcher.browser_calls()[1]["url"] == summary_of(port, B)
    stays(lambda: len(launcher.browser_calls()) == 2, for_s=6)
    assert session_uids(port) == [B]
    assert processing_of(port)["problems"] == []


def test_a_library_opened_between_two_drives_then_a_crash(launcher, data, real) -> None:
    """R4.1 and R5.1: the unwanted drive isn't shown, and nothing is lost."""
    write_log(data, B, 11, real)
    write_log(data, C, 12, real)
    write_window(data, at(10), [C])
    with Window(data, STATE_RECORDING, since=at(10, 0.5), live=D) as recording:
        port = free_port()
        library = launcher.library(port, data.data_dir)
        until(lambda: session_uids(port) == [B])
        until(lambda: not processing_of(port)["running"])
        assert processing_of(port)["total"] == 1
        stays(lambda: session_uids(port) == [B], for_s=6)
        recording.say(STATE_CHOOSING)
        time.sleep(1)
        recording.crash()
        crashed = time.monotonic()
        assert len(launcher.browser_calls()) == 1

    until(lambda: session_uids(port) == [B, C])
    assert time.monotonic() - crashed > 8, "the status wasn't too old yet"
    assert window_path(data).exists()
    until(lambda: len(launcher.browser_calls()) == 2)
    assert launcher.browser_calls()[1]["url"] == summary_of(port, C)
    assert library.poll() is None
    assert processing_of(port)["problems"] == []


def test_a_library_opened_during_the_question(launcher, data, real) -> None:
    """R5.2 to R5.4: nothing is processed, then only what was kept."""
    write_log(data, A, 9, real)
    write_log(data, B, 11, real)
    write_log(data, C, 12, real)
    write_window(data, at(10), [])
    with Window(data, STATE_CHOOSING, since=at(10, 0.5)) as recording:
        port = free_port()
        launcher.library(port, data.data_dir)
        stays(lambda: session_uids(port) == [], for_s=3)
        delete(data, C, 12)
        recording.close()

    until(lambda: session_uids(port) == [A, B])
    until(lambda: len(launcher.browser_calls()) == 2)
    assert launcher.browser_calls()[1]["url"] == summary_of(port, B)
    assert processing_of(port)["problems"] == []
