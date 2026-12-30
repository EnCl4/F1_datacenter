"""Feature 008, design 5.1 -- the summary after a drive (R4.6 to R4.8).

Three parts, each as real as it can be without a window:

* the running library's decision, with the processing child replaced by a script (as in
  ``test_processing``) and sessions built once from the committed fixture;
* the recorder window's closing, without its window;
* whole runs: a real recorder fed with real datagrams, the real `f1dc open`, and the browser
  helper of ``test_open``.

No window is opened and no real browser is used. No port is a port of the real app.
"""

# ruff: noqa: F811 -- pytest passes the imported fixtures by their names

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from f1dc.api import processing as module
from f1dc.api.processing import Processing
from f1dc.capture.rawlog import Record
from f1dc.capture.status import (
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    read_status,
    write_status,
)
from f1dc.config import Paths
from f1dc.ingest.pipeline import SMALL_SESSION_BYTES, run_ingest
from f1dc.launcher import app as launcher_app
from f1dc.store import catalog, layout
from f1dc.wire.header import decode_header
from tests.integration.test_ingest_child import (
    SESSION_RECORDS,
    A,
    B,
    C,
    D,
    name_of,
    write_broken,
    write_log,
)
from tests.integration.test_open import (  # noqa: F401 -- with fixtures
    HOST,
    SRC,
    free_port,
    get_json,
    launcher,
    other_program,
    until,
)
from tests.unit.test_processing import (  # noqa: F401 -- with fixtures
    END,
    START,
    Fake,
    event,
    fake,
    spawned,
    stays,
)

#: The first 1000 records of the fixture hold no complete lap; the first 4000 hold one that
#: counts.
NO_LAP_RECORDS = 1000
EVERY_S = 0.05


def at(hour: int, plus: float = 0.0) -> float:
    """The Unix time at which `write_log` says a recording of that hour started."""
    return datetime(2026, 9, 4, hour, tzinfo=UTC).timestamp() + plus


def recorder(paths: Paths, state: str, since: float | None = None, recorded: int = 0) -> None:
    write_status(
        paths.status_path,
        RecorderStatus(state=state, since=since, sessions_recorded=recorded),
    )


def stale(paths: Paths, since: float) -> None:
    """What a recorder that was ended by force leaves behind, 10 s later."""
    paths.status_path.write_text(
        f'{{"state": "recording", "since": {since}, "updated_at": {time.time() - 11}}}',
        encoding="utf-8",
    )


# ---------------------------------------------------------------- a library of sessions


#: uid -> the hour of its recording, and how much of the fixture it holds.
SESSIONS = {
    A: (8, SESSION_RECORDS),
    B: (10, SESSION_RECORDS),
    C: (11, SESSION_RECORDS),
    D: (12, NO_LAP_RECORDS),
}


@pytest.fixture(scope="module")
def store(tmp_path_factory, records: list[Record]) -> Paths:
    """Built once; each test copies what it needs from it."""
    paths = Paths(tmp_path_factory.mktemp("sessions"))
    paths.ensure()
    for uid, (hour, count) in SESSIONS.items():
        write_log(paths, uid, hour, records[:count])
    run_ingest(paths, compress_logs=False)
    for uid in (A, B, C):
        assert catalog.get_session(paths, uid)["best_lap_number"] is not None
    assert catalog.get_session(paths, D)["best_lap_number"] is None
    return paths


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


def put_recording(store: Paths, paths: Paths, uid: str) -> None:
    name = name_of(uid, SESSIONS[uid][0])
    shutil.copy(store.raw_dir / name, paths.raw_dir / name)


def put_session(store: Paths, paths: Paths, uid: str) -> None:
    shutil.copytree(layout.session_dir(store, uid), layout.session_dir(paths, uid))


def put(store: Paths, paths: Paths, *uids: str) -> None:
    """A session that is in the library, with its recording."""
    for uid in uids:
        put_recording(store, paths, uid)
        put_session(store, paths, uid)


