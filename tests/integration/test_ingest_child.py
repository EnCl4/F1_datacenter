"""Feature 007, design 4.3 and 5.5 -- ``ingest --child``, the processing the library app starts.

The recordings are real bytes from the committed fixture, with the session uid rewritten so
that there are several sessions. Tests that need the child to be at an exact moment run this
same file with ``-m``: it replaces one function with a wait, then runs the real command, so the
product code has no hooks for it.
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

import f1dc
from f1dc.capture.rawlog import RawLogWriter, Record
from f1dc.capture.status import STATE_RECORDING, RecorderStatus, SessionStatus, write_status
from f1dc.cli import main as cli
from f1dc.config import Paths
from f1dc.ingest import compress, pipeline
from f1dc.ingest.pipeline import EXIT_NO_LOGS, EXIT_OK, EXIT_UNKNOWN_FORMAT, run_ingest
from f1dc.store import catalog, layout
from f1dc.store.lock import write_lock
from f1dc.wire.header import decode_header

REPO = Path(__file__).parents[2]
THIS = "tests.integration.test_ingest_child"

A = "11111111111111111111"
B = "12222222222222222222"
C = "13333333333333333333"
D = "14444444444444444444"

APP_GONE = 9
SESSION_RECORDS = 4000  # about 4 MB, far over the 100 KB of a small recording
SMALL_RECORDS = 60


# ---------------------------------------------------------------- recordings


def name_of(uid: str, hour: int) -> str:
    return f"2026-09-04T{hour:02d}-00-00_{uid}.f1raw"


def write_log(paths: Paths, uid: str, hour: int, records: list[Record], *, fmt: int = 0) -> Path:
    """A raw log of session ``uid``; ``fmt`` replaces the packet format."""
    path = paths.raw_dir / name_of(uid, hour)
    with RawLogWriter(path, 20777) as log:
        for record in records:
            payload = bytearray(record.payload)
            if decode_header(record.payload).session_uid != 0:
                payload[7:15] = int(uid).to_bytes(8, "little")
                if fmt:
                    payload[0:2] = fmt.to_bytes(2, "little")
            log.write(bytes(payload), record.timestamp)
    return path


def write_broken(paths: Paths, uid: str, hour: int, size: int = 200_000) -> Path:
    path = paths.raw_dir / name_of(uid, hour)
    path.write_bytes(b"not a raw log".ljust(size, b"."))
    return path


def write_empty(paths: Paths, uid: str, hour: int) -> Path:
    path = paths.raw_dir / name_of(uid, hour)
    path.write_bytes(b"")
    return path


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


@pytest.fixture(scope="module")
def real(records: list[Record]) -> list[Record]:
    return records[:SESSION_RECORDS]


def events_of(paths: Paths, **kwargs) -> tuple[int, list[dict]]:
    events: list[dict] = []
    code = run_ingest(paths, on_event=events.append, **kwargs)
    return code, events


def recordings_table(paths: Paths, uid: str) -> bytes:
    return (layout.session_dir(paths, uid) / layout.RECORDINGS_FILE).read_bytes()


# ---------------------------------------------------------------- the child process


def environment() -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(Path(f1dc.__file__).parents[1])}


def command(paths: Paths | Path, mode: str | None = None) -> list[str]:
    data_dir = str(paths.data_dir if isinstance(paths, Paths) else paths)
    if mode:
        return [sys.executable, "-m", THIS, mode, data_dir]
    return [sys.executable, "-m", "f1dc.cli.main", "ingest", "--child", "--data-dir", data_dir]


class Child:
    """A running child. Its stdin stays open, as the app keeps it, until the test closes it."""

    def __init__(self, paths: Paths | Path, log: Path, mode: str | None = None) -> None:
        self.log = log
        with log.open("wb") as errors:
            self.process = subprocess.Popen(
                command(paths, mode),
                cwd=REPO,
                env=environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
            )
        self._guard = threading.Timer(90, self.process.kill)
        self._guard.start()

    def event(self) -> dict:
        line = self.process.stdout.readline()
        assert line, f"no more events:\n{self.stderr}"
        return json.loads(line.decode("utf-8"))

    def finish(self, timeout: float = 60) -> tuple[int, list[dict]]:
        """Wait for it to end by itself; every line left on stdout must be an event."""
        code = self.process.wait(timeout=timeout)
        lines = self.process.stdout.read().decode("utf-8").splitlines()
        return code, [json.loads(line) for line in lines]

    @property
    def stderr(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def close(self) -> None:
        self._guard.cancel()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=10)
        for stream in (self.process.stdin, self.process.stdout):
            if not stream.closed:
                stream.close()


@pytest.fixture
def start(tmp_path: Path):
    children: list[Child] = []

    def start(paths: Paths | Path, mode: str | None = None) -> Child:
        children.append(Child(paths, tmp_path / f"stderr-{len(children)}.txt", mode))
        return children[-1]

    yield start
    for child in children:
        child.close()


def wait_for(path: Path, child: Child) -> None:
    deadline = time.monotonic() + 60
    while not path.exists():
        assert child.process.poll() is None, child.stderr
        assert time.monotonic() < deadline, f"it never made {path.name}"
        time.sleep(0.01)


# ---------------------------------------------------------------- design 4.3, the events


def test_two_good_recordings_and_a_broken_one(paths: Paths, real, start) -> None:
    write_log(paths, A, 10, real)
    write_log(paths, B, 11, real)
    broken = write_broken(paths, C, 12)

    child = start(paths)
    # It ends by itself, although its stdin is still open.
    code, events = child.finish()

    assert code == EXIT_OK
    assert events == [
        {"event": "start", "total": 3},
        {"event": "session", "uid": A, "done": 1},
        {"event": "session", "uid": B, "done": 2},
        {
            "event": "problem",
            "name": broken.name,
            "message": "the file is damaged or isn't a recording",
            "done": 3,
        },
        {"event": "end", "exit_code": 0},
    ]
    # The report for people, the printed one and the logged one, is on stderr.
    assert "ingested 2 session(s) from 2 log(s)" in child.stderr
    assert f"error: {broken.name}" in child.stderr
    assert "Traceback" in child.stderr
    assert list(layout.readable_session_dirs(paths)) == [A, B]
    assert sorted(p.name for p in paths.raw_dir.iterdir()) == [
        name_of(A, 10) + ".zst", name_of(B, 11) + ".zst", name_of(C, 12)
    ]


def test_total_leaves_out_what_is_known_not_to_need_work(paths: Paths, real) -> None:
    write_log(paths, A, 10, real)
    gone = write_log(paths, B, 11, real)
    run_ingest(paths, compress_logs=False)  # A is now current
    gone.unlink()
    write_log(paths, B, 12, real)  # B would shrink
    write_log(paths, C, 13, real)  # being recorded
    write_log(paths, D, 14, real)  # new
    session = SessionStatus(C, track_id=16, session_type=10, current_lap=1, started_late=False)
    write_status(paths.status_path, RecorderStatus(state=STATE_RECORDING, session=session))

    code, events = events_of(paths)

    assert code == EXIT_OK
    assert events == [{"event": "start", "total": 1}, {"event": "session", "uid": D, "done": 1}]


def test_start_is_sent_when_there_is_nothing_to_do(paths: Paths, real) -> None:
    write_log(paths, A, 10, real)
    run_ingest(paths)
    assert events_of(paths) == (EXIT_OK, [{"event": "start", "total": 0}])


def test_a_session_with_nothing_to_show_is_skipped_in_silence(paths: Paths, real) -> None:
    """A recording in a format this build doesn't know: no problem is sent (Enzo, 2026-12-27)."""
    write_log(paths, A, 10, real)
    write_log(paths, B, 11, real, fmt=2099)

    code, events = events_of(paths)

    assert code == EXIT_UNKNOWN_FORMAT
    assert events == [
        {"event": "start", "total": 2},
        {"event": "session", "uid": A, "done": 1},
        {"event": "skipped", "done": 2},
    ]


