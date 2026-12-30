"""Feature 007, design 4.4 and 5.2 -- the thread that runs the processing child.

Most tests replace the child with a small script that follows a plan: the lines it prints,
whether it waits, and the code it ends with. It writes one file per start, so the tests can
count the runs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from f1dc.api import processing as module
from f1dc.api.processing import Problem, Processing, ProcessingState
from f1dc.capture.status import (
    STATE_ERROR,
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    RecorderStatus,
    write_status,
)
from f1dc.config import Paths
from f1dc.store import layout

SRC = Path(__file__).resolve().parents[2] / "src"
EVERY_S = 0.05

FAKE_CHILD = """
import json, os, sys, threading, time
from pathlib import Path

root = Path(sys.argv[1])
number = len(list(root.glob("run-*"))) + 1
(root / f"run-{number}").write_text(str(os.getpid()))
plan = json.loads((root / "plan.json").read_text())

def watch():
    while os.read(0, 1024):
        pass
    (root / f"eof-{number}").touch()
    os._exit(9)

if not plan.get("ignore_stdin"):
    threading.Thread(target=watch, daemon=True).start()

def say(lines):
    for line in lines:
        sys.stdout.buffer.write(line.encode("latin-1") + b"\\n")
    sys.stdout.buffer.flush()

say(plan.get("lines", []))
while plan.get("flood"):
    say(['{"event": "unknown", "padding": "' + "x" * 1000 + '"}'])
while plan.get("hold") and not (root / f"go-{number}").exists():
    time.sleep(0.01)