class Library:
    """A `Processing` with a fake child, and what it did."""

    def __init__(self, paths: Paths, fake: Fake, **kwargs) -> None:
        self.opened: list[str] = []
        self.nothing: list[bool] = []
        kwargs.setdefault("open_summary", self.opened.append)
        kwargs.setdefault("nothing_to_show", lambda: self.nothing.append(True))
        self.processing = Processing(paths, command=fake.command, check_every_s=EVERY_S, **kwargs)
        self.fake = fake
        self.processing.start(lambda: True)

    def first_run_done(self) -> None:
        until(lambda: self.fake.runs >= 1 and not self.processing.state().running)


@pytest.fixture
def library(paths: Paths, fake: Fake, spawned):
    made: list[Library] = []

    def library(**kwargs) -> Library:
        made.append(Library(paths, fake, **kwargs))
        return made[-1]

    yield library
    for one in made:
        one.processing.stop()


# ---------------------------------------------------------------- which drive


def test_the_newest_drive_with_a_counting_lap_is_opened_once(store, paths, library) -> None:
    put(store, paths, A, B, C, D)  # D is the newest, without a counting lap
    it = library(after_drive=at(10, 0.7))

    until(lambda: it.opened)
    stays(lambda: it.opened == [C] and it.nothing == [])


def test_a_recording_that_started_in_the_same_second_belongs_to_it(store, paths, library) -> None:
    """The file name has whole seconds, the recorder's start time doesn't."""
    put(store, paths, B)
    it = library(after_drive=at(10, 0.999))

    until(lambda: it.opened == [B])


@pytest.mark.parametrize("uids", [(A,), (D,), (A, D)], ids=["older", "no lap", "both"])
def test_without_a_drive_to_show_nothing_is_opened(store, paths, library, uids) -> None:
    put(store, paths, *uids)
    it = library(after_drive=at(10))

    until(lambda: it.nothing)
    stays(lambda: it.nothing == [True] and it.opened == [])


def test_without_a_recorder_nothing_happens(store, paths, library) -> None:
    put(store, paths, B)
    it = library()  # opened by hand, and no recorder was seen
    it.first_run_done()

    stays(lambda: it.opened == [] and it.nothing == [])


def test_a_session_split_over_two_recordings(paths, library, records) -> None:
    """The second recording comes from the run that just closed, the first one doesn't."""
    write_log(paths, B, 9, records[:2000])
    write_log(paths, B, 10, records[2000:SESSION_RECORDS])
    assert run_ingest(paths, compress_logs=False) == 0
    assert catalog.get_session(paths, B)["best_lap_number"] is not None
    it = library(after_drive=at(10))

    until(lambda: it.opened == [B])
    stays(lambda: it.opened == [B])


# ---------------------------------------------------------------- R4.7: only when stopped


@pytest.mark.parametrize("state", [STATE_LISTENING, STATE_RECORDING])
def test_nothing_is_opened_while_a_recorder_is_open(store, paths, library, state) -> None:
    put(store, paths, B)
    recorder(paths, state, since=at(14))
    it = library(after_drive=at(10))
    it.first_run_done()

    stays(lambda: it.opened == [] and it.nothing == [])
    recorder(paths, STATE_STOPPED)
    until(lambda: it.opened == [B])  # the earliest of the two starts is kept
    stays(lambda: it.opened == [B])


def test_the_running_library_opens_it_when_the_recorder_stops(store, paths, library) -> None:
    it = library()
    it.first_run_done()

    recorder(paths, STATE_RECORDING, since=at(10, 0.7))
    put_recording(store, paths, B)
    stays(lambda: it.fake.runs == 1 and it.opened == [])
    put_session(store, paths, B)  # what the run will have built
    recorder(paths, STATE_STOPPED)

    until(lambda: it.opened == [B])
    assert it.fake.runs == 2
    stays(lambda: it.opened == [B] and it.fake.runs == 2)