def test_a_compression_that_fails_is_a_problem_without_done(
    paths: Paths, real, monkeypatch
) -> None:
    log = write_log(paths, A, 10, real)
    monkeypatch.setattr(compress, "_verify", lambda *_: False)

    code, events = events_of(paths)

    assert code == EXIT_OK
    assert events == [
        {"event": "start", "total": 1},
        {"event": "session", "uid": A, "done": 1},
        {
            "event": "problem",
            "name": log.name,
            "message": "compression failed, original kept (compressed copy of "
            f"{log.name} did not verify; original kept)",
        },
    ]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ValueError("first line.\n  second line.. "), "first line. second line"),
        (MemoryError(), "MemoryError"),
    ],
)
def test_a_message_is_one_line_without_a_full_stop(
    paths: Paths, real, monkeypatch, error: Exception, message: str
) -> None:
    log = write_log(paths, A, 10, real)
    write_log(paths, A, 11, real)

    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(pipeline, "ingest_recordings", fail)
    _, events = events_of(paths)

    assert events[1] == {
        "event": "problem",
        "name": f"{log.name}, {name_of(A, 11)}",
        "message": message,
        "done": 1,
    }


def test_a_named_recording_that_does_not_exist_is_a_problem(paths: Paths) -> None:
    _, events = events_of(paths, explicit=[paths.raw_dir / name_of(A, 10)])
    assert events == [
        {"event": "problem", "name": name_of(A, 10), "message": "the file does not exist"},
        {"event": "start", "total": 0},
    ]