say(plan.get("after", []))
os._exit(plan.get("code", 0))
"""


def event(kind: str, **fields) -> str:
    return json.dumps({"event": kind, **fields})


START = event("start", total=0)
END = event("end", exit_code=0)
QUIET = {"lines": [START, END]}


class Fake:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        (root / "child.py").write_text(FAKE_CHILD, encoding="utf-8")
        self.command = [sys.executable, str(root / "child.py"), str(root)]
        self.plan(**QUIET)

    def plan(self, **plan) -> None:
        part = self.root / "plan.part"
        part.write_text(json.dumps(plan), encoding="utf-8")
        os.replace(part, self.root / "plan.json")

    @property
    def runs(self) -> int:
        return len(list(self.root.glob("run-*")))

    def go(self, number: int) -> None:
        (self.root / f"go-{number}").touch()


def until(condition, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.01)


def stays(condition, for_s: float = 0.5) -> None:
    deadline = time.monotonic() + for_s
    while time.monotonic() < deadline:
        assert condition()
        time.sleep(0.01)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    return Fake(tmp_path / "fake")


@pytest.fixture
def spawned(monkeypatch) -> list[subprocess.Popen]:
    """Every process the module starts, with how it was started."""
    started: list[subprocess.Popen] = []

    class Recorded(subprocess.Popen):
        def __init__(self, args, **kwargs):
            super().__init__(args, **kwargs)
            self.kwargs = kwargs
            started.append(self)

    monkeypatch.setattr(module.subprocess, "Popen", Recorded)
    yield started
    for child in started:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)


@pytest.fixture
def make(paths: Paths, fake: Fake, spawned):
    made: list[Processing] = []

    def make(**kwargs) -> Processing:
        kwargs.setdefault("command", fake.command)
        kwargs.setdefault("check_every_s", EVERY_S)
        made.append(Processing(paths, **kwargs))
        return made[-1]

    yield make
    for processing in made:
        processing.stop()


def started(processing: Processing) -> Processing:
    processing.start(lambda: True)
    return processing


def first_run_done(processing: Processing, fake: Fake) -> None:
    until(lambda: fake.runs >= 1 and not processing.state().running)


def add(paths: Paths, name: str) -> Path:
    path = paths.raw_dir / name
    path.write_bytes(b"x")
    return path


def recorder(paths: Paths, state: str) -> None:
    write_status(paths.status_path, RecorderStatus(state=state))


# ---------------------------------------------------------------- the state


def test_before_start_there_is_nothing(make) -> None:
    assert make().state() == ProcessingState(
        running=False, done=0, total=0, library_revision=0, problems=()
    )


def test_it_runs_from_start_and_the_child_waits_for_the_server(make, fake) -> None:
    processing = make()
    server = threading.Event()

    processing.start(server.is_set)

    assert processing.state().running
    stays(lambda: processing.state().running and fake.runs == 0)
    ready = time.monotonic()
    server.set()
    until(lambda: fake.runs == 1)
    assert time.monotonic() - ready >= 0.3
    first_run_done(processing, fake)


def test_the_events_of_a_run(make, fake) -> None:
    fake.plan(
        lines=[
            event("problem", name="small.f1raw", message="too small to read"),
            event("session", uid="1"),
            event("start", total=4),
        ],
        hold=True,
        after=[
            event("session", uid="2", done=1),
            event("skipped", done=2),
            event("problem", name="a.f1raw, b.f1raw", message="bad magic", done=3),
            event("session", uid="3", done=4),
            event("problem", name="c.f1raw", message="compression failed"),
            event("end", exit_code=0),
        ],
    )
    processing = started(make())

    until(lambda: processing.state().total == 4)
    assert processing.state() == ProcessingState(
        running=True,
        done=0,
        total=4,
        library_revision=1,
        problems=(Problem("small.f1raw", "too small to read"),),
    )
    fake.go(1)
    first_run_done(processing, fake)
    assert processing.state() == ProcessingState(
        running=False,
        done=4,
        total=4,
        library_revision=3,
        problems=(
            Problem("small.f1raw", "too small to read"),
            Problem("a.f1raw, b.f1raw", "bad magic"),
            Problem("c.f1raw", "compression failed"),
        ),
    )


def test_lines_it_does_not_understand_are_ignored_and_logged(make, fake, paths, caplog) -> None:
    fake.plan(
        lines=[
            "not json",
            "\xff\xfe not utf-8",
            "[1, 2]",
            "5",
            "null",
            "",
            "{}",
            event("later", done=7),
            event(["a", "list"]),
            "[" * 100_000,
            event("start"),
            event("start", total="four"),
            event("start", total=True),
            event("session"),
            event("session", uid="1", done="1"),
            event("skipped"),
            event("skipped", done=-1),
            event("problem"),
            event("problem", name="a.f1raw"),
            event("problem", name=5, message="x"),
            event("end"),
            event("start", total=2),
            event("skipped", done=1),
        ]
    )
    processing = started(make())
    first_run_done(processing, fake)

    state = processing.state()
    assert (state.done, state.total, state.problems) == (1, 2, ())
    assert state.library_revision == 2, "a session event says the library changed"
    assert "not json" in caplog.text and "later" in caplog.text

    # The thread is still alive.
    fake.plan(lines=[event("session", uid="2"), END])
    add(paths, "new_2.f1raw")
    until(lambda: processing.state().library_revision == 3)


def test_problems_stay_until_the_next_run_starts(make, fake, paths) -> None:
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    fake.plan(lines=[event("problem", name="a.f1raw", message="broken"), END])
    processing = started(make())
    first_run_done(processing, fake)

    # Nothing changed: no new run, so the problem doesn't flicker.
    stays(lambda: processing.state().problems == (Problem("a.f1raw", "broken"),))
    assert fake.runs == 1

    fake.plan(lines=[START], hold=True, after=[END])
    add(paths, "2026-01-01T11-00-00_2.f1raw")
    until(lambda: fake.runs == 2)
    until(lambda: processing.state().problems == ())
    assert processing.state().running
    fake.go(2)
    until(lambda: not processing.state().running)


def test_the_revision_never_goes_back_and_the_counts_start_again(make, fake, paths) -> None:
    fake.plan(lines=[event("start", total=1), event("session", uid="1", done=1), END])
    processing = started(make())
    first_run_done(processing, fake)

    fake.plan(lines=[event("start", total=3)], hold=True, after=[END])
    add(paths, "2026-01-01T11-00-00_2.f1raw")
    until(lambda: processing.state().total == 3)
    assert processing.state().done == 0
    assert processing.state().library_revision == 1
    fake.go(2)
    until(lambda: not processing.state().running)


# ---------------------------------------------------------------- D5: when a run starts


def test_deleting_a_recording_starts_no_run(make, fake, paths) -> None:
    gone = add(paths, "2026-01-01T10-00-00_1.f1raw")
    first_run_done(started(make()), fake)
    gone.unlink()
    stays(lambda: fake.runs == 1)
    add(paths, "2026-01-01T11-00-00_2.f1raw")
    until(lambda: fake.runs == 2)


def test_compressing_a_recording_starts_no_run(make, fake, paths) -> None:
    log = add(paths, "2026-01-01T10-00-00_1.f1raw")
    processing = started(make())
    first_run_done(processing, fake)

    (paths.raw_dir / (log.name + ".zst.part")).write_bytes(b"y")
    stays(lambda: fake.runs == 1)
    (paths.raw_dir / (log.name + ".zst.part")).rename(paths.raw_dir / (log.name + ".zst"))
    stays(lambda: fake.runs == 1)
    log.unlink()
    stays(lambda: fake.runs == 1)

    add(paths, "2026-01-01T11-00-00_2.f1raw")
    until(lambda: fake.runs == 2)


@pytest.mark.parametrize("state", [STATE_LISTENING, STATE_RECORDING, STATE_ERROR])
def test_nothing_starts_while_the_recorder_is_open(make, fake, paths, state: str) -> None:
    processing = started(make())
    first_run_done(processing, fake)

    recorder(paths, state)
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    stays(lambda: fake.runs == 1 and not processing.state().running)

    recorder(paths, STATE_STOPPED)
    until(lambda: fake.runs == 2)
    stays(lambda: fake.runs == 2)


def test_a_first_run_while_the_recorder_is_open_is_repeated_when_it_stops(
    make, fake, paths
) -> None:
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    recorder(paths, STATE_RECORDING)
    processing = started(make())
    first_run_done(processing, fake)  # the first run starts all the same

    stays(lambda: fake.runs == 1)
    recorder(paths, STATE_STOPPED)
    until(lambda: fake.runs == 2)  # although no recording was added
    stays(lambda: fake.runs == 2)


@pytest.mark.parametrize("state", [STATE_LISTENING, STATE_RECORDING, STATE_ERROR])
def test_waiting_for_the_recorder_also_holds_the_first_run(make, fake, paths, state: str) -> None:
    """Feature 010, D6: the library that the recorder window starts for the live page."""
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    recorder(paths, state)
    processing = started(make(wait_for_recorder=True))

    stays(lambda: fake.runs == 0)
    until(lambda: not processing.state().running)  # the page shows no processing
    add(paths, "2026-01-01T11-00-00_2.f1raw")
    stays(lambda: fake.runs == 0)

    recorder(paths, STATE_STOPPED)
    until(lambda: fake.runs == 1)
    stays(lambda: fake.runs == 1)


def test_waiting_for_the_recorder_changes_nothing_without_one(make, fake) -> None:
    processing = started(make(wait_for_recorder=True))
    first_run_done(processing, fake)
    assert fake.runs == 1


def test_a_recorder_that_opens_later_holds_the_runs_too(make, fake, paths) -> None:
    processing = started(make(wait_for_recorder=True))
    first_run_done(processing, fake)
    recorder(paths, STATE_RECORDING)
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    stays(lambda: fake.runs == 1)
    recorder(paths, STATE_STOPPED)
    until(lambda: fake.runs == 2)


def test_stop_while_it_waits_for_the_recorder(make, fake, paths) -> None:
    recorder(paths, STATE_RECORDING)
    processing = started(make(wait_for_recorder=True))
    stays(lambda: fake.runs == 0)
    begun = time.monotonic()
    processing.stop()
    assert time.monotonic() - begun < module.STOP_WAIT_S
    assert fake.runs == 0 and not processing.state().running


def test_a_busy_writer_is_tried_again(make, fake, paths) -> None:
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    fake.plan(lines=[START, event("end", exit_code=8)], code=8)
    processing = started(make())

    until(lambda: fake.runs >= 3)
    fake.plan(**QUIET)
    until(lambda: not processing.state().running)
    count = fake.runs
    time.sleep(0.5)
    assert fake.runs <= count + 1
    count = fake.runs
    stays(lambda: fake.runs == count)
    assert processing.state().problems == ()


def test_the_busy_code_is_the_one_of_ingest() -> None:
    from f1dc.ingest.pipeline import EXIT_BUSY

    assert module.EXIT_BUSY == EXIT_BUSY


@pytest.mark.parametrize("code", [1, 4, 6, 7])
def test_any_other_end_is_not_tried_again(make, fake, paths, code: int) -> None:
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    fake.plan(lines=[START, event("end", exit_code=code)], code=code)
    processing = started(make())
    first_run_done(processing, fake)

    stays(lambda: fake.runs == 1)
    assert processing.state().problems == ()


def test_listing_the_recordings_may_fail_for_a_moment(make, fake, paths, monkeypatch) -> None:
    processing = started(make())
    first_run_done(processing, fake)
    real, failures = layout.raw_logs, []

    def failing(paths):
        if len(failures) < 3:
            failures.append(True)
            raise PermissionError("in use")
        return real(paths)

    monkeypatch.setattr(module.layout, "raw_logs", failing)
    add(paths, "2026-01-01T10-00-00_1.f1raw")

    until(lambda: fake.runs == 2)
    assert len(failures) == 3


def test_a_listing_that_fails_at_the_first_run_does_not_stop_the_thread(
    make, fake, monkeypatch
) -> None:
    real, failures = layout.raw_logs, []

    def failing(paths):
        if not failures:
            failures.append(True)
            raise PermissionError("in use")
        return real(paths)

    monkeypatch.setattr(module.layout, "raw_logs", failing)
    processing = started(make())

    until(lambda: fake.runs == 2)  # what the first run saw isn't known
    stays(lambda: fake.runs == 2)
    until(lambda: not processing.state().running)


def test_a_recording_without_a_session_uid_in_its_name_does_not_loop(make, fake, paths) -> None:
    add(paths, "copy.f1raw")
    add(paths, "notes.txt")
    processing = started(make())
    first_run_done(processing, fake)

    stays(lambda: fake.runs == 1)
    add(paths, "other.f1raw")
    until(lambda: fake.runs == 2)
    stays(lambda: fake.runs == 2)


def test_a_status_file_of_nonsense_does_not_end_the_thread(make, fake, paths) -> None:
    processing = started(make())
    first_run_done(processing, fake)

    paths.status_path.write_text("[1]", encoding="utf-8")
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    time.sleep(0.3)
    recorder(paths, STATE_STOPPED)

    until(lambda: fake.runs == 2)


# ---------------------------------------------------------------- the child goes wrong


def test_a_child_that_ends_without_end(make, fake, paths) -> None:
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    fake.plan(lines=[event("start", total=2), event("session", uid="1", done=1)], code=3)
    processing = started(make())
    first_run_done(processing, fake)

    [problem] = processing.state().problems
    assert problem.message == "Processing stopped unexpectedly (code 3)"
    assert problem.name == module.NO_RECORDING
    assert processing.state().library_revision == 1
    stays(lambda: fake.runs == 1)


def test_a_child_that_cannot_be_started(
    make, tmp_path, paths, spawned, monkeypatch, caplog
) -> None:
    missing = tmp_path / "there" / "is" / "no.exe"
    attempts: list[bool] = []
    real = module.subprocess.Popen

    def counted(*args, **kwargs):
        attempts.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(module.subprocess, "Popen", counted)
    add(paths, "2026-01-01T10-00-00_1.f1raw")
    processing = started(make(command=[str(missing)]))

    until(lambda: not processing.state().running)

    [problem] = processing.state().problems
    assert problem.name == module.NO_RECORDING
    assert problem.message.startswith("Processing couldn't be started (")
    assert not problem.message.endswith(".")
    assert str(tmp_path) not in problem.message
    stays(lambda: not processing.state().running)
    assert len(attempts) == 1
    assert "couldn't be started" in caplog.text


# ---------------------------------------------------------------- the real command


def test_the_child_it_starts(make, paths, spawned, monkeypatch) -> None:
    monkeypatch.setenv("PYTHONPATH", str(SRC))
    processing = started(make(command=None, allow_sync_root=True))
    until(lambda: not processing.state().running)
    [child] = spawned

    assert child.args == [
        sys.executable, "-m", "f1dc.cli.main", "ingest", "--child",
        "--data-dir", str(paths.data_dir), "--allow-sync-root",
    ]
    assert child.kwargs["stdin"] == subprocess.PIPE
    assert child.kwargs["stdout"] == subprocess.PIPE
    assert child.kwargs.get("stderr") is None
    assert child.kwargs["creationflags"] == getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    assert child.poll() == 7  # no raw logs
    assert processing.state().problems == ()


def test_without_the_sync_option(make, spawned, monkeypatch) -> None:
    monkeypatch.setenv("PYTHONPATH", str(SRC))
    processing = started(make(command=None))
    until(lambda: not processing.state().running)
    assert "--allow-sync-root" not in spawned[0].args


# ---------------------------------------------------------------- stop


def test_stop_without_start(make) -> None:
    processing = make()
    processing.stop()
    processing.stop()
    assert not processing.state().running


@pytest.mark.parametrize("server_ready", [False, True], ids=["no server", "in the 0.3 s"])
def test_stop_before_the_first_run(make, fake, server_ready: bool) -> None:
    processing = make()
    processing.start(lambda: server_ready)
    time.sleep(0.1)

    before = time.monotonic()
    processing.stop()

    assert time.monotonic() - before < 1
    assert not processing.state().running
    stays(lambda: fake.runs == 0)


def test_stop_closes_the_stdin_of_the_child(make, fake, spawned) -> None:
    fake.plan(lines=[event("start", total=1)], hold=True)
    processing = started(make())
    until(lambda: processing.state().total == 1)

    before = time.monotonic()
    processing.stop()
    processing.stop()

    assert time.monotonic() - before < 2
    assert spawned[0].poll() == 9
    assert (fake.root / "eof-1").exists()
    assert not processing.state().running
    assert processing.state().problems == (), "ending it on purpose is no problem"
    stays(lambda: fake.runs == 1)


@pytest.mark.parametrize("flood", [False, True], ids=["silent", "writing all the time"])
def test_stop_kills_a_child_that_does_not_end(make, fake, spawned, flood: bool) -> None:
    fake.plan(lines=[START], ignore_stdin=True, hold=True, flood=flood)
    processing = started(make())
    until(lambda: fake.runs == 1)
    time.sleep(0.3)

    before = time.monotonic()
    processing.stop()

    assert 1.9 <= time.monotonic() - before < 6
    assert spawned[0].poll() is not None
    assert not processing.state().running
    assert processing.state().problems == ()


def test_a_child_that_writes_more_than_the_pipe_holds_ends(make, fake, spawned) -> None:
    fake.plan(lines=[event("later", padding="x" * 1000)] * 500 + [event("start", total=5), END])
    processing = started(make())
    first_run_done(processing, fake)
    assert processing.state().total == 5


def test_no_other_process_holds_the_stdin_of_the_child(make, fake, spawned) -> None:
    """Otherwise the child wouldn't notice that the app is gone."""
    fake.plan(lines=[START], hold=True)
    processing = started(make())
    until(lambda: fake.runs == 1)
    if os.name == "nt":
        import msvcrt

        assert not os.get_handle_inheritable(msvcrt.get_osfhandle(spawned[0].stdin.fileno()))
    time.sleep(0.3)  # the child is watching its stdin
    # Inherits every handle that can be inherited.
    other = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], close_fds=False
    )
    try:
        processing.stop()
        assert (fake.root / "eof-1").exists(), "stdin never closed: the child had to be killed"
    finally:
        other.kill()
        other.wait(timeout=10)