def test_a_status_older_than_ten_seconds_counts_as_stopped(store, paths, library) -> None:
    it = library()
    it.first_run_done()

    recorder(paths, STATE_RECORDING, since=at(10))
    time.sleep(0.3)  # it has been seen
    put(store, paths, B)
    stays(lambda: it.opened == [])
    stale(paths, since=at(10))

    until(lambda: it.opened == [B])


def test_a_recorder_that_was_restarted_keeps_the_earliest_start(store, paths, library) -> None:
    it = library()
    it.first_run_done()

    recorder(paths, STATE_RECORDING, since=at(10))
    time.sleep(0.3)
    recorder(paths, STATE_RECORDING, since=at(13))  # restarted after it failed
    time.sleep(0.3)
    put(store, paths, B)  # from before the restart
    recorder(paths, STATE_STOPPED)

    until(lambda: it.opened == [B])


def test_once_per_closed_recorder(store, paths, library) -> None:
    it = library()
    it.first_run_done()

    for count, (uid, hour) in enumerate([(B, 10), (C, 11)], start=1):
        recorder(paths, STATE_RECORDING, since=at(hour))
        time.sleep(0.3)
        put(store, paths, uid)
        recorder(paths, STATE_STOPPED)
        until(lambda count=count: len(it.opened) == count)

    stays(lambda: it.opened == [B, C])


# ---------------------------------------------------------------- while the processing runs


def test_it_opens_as_soon_as_its_session_is_in_place(store, paths, fake, library) -> None:
    """Before the run ends: the compression of the drive still follows."""
    fake.plan(
        lines=[event("start", total=1), event("session", uid=B, done=1)], hold=True, after=[END]
    )
    put(store, paths, B)
    it = library(after_drive=at(10))

    until(lambda: it.opened == [B])
    assert it.processing.state().running
    fake.go(1)
    it.first_run_done()
    stays(lambda: it.opened == [B] and it.nothing == [])


def test_it_waits_while_a_newer_recording_is_not_in_place(store, paths, fake, library) -> None:
    fake.plan(
        lines=[event("start", total=2), event("session", uid=B, done=1)], hold=True, after=[END]
    )
    put(store, paths, B)
    put_recording(store, paths, C)  # newer, and still to be processed
    it = library(after_drive=at(10))
    until(lambda: it.processing.state().done == 1)

    stays(lambda: it.opened == [])
    put_session(store, paths, C)
    fake.go(1)

    until(lambda: it.opened == [C])
    stays(lambda: it.opened == [C])


def test_a_small_newer_recording_is_not_waited_for(store, paths, fake, library) -> None:
    """The recorder writes such files in the game's menus; they hold no session."""
    fake.plan(
        lines=[event("start", total=1), event("session", uid=B, done=1)], hold=True, after=[END]
    )
    put(store, paths, B)
    (paths.raw_dir / name_of(C, 11)).write_bytes(b"x" * 4000)
    it = library(after_drive=at(10))

    until(lambda: it.opened == [B])
    assert it.processing.state().running


def test_the_size_of_a_small_recording_is_the_one_of_ingest() -> None:
    assert module.SMALL_RECORDING_BYTES == SMALL_SESSION_BYTES


def test_a_recorder_that_opened_and_closed_during_a_run_is_noticed(
    store, paths, fake, library
) -> None:
    fake.plan(lines=[event("start", total=1)], hold=True, after=[END])
    it = library()
    until(lambda: fake.runs == 1)

    recorder(paths, STATE_RECORDING, since=at(10))
    time.sleep(0.3)
    recorder(paths, STATE_STOPPED)
    put(store, paths, B)
    fake.plan(lines=[START, END])
    fake.go(1)

    until(lambda: it.opened == [B])
    until(lambda: fake.runs == 2)
    stays(lambda: it.opened == [B])