# ---------------------------------------------------------------- design 4.3, start and end


def test_no_recordings_at_all(paths: Paths, start) -> None:
    code, events = start(paths).finish()
    assert code == EXIT_NO_LOGS
    assert events == [{"event": "start", "total": 0}, {"event": "end", "exit_code": 7}]


def test_another_writer_is_busy(paths: Paths, real, start) -> None:
    write_log(paths, A, 10, real)
    with write_lock(paths, "delete"):
        code, events = start(paths).finish()
    assert code == pipeline.EXIT_BUSY
    assert events == [{"event": "start", "total": 0}, {"event": "end", "exit_code": 8}]


def test_an_unexpected_exception(paths: Paths, real, start) -> None:
    write_log(paths, A, 10, real)
    child = start(paths, "raise")
    code, events = child.finish()
    assert code == 1
    assert events == [{"event": "start", "total": 0}, {"event": "end", "exit_code": 1}]
    assert "Traceback" in child.stderr
    assert "RuntimeError: boom" in child.stderr


def test_a_data_folder_that_cannot_be_used(tmp_path: Path, start) -> None:
    child = start(tmp_path / "OneDrive" / "data")
    code, events = child.finish()
    assert code == 4
    assert events == [{"event": "start", "total": 0}, {"event": "end", "exit_code": 4}]
    assert "cloud-sync" in child.stderr


def test_the_option_is_hidden(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["ingest", "--help"])
    assert "--child" not in capsys.readouterr().out


# ---------------------------------------------------------------- design 5.5


def test_small_recordings_come_first_and_are_not_counted(
    paths: Paths, records: list[Record], real
) -> None:
    write_log(paths, A, 10, real)
    small = write_log(paths, B, 11, records[:SMALL_RECORDS])
    broken = write_broken(paths, C, 12, size=4000)
    menu = [r for r in records if decode_header(r.payload).session_uid == 0]
    assert menu and small.stat().st_size < pipeline.SMALL_SESSION_BYTES
    write_log(paths, D, 13, menu)  # holds no session: nothing to say

    code, events = events_of(paths)

    assert code == EXIT_OK
    assert events == [
        {"event": "session", "uid": B},
        {
            "event": "problem",
            "name": broken.name,
            "message": "the file is damaged or isn't a recording",
        },
        {"event": "start", "total": 1},
        {"event": "session", "uid": A, "done": 1},
    ]