# ---------------------------------------------------------------- serve()


@pytest.mark.parametrize("ending", [None, KeyboardInterrupt, RuntimeError])
def test_serve_leaves_no_child_however_it_ends(
    paths, fake, spawned, monkeypatch, ending
) -> None:
    import functools

    import uvicorn

    from f1dc.api import main as api
    from f1dc.cli.port import take_port

    fake.plan(lines=[START], hold=True)
    monkeypatch.setattr(api, "Processing", functools.partial(Processing, command=fake.command))
    seen: list[ProcessingState] = []

    def run(server, sockets=None):
        server.started = True
        until(lambda: fake.runs == 1)
        seen.append(server.config.app.state.processing.state())
        if ending is not None:
            raise ending()

    monkeypatch.setattr(uvicorn.Server, "run", run)

    with take_port("127.0.0.1", 0) as sock:
        if ending is None:
            assert api.serve(paths, sock, process_new=True) == 0
        else:
            with pytest.raises(ending):
                api.serve(paths, sock, process_new=True)

    assert seen[0].running
    assert spawned[0].poll() is not None


def test_serve_without_processing_starts_no_child(paths, spawned, monkeypatch) -> None:
    import uvicorn

    from f1dc.api import main as api
    from f1dc.cli.port import take_port

    seen: list[object] = []
    monkeypatch.setattr(
        uvicorn.Server,
        "run",
        lambda server, sockets=None: seen.append(server.config.app.state.processing),
    )
    with take_port("127.0.0.1", 0) as sock:
        api.serve(paths, sock)
    assert seen == [None]
    assert spawned == []