def test_a_busy_writer_is_not_the_end(store, paths, fake, library) -> None:
    put_recording(store, paths, B)
    fake.plan(lines=[START, event("end", exit_code=8)], code=8)
    it = library(after_drive=at(10))

    until(lambda: fake.runs >= 3)
    assert it.opened == [] and it.nothing == []
    put_session(store, paths, B)
    until(lambda: it.opened == [B])


def test_a_processing_that_fails_leaves_nothing_to_show(store, paths, fake, library) -> None:
    put_recording(store, paths, B)
    fake.plan(lines=[event("start", total=1)], code=3)
    it = library(after_drive=at(10))

    until(lambda: it.nothing)
    stays(lambda: it.opened == [] and it.nothing == [True])


def test_a_browser_that_fails_does_not_end_the_processing(
    store, paths, fake, library, caplog
) -> None:
    def broken(uid: str) -> None:
        raise OSError("no browser")

    put(store, paths, B)
    it = library(after_drive=at(10), open_summary=broken)
    it.first_run_done()
    until(lambda: "no browser" in caplog.text)

    fake.plan(lines=[event("session", uid=C), END])
    (paths.raw_dir / name_of(C, 11)).write_bytes(b"x")
    until(lambda: it.processing.state().library_revision == 1)


def test_the_module_loads_nothing_heavy() -> None:
    """Feature 007's opening times: the processing is imported before the server answers."""
    probe = (
        "import sys, f1dc.api.processing\n"
        "heavy = ('fastapi', 'duckdb', 'pyarrow', 'numpy', 'uvicorn')\n"
        "print([m for m in sys.modules if m.split('.')[0] in heavy or "
        "m.startswith(('f1dc.ingest', 'f1dc.store.catalog'))])"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert done.stdout.strip() == "[]"


# ---------------------------------------------------------------- the recorder window


class FakeRecorder:
    """A recorder process, as `Popen` shows it."""

    def __init__(self, calls: list, *, ends: bool = True) -> None:
        self.calls, self.ends, self.code = calls, ends, None

    def poll(self):
        return self.code

    def terminate(self) -> None:
        self.calls.append("terminate")

    def kill(self) -> None:
        self.calls.append("kill")

    def wait(self, timeout=None):
        if not self.ends:
            raise subprocess.TimeoutExpired("record", timeout)
        self.calls.append("ended")
        self.code = 1
        return self.code


def window(paths, calls: list) -> launcher_app.LauncherApp:
    """The app without its window."""
    app = launcher_app.LauncherApp.__new__(launcher_app.LauncherApp)
    app.paths = paths
    app.port = 20777
    app._proc = FakeRecorder(calls)
    app._live = None
    app._stopping = False
    app._last_restart = 0.0
    app.root = SimpleNamespace(destroy=lambda: calls.append("destroy"), after=lambda *a: None)
    app._render = app._render_wheel = lambda *a: None
    return app


@pytest.fixture
def started_libraries(monkeypatch) -> list[tuple]:
    started: list[tuple] = []
    monkeypatch.setattr(
        launcher_app, "start_library", lambda data_dir, since: started.append((data_dir, since))
    )
    return started


def test_closing_waits_for_the_recorder_then_marks_it_stopped_then_starts_the_library(
    paths, monkeypatch
) -> None:
    calls: list = []
    app = window(paths, calls)
    real = launcher_app.clear_status

    def clear(path):
        calls.append("clear")
        real(path)

    def start(data_dir, since):
        calls.append(("library", data_dir, since, read_status(paths.status_path)["state"]))

    monkeypatch.setattr(launcher_app, "clear_status", clear)
    monkeypatch.setattr(launcher_app, "start_library", start)
    recorder(paths, STATE_RECORDING, since=1000.5, recorded=1)

    app.on_close()

    assert calls == [
        "terminate",
        "ended",
        "clear",
        ("library", paths.data_dir, 1000.5, STATE_STOPPED),
        "destroy",
    ]


def test_the_earliest_start_seen_is_passed(paths, started_libraries) -> None:
    app = window(paths, [])
    recorder(paths, STATE_RECORDING, since=1000.0, recorded=1)
    app.poll()
    recorder(paths, STATE_LISTENING, since=2000.0)  # restarted: nothing recorded yet
    app.poll()

    app.on_close()

    assert started_libraries == [(paths.data_dir, 1000.0)]


def test_a_recorder_that_failed_is_noted_before_it_is_restarted(
    paths, started_libraries, monkeypatch
) -> None:
    app = window(paths, [])
    app._proc.code = 1
    recorder(paths, STATE_RECORDING, since=1000.0, recorded=1)
    monkeypatch.setattr(app, "_handle_exit", lambda: recorder(paths, STATE_STOPPED))
    monkeypatch.setattr(app, "stop_live", lambda: None)
    app.poll()

    app.on_close()

    assert started_libraries == [(paths.data_dir, 1000.0)]


@pytest.mark.parametrize("state", [STATE_LISTENING, STATE_STOPPED])
def test_without_a_recorded_session_no_library_is_started(paths, started_libraries, state) -> None:
    calls: list = []
    app = window(paths, calls)
    recorder(paths, state, since=1000.0 if state != STATE_STOPPED else None)
    app.poll()

    app.on_close()

    assert started_libraries == []
    assert calls[-1] == "destroy"
    assert read_status(paths.status_path)["state"] == STATE_STOPPED


def test_a_second_window_leaves_the_recorder_of_the_first_alone(paths, started_libraries) -> None:
    """The record shortcut opened twice: the second one's recorder finds the port taken."""
    app = window(paths, [])
    app._opened_at = 2000.0
    app._proc.code = 3
    app._handle_exit = app.stop_live = lambda: None
    recorder(paths, STATE_RECORDING, since=1000.0, recorded=1)  # started before this window
    app.poll()

    app.on_close()

    assert started_libraries == []
    assert read_status(paths.status_path)["state"] == STATE_RECORDING


def test_a_recorder_that_cannot_be_ended_is_not_marked_stopped(paths, started_libraries) -> None:
    calls: list = []
    app = window(paths, calls)
    app._proc.ends = False
    recorder(paths, STATE_RECORDING, since=1000.0, recorded=1)

    app.on_close()

    assert calls == ["terminate", "kill", "destroy"]
    assert read_status(paths.status_path)["state"] == STATE_RECORDING
    assert started_libraries == []


@pytest.mark.parametrize("error", [OSError, ValueError, RuntimeError])
def test_the_window_closes_although_the_library_cannot_be_started(
    paths, monkeypatch, error
) -> None:
    def fail(*_args, **_kwargs):
        raise error("no")

    calls: list = []
    app = window(paths, calls)
    monkeypatch.setattr(launcher_app.subprocess, "Popen", fail)
    recorder(paths, STATE_RECORDING, since=1000.0, recorded=1)

    app.on_close()

    assert calls[-1] == "destroy"


def test_the_library_starts_minimised_and_never_takes_the_focus(tmp_path, monkeypatch) -> None:
    """R4.7. Only the settings are checked: a real start would show a window."""
    started: list[tuple] = []
    monkeypatch.setattr(
        launcher_app.subprocess, "Popen", lambda args, **kw: started.append((args, kw))
    )
    (tmp_path / "python.exe").touch()
    monkeypatch.setattr(launcher_app.sys, "executable", str(tmp_path / "pythonw.exe"))

    launcher_app.start_library(tmp_path / "data", 1798000000.123456)

    [(args, kw)] = started
    assert args == [
        str(tmp_path / "python.exe"),
        "-m",
        "f1dc.cli.main",
        "open",
        "--after-drive",
        "1798000000.123456",
        "--data-dir",
        str(tmp_path / "data"),
    ]
    assert set(kw) <= {"startupinfo", "creationflags"}, "nothing ties it to the window"
    if sys.platform == "win32":
        assert kw["creationflags"] == subprocess.CREATE_NEW_CONSOLE
        assert kw["startupinfo"].dwFlags == subprocess.STARTF_USESHOWWINDOW
        assert kw["startupinfo"].wShowWindow == 7  # SW_SHOWMINNOACTIVE


@pytest.mark.skipif(sys.platform != "win32", reason="Windows start-up settings")
def test_windows_passes_those_settings_on() -> None:
    """A child without a window reports what it was started with."""
    probe = (
        "import ctypes\n"
        "from ctypes import wintypes as w\n"
        "class I(ctypes.Structure):\n"
        "    _fields_ = [('cb', w.DWORD), ('r', w.LPWSTR), ('d', w.LPWSTR), ('t', w.LPWSTR)]\n"
        "    _fields_ += [(n, w.DWORD) for n in 'x y xs ys xc yc fill flags'.split()]\n"
        "    _fields_ += [('show', w.WORD), ('c2', w.WORD), ('r2', ctypes.c_void_p)]\n"
        "    _fields_ += [(n, w.HANDLE) for n in 'i o e'.split()]\n"
        "info = I()\n"
        "ctypes.windll.kernel32.GetStartupInfoW(ctypes.byref(info))\n"
        "print(info.flags & 1, info.show)\n"
    )
    options = launcher_app.library_start_options()
    options["creationflags"] = subprocess.CREATE_NO_WINDOW
    done = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        **options,
    )
    assert done.stdout.split() == ["1", "7"]