def test_an_empty_recording_is_skipped_in_silence(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = write_empty(paths, A, 10)

    assert events_of(paths) == (EXIT_OK, [{"event": "start", "total": 0}])
    assert capsys.readouterr().err == ""
    assert run_ingest(paths) == EXIT_OK
    assert capsys.readouterr().err == ""
    assert empty.stat().st_size == 0
    assert list(layout.readable_session_dirs(paths)) == []


@pytest.mark.parametrize("child", [False, True])
def test_an_empty_recording_of_a_session_changes_nothing_in_it(
    paths: Paths, real, child: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    log = write_log(paths, A, 10, real)
    empty = write_empty(paths, A, 11)
    on_event = (lambda _event: None) if child else None

    assert run_ingest(paths, on_event=on_event) == EXIT_OK
    assert catalog.stored_recording_ids(paths) == {A: {log.name.removesuffix(".f1raw")}}
    before = recordings_table(paths, A)
    assert run_ingest(paths, on_event=on_event) == EXIT_OK

    assert recordings_table(paths, A) == before, "it was built again"
    assert capsys.readouterr().err == ""
    assert empty.stat().st_size == 0


def test_an_empty_recording_added_later_changes_nothing(
    paths: Paths, real, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(paths, A, 10, real)
    run_ingest(paths)
    before = recordings_table(paths, A)
    write_empty(paths, A, 11)

    assert events_of(paths) == (EXIT_OK, [{"event": "start", "total": 0}])

    assert recordings_table(paths, A) == before
    assert capsys.readouterr().err == ""


# ---------------------------------------------------------------- the app is gone


def assert_nothing_is_lost(paths: Paths, original: bytes) -> None:
    """The recording is whole, nobody holds the lock, and the next run finishes the work."""
    assert (paths.raw_dir / name_of(A, 10)).read_bytes() == original
    assert run_ingest(paths) == EXIT_OK
    assert list(layout.readable_session_dirs(paths)) == [A]
    assert [p.name for p in paths.raw_dir.iterdir()] == [name_of(A, 10) + ".zst"]


@pytest.mark.parametrize("mode", ["wait-processing", "wait-compressing"])
def test_closing_stdin_ends_it_at_once(paths: Paths, real, start, mode: str) -> None:
    original = write_log(paths, A, 10, real).read_bytes()
    child = start(paths, mode)
    assert child.event() == {"event": "start", "total": 1}
    if mode == "wait-compressing":
        # Sent when the session is in place, before its recordings are compressed.
        assert child.event() == {"event": "session", "uid": A, "done": 1}
        assert (layout.session_dir(paths, A) / layout.SESSION_FILE).exists()
    wait_for(paths.data_dir / "reached", child)

    child.process.stdin.close()

    assert child.finish(timeout=2) == (APP_GONE, [])
    assert_nothing_is_lost(paths, original)


def test_stdin_that_is_closed_from_the_start(paths: Paths, real, start) -> None:
    original = write_log(paths, A, 10, real).read_bytes()
    child = start(paths, "wait-processing")
    child.process.stdin.close()
    code, _ = child.finish(timeout=10)
    assert code == APP_GONE
    assert_nothing_is_lost(paths, original)


def test_nobody_reading_stdout_ends_it(paths: Paths, real, start) -> None:
    original = write_log(paths, A, 10, real).read_bytes()
    child = start(paths, "wait-for-go")
    assert child.event() == {"event": "start", "total": 1}
    child.process.stdout.close()
    (paths.data_dir / "go").touch()

    assert child.process.wait(timeout=30) == APP_GONE
    # The first event it couldn't send: the session is in place, the recording not yet touched.
    assert (layout.session_dir(paths, A) / layout.SESSION_FILE).exists()
    assert_nothing_is_lost(paths, original)


@pytest.mark.skipif(os.name != "nt", reason="waits on a Windows process handle")
def test_a_killed_app_takes_the_child_with_it(paths: Paths, real, tmp_path: Path) -> None:
    import ctypes

    original = write_log(paths, A, 10, real).read_bytes()
    with (tmp_path / "app-stderr.txt").open("wb") as errors:
        app = subprocess.Popen(
            command(paths, "app"),
            cwd=REPO, env=environment(), stdout=subprocess.PIPE, stderr=errors,
        )
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = None
    try:
        pid = int(app.stdout.readline())
        synchronize, query, terminate = 0x100000, 0x1000, 0x1
        handle = kernel.OpenProcess(synchronize | query | terminate, False, pid)
        assert handle
        deadline = time.monotonic() + 60
        while not (paths.data_dir / "reached").exists():
            assert time.monotonic() < deadline, "the child never got to processing"
            time.sleep(0.01)

        app.kill()

        assert kernel.WaitForSingleObject(handle, 2000) == 0, "the child is still running"
        code = ctypes.c_uint32()
        assert kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        assert code.value == APP_GONE
    finally:
        app.kill()
        app.wait(timeout=10)
        app.stdout.close()
        if handle:
            kernel.TerminateProcess(handle, 1)  # nothing to do unless the test failed
            kernel.CloseHandle(handle)
    assert_nothing_is_lost(paths, original)


# ---------------------------------------------------------------- the processes of the tests


def _wait_here(data_dir: Path) -> None:
    (data_dir / "reached").touch()
    time.sleep(60)


def _run_as(mode: str, data_dir: Path) -> int:
    """Change one function as ``mode`` says, then run the real ``ingest --child``."""
    if mode == "app":
        child = subprocess.Popen(
            command(data_dir, "wait-processing"),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        print(child.pid, flush=True)
        time.sleep(60)
        return 0

    real_ingest = pipeline.ingest_recordings
    if mode == "raise":

        def recover(_paths):
            raise RuntimeError("boom")

        layout.recover = recover
    elif mode == "wait-processing":
        pipeline.ingest_recordings = lambda *a, **k: _wait_here(data_dir)
    elif mode == "wait-for-go":

        def ingest_when_told(*args, **kwargs):
            while not (data_dir / "go").exists():
                time.sleep(0.01)
            return real_ingest(*args, **kwargs)

        pipeline.ingest_recordings = ingest_when_told
    elif mode == "wait-compressing":
        real_compressor = compress.zstandard.ZstdCompressor

        class HalfCompressor:
            def __init__(self, **kwargs):
                self.real = real_compressor(**kwargs)

            def copy_stream(self, source, target, **_kwargs):
                target.write(self.real.compress(source.read(1 << 20))[:-100])
                target.flush()
                _wait_here(data_dir)

        compress.zstandard.ZstdCompressor = HalfCompressor
    else:
        raise ValueError(mode)
    return cli.main(["ingest", "--child", "--data-dir", str(data_dir)])


if __name__ == "__main__":
    raise SystemExit(_run_as(sys.argv[1], Path(sys.argv[2])))