# ---------------------------------------------------------------- the whole thing


def summary_of(port: int, uid: str) -> str:
    return f"http://{HOST}:{port}/#/drive/{uid}"


def free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


class Drive:
    """The recorder window without its window, with a real recorder fed real datagrams.

    The library it starts is the real one, on a free port and without any window.
    """

    def __init__(self, launcher, monkeypatch, data_dir: Path) -> None:
        self.paths = Paths(data_dir)
        self.paths.ensure()
        self.port = free_port()
        self.output = data_dir.parent / "library.txt"
        self.calls: list = []
        self.app = window(self.paths, self.calls)
        self.app._proc = None
        self.libraries: list[subprocess.Popen] = []

        for name in ("PYTHONPATH", "BROWSER", "F1DC_TEST_BROWSER_LOG", "PYTHONUNBUFFERED"):
            monkeypatch.setenv(name, launcher.env[name])
        command = launcher_app.library_command
        monkeypatch.setattr(
            launcher_app,
            "library_command",
            lambda *args: [*command(*args), "--port", str(self.port)],
        )
        start = launcher_app.start_library

        def start_and_keep(*args):
            self.libraries.append(start(*args))

        def hidden() -> dict:
            out = self.output.open("ab")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            return {"creationflags": flags, "stdout": out, "stderr": subprocess.STDOUT}

        monkeypatch.setattr(launcher_app, "library_start_options", hidden)
        monkeypatch.setattr(launcher_app, "start_library", start_and_keep)

    def record(self, records: list[Record]) -> str:
        """Start the recorder and send it the packets. Returns the session uid."""
        udp = free_udp_port()
        self.app._proc = subprocess.Popen(
            [sys.executable, "-m", "f1dc.cli.main", "record", "--data-dir",
             str(self.paths.data_dir), "--host", HOST, "--port", str(udp),
             "--forward-port", "0"],  # nothing may reach a live service on this PC
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
        until(lambda: read_status(self.paths.status_path)["state"] == STATE_LISTENING)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            for number, one in enumerate(records):
                sock.sendto(one.payload, (HOST, udp))
                if number % 50 == 0:
                    time.sleep(0.005)
        uid = next(u for r in records if (u := decode_header(r.payload).session_uid) != 0)
        until(lambda: (read_status(self.paths.status_path).get("packets") or 0) >= len(records) - 1)
        time.sleep(0.6)  # one more status
        self.app.poll()
        return str(uid)

    def close_window(self) -> float:
        self.app.on_close()
        return time.time()

    def close(self) -> None:
        for process in [self.app._proc, *self.libraries]:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=10)


@pytest.fixture
def drive(launcher, monkeypatch):
    made: list[Drive] = []

    def drive() -> Drive:
        made.append(Drive(launcher, monkeypatch, launcher.data_dir()))
        return made[-1]

    yield drive
    for one in made:
        one.close()


def test_window_closes_with_the_library_closed(launcher, drive, records) -> None:
    """R4.6."""
    it = drive()
    uid = it.record(records[:SESSION_RECORDS])
    assert launcher.browser_calls() == []

    stopped = it.close_window()

    until(lambda: launcher.browser_calls(), timeout_s=60)
    [call] = launcher.browser_calls()
    assert call["url"] == summary_of(it.port, uid), it.output.read_text(errors="replace")
    print(f"recorder stopped -> browser called: {call['time'] - stopped:.2f} s")
    [library] = it.libraries
    stays(lambda: library.poll() is None and len(launcher.browser_calls()) == 1, for_s=1.0)


def test_window_closes_with_the_library_open(launcher, drive, records) -> None:
    """R4.6 and R4.7: nothing while the recorder is open, then one summary."""
    it = drive()
    running = launcher.library(it.port, it.paths.data_dir)
    until(lambda: len(launcher.browser_calls()) == 1)
    uid = it.record(records[:SESSION_RECORDS])
    time.sleep(5.5)  # the library has looked at the recorder
    assert len(launcher.browser_calls()) == 1, "nothing while it records"

    it.close_window()

    [second] = it.libraries
    assert second.wait(timeout=60) == 0, it.output.read_text(errors="replace")
    until(lambda: len(launcher.browser_calls()) == 2, timeout_s=60)
    assert launcher.browser_calls()[1]["url"] == summary_of(it.port, uid)
    stays(lambda: running.poll() is None and len(launcher.browser_calls()) == 2, for_s=6.0)


def gated(launcher, port: int, data_dir: Path, since: float):
    """`open --after-drive`, with its processing held before the first session."""
    gate = launcher.root / "gate"
    gate.mkdir()
    process = launcher.start(
        "open", "--after-drive", repr(since), "--data-dir", str(data_dir), "--port", str(port),
        env={"F1DC_TEST_GATE": str(gate)},
    )  # fmt: skip
    until(lambda: answers(port))
    return process, gate


def answers(port: int) -> bool:
    try:
        return get_json(port, "/api/health", timeout_s=2.0)["status"] == "ok"
    except OSError:
        return False


def output_of(process) -> str:
    return process.output.read_text(encoding="utf-8", errors="replace")


def test_a_recorder_that_starts_before_the_drive_is_ready(launcher, records) -> None:
    """R4.7."""
    paths = Paths(launcher.data_dir())
    paths.ensure()
    write_log(paths, B, 10, records[:SESSION_RECORDS])
    port = free_port()
    library, gate = gated(launcher, port, paths.data_dir, at(10))

    recorder(paths, STATE_RECORDING, since=at(14))
    (gate / "go-1").touch()
    until(lambda: catalog.get_session(paths, B) is not None)
    for _ in range(12):  # longer than the library's 5 s between two looks
        recorder(paths, STATE_RECORDING, since=at(14))
        time.sleep(0.5)

    assert launcher.browser_calls() == []
    assert library.poll() is None, output_of(library)
    recorder(paths, STATE_STOPPED)
    until(lambda: launcher.browser_calls())
    assert [call["url"] for call in launcher.browser_calls()] == [summary_of(port, B)]


def no_lap(paths: Paths, records: list[Record]) -> None:
    write_log(paths, B, 10, records[:NO_LAP_RECORDS])


def broken(paths: Paths, records: list[Record]) -> None:
    write_broken(paths, B, 10)


def only_older(paths: Paths, records: list[Record]) -> None:
    write_log(paths, B, 9, records[:SESSION_RECORDS])


@pytest.mark.parametrize("make", [no_lap, broken, only_older])
def test_a_library_started_for_nothing_ends_by_itself(launcher, records, make) -> None:
    """R4.8."""
    paths = Paths(launcher.data_dir())
    paths.ensure()
    make(paths, records)
    port = free_port()

    code, output = launcher.run(
        "open", "--after-drive", repr(at(10)),
        "--data-dir", str(paths.data_dir), "--port", str(port),
    )  # fmt: skip

    assert code == 0, output
    assert "Traceback" not in output or make is broken, output
    assert launcher.browser_calls() == []


def test_it_stays_if_the_page_was_asked_for_meanwhile(launcher, records) -> None:
    paths = Paths(launcher.data_dir())
    paths.ensure()
    no_lap(paths, records)
    port = free_port()
    library, gate = gated(launcher, port, paths.data_dir, at(10))

    # The driver opens the library by hand: it shows the page of the one that is running.
    code, output = launcher.run("open", "--data-dir", str(paths.data_dir), "--port", str(port))
    assert code == 0, output
    [call] = launcher.browser_calls()
    assert call["url"] == f"http://{HOST}:{port}/"
    try:
        get_json(port, "/")  # what that browser asks for; 404 without a built page
    except (OSError, ValueError):
        pass
    (gate / "go-1").touch()

    until(lambda: get_json(port, "/api/status")["processing"]["running"] is False)
    stays(lambda: library.poll() is None, for_s=2.0)
    assert len(launcher.browser_calls()) == 1


def test_a_second_after_drive_leaves_it_to_the_running_library(launcher) -> None:
    port, data_dir = free_port(), launcher.data_dir()
    running = launcher.library(port, data_dir)
    until(lambda: len(launcher.browser_calls()) == 1)

    code, output = launcher.run(
        "open", "--after-drive", repr(at(10)), "--data-dir", str(data_dir), "--port", str(port)
    )

    assert code == 0, output
    assert len(launcher.browser_calls()) == 1
    assert running.poll() is None


def test_after_drive_with_the_port_used_by_another_program(launcher) -> None:
    with other_program(b"something else") as port:
        code, output = launcher.run(
            "open", "--after-drive", repr(at(10)),
            "--data-dir", str(launcher.data_dir()), "--port", str(port),
        )  # fmt: skip

    assert code == 1, output
    assert launcher.browser_calls() == []


def test_window_closes_with_the_library_of_the_live_page(launcher, drive, records) -> None:
    """Feature 010: "Live page" starts the library while the recorder is already open."""
    it = drive()
    uid = it.record(records[:SESSION_RECORDS])
    running = launcher.start(
        "open", "--page", "live",
        "--data-dir", str(it.paths.data_dir), "--port", str(it.port),
    )  # fmt: skip
    until(lambda: answers(it.port) and len(launcher.browser_calls()) == 1)
    time.sleep(5.5)  # the library has looked at the recorder again
    assert len(launcher.browser_calls()) == 1, "nothing while it records"
    assert catalog.get_session(it.paths, uid) is None, "and nothing is processed"

    it.close_window()

    [second] = it.libraries
    assert second.wait(timeout=60) == 0, it.output.read_text(errors="replace")
    until(lambda: len(launcher.browser_calls()) == 2, timeout_s=60)
    assert [call["url"] for call in launcher.browser_calls()] == [
        f"http://{HOST}:{it.port}/#/live",
        summary_of(it.port, uid),
    ]
    stays(lambda: running.poll() is None and len(launcher.browser_calls()) == 2, for_s=6.0)
