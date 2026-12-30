"""Opening the library: take the port, open the browser, then load the server, and only then
process new recordings (feature 007).

The tests of real `f1dc` processes use a free port and a temporary data folder. No real
browser is ever opened: ``BROWSER`` points at a small helper that writes down the time and
the URL, and a ``sitecustomize`` in the children drops every other browser, so a failing
helper can't fall back to a real one. The same file can hold the processing child back:
with ``F1DC_TEST_GATE`` set to a folder, the child waits for ``go-N`` in it before it reads
the recordings of the Nth session it builds.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from f1dc.capture.rawlog import Record
from f1dc.capture.status import STATE_LISTENING, STATE_STOPPED, RecorderStatus, write_status
from f1dc.cli.port import is_our_library, take_port
from f1dc.config import Paths
from f1dc.ingest.pipeline import run_ingest
from f1dc.wire.header import decode_header
from tests.integration.test_ingest_child import (
    SESSION_RECORDS,
    A,
    B,
    C,
    D,
    name_of,
    write_broken,
    write_empty,
    write_log,
)

SRC = Path(__file__).resolve().parents[2] / "src"
HOST = "127.0.0.1"

#: The browser of the tests. It must always exit 0, or `webbrowser` would try another one.
BROWSER_HELPER = """
import json, os, subprocess, sys, time

entry = {"time": time.time(), "url": sys.argv[1]}
try:
    fetcher = os.environ.get("F1DC_TEST_FETCHER")
    if fetcher:
        sent = os.environ["F1DC_TEST_SENT"]
        result = os.environ["F1DC_TEST_RESULT"]
        subprocess.Popen(
            [sys.executable, fetcher, sys.argv[1], sent, result],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 10
        while not os.path.exists(sent) and time.time() < deadline:
            time.sleep(0.01)
        # `f1dc open` waits for this process, so the server can't have been loaded yet.
        time.sleep(0.5)
        entry["sent"] = os.path.exists(sent)
        entry["answered_early"] = os.path.exists(result)
finally:
    with open(os.environ["F1DC_TEST_BROWSER_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\\n")
"""

#: Asks for a page the way a browser does: send the request, then wait for the answer.
FETCHER = """
import http.client, os, sys
from urllib.parse import urlsplit

url, sent, result = sys.argv[1:]
target = urlsplit(url)
connection = http.client.HTTPConnection(target.hostname, target.port, timeout=30)
connection.request("GET", "/api/health")
open(sent, "w").close()
try:
    status = str(connection.getresponse().status)
except Exception as exc:
    status = repr(exc)
with open(result + ".part", "w") as out:
    out.write(status)
os.replace(result + ".part", result)
"""

ONLY_THE_HELPER = """
import webbrowser
webbrowser.get()
del webbrowser._tryorder[1:]

import os, sys, time

gate = os.environ.get("F1DC_TEST_GATE")
if gate and "--child" in sys.orig_argv:
    from f1dc.ingest import pipeline

    build, built = pipeline.ingest_recordings, []

    def when_told(*args, **kwargs):
        built.append(True)
        while not os.path.exists(os.path.join(gate, "go-" + str(len(built)))):
            time.sleep(0.01)
        return build(*args, **kwargs)

    pipeline.ingest_recordings = when_told
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def get_json(port: int, path: str, timeout_s: float = 10.0) -> dict:
    """The answer of the library; anything but 200 raises."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://{HOST}:{port}{path}", timeout=timeout_s) as answer:
        assert answer.status == 200
        return json.load(answer)


def get_health(port: int) -> dict:
    return get_json(port, "/api/health", timeout_s=2.0)


def processing_of(port: int) -> dict:
    return get_json(port, "/api/status")["processing"]


def session_uids(port: int) -> list[str]:
    items = get_json(port, "/api/sessions?limit=200")["items"]
    return sorted(item["session_uid"] for item in items)


def until(condition, timeout_s: float = 60.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.05)


class Launcher:
    """Starts `f1dc` processes and ends all of them afterwards."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.browser_log = root / "browser.log"
        self.processes: list[subprocess.Popen] = []

        tools = root / "tools"
        tools.mkdir()
        (tools / "browser.py").write_text(BROWSER_HELPER, encoding="utf-8")
        (tools / "fetcher.py").write_text(FETCHER, encoding="utf-8")
        (tools / "sitecustomize.py").write_text(ONLY_THE_HELPER, encoding="utf-8")
        self.tools = tools

        # `webbrowser` splits BROWSER like a POSIX shell, which eats backslashes.
        command = f'"{Path(sys.executable).as_posix()}" "{(tools / "browser.py").as_posix()}" %s'
        self.env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(tools), str(SRC)]),
            "PYTHONUNBUFFERED": "1",
            "BROWSER": command,
            "F1DC_TEST_BROWSER_LOG": str(self.browser_log),
        }

    def data_dir(self, name: str = "data") -> Path:
        path = self.root / name
        path.mkdir(exist_ok=True)
        return path

    def start(self, *args: str, env: dict[str, str] | None = None) -> subprocess.Popen:
        output = self.root / f"output-{len(self.processes)}.txt"
        with output.open("wb") as out:
            process = subprocess.Popen(
                [sys.executable, "-m", "f1dc.cli.main", *args],
                env={**self.env, **(env or {})},
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        process.output = output
        self.processes.append(process)
        return process

    def run(self, *args: str) -> tuple[int, str]:
        process = self.start(*args)
        code = process.wait(timeout=60)
        return code, process.output.read_text(encoding="utf-8", errors="replace")

    def library(
        self, port: int, data_dir: Path, env: dict[str, str] | None = None
    ) -> subprocess.Popen:
        """A library that is running and has answered."""
        process = self.start("open", "--data-dir", str(data_dir), "--port", str(port), env=env)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            assert process.poll() is None, process.output.read_text(errors="replace")
            try:
                get_health(port)
                return process
            except OSError:
                time.sleep(0.05)
        pytest.fail(f"no answer:\n{process.output.read_text(errors='replace')}")

    def browser_calls(self) -> list[dict]:
        if not self.browser_log.exists():
            return []
        return [json.loads(line) for line in self.browser_log.read_text("utf-8").splitlines()]

    def close(self) -> None:
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


@pytest.fixture
def launcher(tmp_path: Path):
    launcher = Launcher(tmp_path)
    # Before anything can call the browser: the children would use the helper, from this copy.
    probe = subprocess.run(
        [sys.executable, "-c", "import f1dc, webbrowser; print(f1dc.__file__); "
         "print(webbrowser._tryorder)"],
        env=launcher.env, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert Path(probe[0]).is_relative_to(SRC)
    assert "browser.py" in probe[1] and probe[1].count("%s") == 1
    try:
        yield launcher
    finally:
        launcher.close()


@contextmanager
def other_program(body: bytes, status: int = 200):
    """A program that is not the library, listening on a free port."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer((HOST, 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


# ---------------------------------------------------------------------------
# cli/port.py
# ---------------------------------------------------------------------------


def test_take_port_gives_a_listening_socket_or_none() -> None:
    port = free_port()
    sock = take_port(HOST, port)
    assert sock is not None
    with sock:
        # Listening already: a request waits instead of being refused.
        with socket.create_connection((HOST, port), timeout=2):
            pass
        assert take_port(HOST, port) is None


def test_a_taken_port_cannot_be_shared() -> None:
    """Without SO_EXCLUSIVEADDRUSE, Windows may let two programs share the port."""
    port = free_port()
    with take_port(HOST, port), socket.socket() as intruder:
        intruder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            intruder.bind((HOST, port))


def health_body(data_dir: Path, status: str = "ok") -> bytes:
    return json.dumps({"status": status, "data_dir": str(data_dir)}).encode()


def test_our_library_is_the_one_with_the_same_data_folder(tmp_path: Path) -> None:
    with other_program(health_body(tmp_path / "data")) as port:
        assert is_our_library(HOST, port, tmp_path / "data")
        assert is_our_library(HOST, port, tmp_path / "x" / ".." / "data")
        assert not is_our_library(HOST, port, tmp_path / "other")


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"<html>hello</html>", 200),
        (b"[1, 2]", 200),
        (b'{"status": "ok"}', 200),
        (b'{"status": "ok", "data_dir": 5}', 200),
        (b"not found", 404),
    ],
)
def test_another_program_is_not_our_library(tmp_path: Path, body: bytes, status: int) -> None:
    with other_program(body, status) as port:
        assert not is_our_library(HOST, port, tmp_path)


def test_a_library_that_is_not_ok_is_not_ours(tmp_path: Path) -> None:
    with other_program(health_body(tmp_path, status="broken")) as port:
        assert not is_our_library(HOST, port, tmp_path)


def test_no_answer_is_not_our_library(tmp_path: Path) -> None:
    with socket.socket() as silent:
        silent.bind((HOST, 0))
        silent.listen()
        start = time.monotonic()
        assert not is_our_library(HOST, silent.getsockname()[1], tmp_path, timeout_s=0.3)
        assert time.monotonic() - start < 3
    assert not is_our_library(HOST, free_port(), tmp_path, timeout_s=0.3)


# ---------------------------------------------------------------------------
# The order of steps (design 5.1)
# ---------------------------------------------------------------------------

#: Runs a command up to the moment the server would be loaded, and reports what it did.
ORDER_PROBE = textwrap.dedent(
    """
    import json, socket, sys, webbrowser

    port = int(sys.argv[1])
    events = []

    def port_is_taken():
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                return True
        return False

    def browser(url, *args, **kwargs):
        events.append(["browser", url, port_is_taken()])
        return True

    webbrowser.open = browser

    class StopAtServer:
        def find_spec(self, name, path=None, target=None):
            if name != "f1dc.api.main":
                return None
            heavy = ("fastapi", "duckdb", "pyarrow", "uvicorn")
            loaded = sorted(
                m for m in sys.modules
                if m.split(".")[0] in heavy or m.startswith("f1dc.ingest.pipeline")
            )
            events.append(["server", loaded, port_is_taken()])
            print(json.dumps(events))
            sys.exit(0)

    sys.meta_path.insert(0, StopAtServer())

    from f1dc.cli.main import main

    sys.exit(main(sys.argv[2:]))
    """
)


@pytest.mark.parametrize(
    ("command", "opens_browser"),
    [(["open"], True), (["serve", "--open"], True), (["serve"], False)],
)
def test_port_then_browser_then_server(
    launcher: Launcher, command: list[str], opens_browser: bool
) -> None:
    probe = launcher.tools / "order_probe.py"
    probe.write_text(ORDER_PROBE, encoding="utf-8")
    port = free_port()

    done = subprocess.run(
        [sys.executable, str(probe), str(port), *command,
         "--data-dir", str(launcher.data_dir()), "--port", str(port)],
        env=launcher.env, capture_output=True, text=True, timeout=60,
    )

    assert done.returncode == 0, done.stderr
    expected = [["browser", f"http://{HOST}:{port}/", True]] if opens_browser else []
    expected.append(["server", [], True])
    assert json.loads(done.stdout.splitlines()[-1]) == expected


def test_a_page_request_sent_before_the_server_is_loaded_is_answered(
    launcher: Launcher,
) -> None:
    sent, result = launcher.root / "sent", launcher.root / "result"
    port = free_port()

    launcher.library(
        port,
        launcher.data_dir(),
        env={
            "F1DC_TEST_FETCHER": str(launcher.tools / "fetcher.py"),
            "F1DC_TEST_SENT": str(sent),
            "F1DC_TEST_RESULT": str(result),
        },
    )

    deadline = time.monotonic() + 30
    while not result.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert result.read_text() == "200"
    [call] = launcher.browser_calls()
    assert call["url"] == f"http://{HOST}:{port}/"
    assert call["sent"] is True
    assert call["answered_early"] is False


# ---------------------------------------------------------------------------
# R1.3: the port is taken
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "opens_browser"),
    [(["open"], True), (["serve", "--open"], True), (["serve"], False)],
)
def test_a_library_already_running_is_opened_instead(
    launcher: Launcher, command: list[str], opens_browser: bool
) -> None:
    port, data_dir = free_port(), launcher.data_dir()
    first = launcher.library(port, data_dir)
    before = len(launcher.browser_calls())

    code, output = launcher.run(*command, "--data-dir", str(data_dir), "--port", str(port))

    assert code == 0, output
    assert "another program" not in output
    assert "Traceback" not in output and "error" not in output.lower()
    calls = launcher.browser_calls()[before:]
    if opens_browser:
        [call] = calls
        assert call["url"] == f"http://{HOST}:{port}/"
    else:
        assert calls == []
    assert first.poll() is None
    assert get_health(port)["status"] == "ok"


@pytest.mark.parametrize("command", [["serve", "--open"], ["open"]])
def test_the_running_library_is_opened_within_one_second(
    launcher: Launcher, command: list[str]
) -> None:
    port, data_dir = free_port(), launcher.data_dir()
    launcher.library(port, data_dir)

    took = []
    for _ in range(5):  # other tests may keep the PC busy: one try inside the limit is enough
        before = len(launcher.browser_calls())
        started = time.time()
        code, output = launcher.run(*command, "--data-dir", str(data_dir), "--port", str(port))
        assert code == 0, output
        [call] = launcher.browser_calls()[before:]
        took.append(call["time"] - started)
        if took[-1] <= 1.0:
            return
    pytest.fail(f"never within 1 s: {took}")


@pytest.mark.parametrize("command", [["open"], ["serve", "--open"]])
def test_a_port_used_by_another_program(launcher: Launcher, command: list[str]) -> None:
    with other_program(b"something else") as port:
        code, output = launcher.run(
            *command, "--data-dir", str(launcher.data_dir()), "--port", str(port)
        )

    assert code == 1, output
    assert f"Port {port} is used by another program. Close it, or use --port." in output
    assert "Traceback" not in output
    assert launcher.browser_calls() == []


def test_a_library_with_another_data_folder_is_not_ours(launcher: Launcher) -> None:
    port = free_port()
    launcher.library(port, launcher.data_dir())
    before = len(launcher.browser_calls())

    code, output = launcher.run(
        "open", "--data-dir", str(launcher.data_dir("other")), "--port", str(port)
    )

    assert code == 1, output
    assert f"Port {port} is used by another program." in output
    assert len(launcher.browser_calls()) == before


# ---------------------------------------------------------------------------
# The app without processing
# ---------------------------------------------------------------------------


def test_the_app_starts_without_processing(tmp_path: Path) -> None:
    from f1dc.api.main import create_app

    assert create_app(Paths(tmp_path)).state.processing is None


def test_serve_processes_nothing(launcher: Launcher, records: list[Record]) -> None:
    paths = library_paths(launcher)
    log = write_log(paths, A, 10, records[:SESSION_RECORDS])
    port = free_port()
    launcher.start("serve", "--data-dir", str(paths.data_dir), "--port", str(port))
    until(lambda: answers(port))

    time.sleep(1.5)

    assert processing_of(port) == NOTHING
    assert session_uids(port) == []
    assert log.exists()


# ---------------------------------------------------------------------------
# Processing while the library is open (design 5.2)
# ---------------------------------------------------------------------------

NOTHING = {"running": False, "done": 0, "total": 0, "library_revision": 0, "problems": []}
EMPTY_LIBRARY = "no recordings yet -- start the recorder and drive a session first"


def library_paths(launcher: Launcher) -> Paths:
    paths = Paths(launcher.data_dir())
    paths.ensure()
    return paths


def answers(port: int) -> bool:
    try:
        get_health(port)
    except OSError:
        return False
    return True


def output_of(process: subprocess.Popen) -> str:
    return process.output.read_text(encoding="utf-8", errors="replace")


def gated(launcher: Launcher) -> tuple[Path, dict[str, str]]:
    gate = launcher.root / "gate"
    gate.mkdir()
    return gate, {"F1DC_TEST_GATE": str(gate)}


def test_the_console_says_that_the_library_is_empty(launcher: Launcher) -> None:
    port = free_port()
    app = launcher.library(port, launcher.data_dir())

    until(lambda: not processing_of(port)["running"])

    assert processing_of(port) == NOTHING
    output = output_of(app)
    assert EMPTY_LIBRARY in output
    assert "no raw logs found" in output, "what the processing did"


def test_the_list_and_a_lap_are_answered_while_recordings_are_processed(
    launcher: Launcher, records: list[Record]
) -> None:
    """R2.1: 50 of 50, with all the sessions that existed before, one of them replaced."""
    paths = library_paths(launcher)
    first_part = records[:SESSION_RECORDS]
    write_log(paths, A, 10, first_part)
    write_log(paths, B, 11, first_part)
    assert run_ingest(paths) == 0
    # A second part of A, so that A is replaced, and two new sessions.
    write_log(paths, A, 12, records[SESSION_RECORDS : 2 * SESSION_RECORDS])
    write_log(paths, C, 13, first_part)
    write_log(paths, D, 14, first_part)

    gate, env = gated(launcher)
    port = free_port()
    app = launcher.library(port, paths.data_dir, env=env)

    # Open first, process later: the library answers while nothing has been built yet.
    until(lambda: processing_of(port)["total"] == 3)
    assert processing_of(port) == {**NOTHING, "running": True, "total": 3}
    assert session_uids(port) == [A, B]
    lap = get_json(port, f"/api/sessions/{A}/laps")["items"][0]["lap_number"]
    trace = f"/api/sessions/{A}/laps/{lap}/trace"
    assert get_json(port, trace)

    asked, state = 0, processing_of(port)
    while asked < 50 or state["done"] < 2:
        if asked == 5:
            (gate / "go-1").touch()  # A is replaced
        if asked == 20:
            (gate / "go-2").touch()  # C appears
        assert {A, B} <= set(session_uids(port))
        assert get_json(port, trace)
        asked += 1
        state = processing_of(port)
        assert state["running"], output_of(app)
        assert asked < 2000, output_of(app)
    assert state["library_revision"] == 2

    (gate / "go-3").touch()
    until(lambda: not processing_of(port)["running"])

    assert processing_of(port) == {**NOTHING, "done": 3, "total": 3, "library_revision": 3}
    assert session_uids(port) == [A, B, C, D]
    assert "ingested 3 session(s) from 4 log(s)" in output_of(app), "what the processing did"
    assert EMPTY_LIBRARY not in output_of(app)


def test_a_recording_added_while_the_recorder_is_open_waits_for_it_to_stop(
    launcher: Launcher, records: list[Record]
) -> None:
    """R2.2."""
    paths = library_paths(launcher)
    port = free_port()
    launcher.library(port, paths.data_dir)
    until(lambda: not processing_of(port)["running"])

    def recorder(state: str) -> None:
        write_status(paths.status_path, RecorderStatus(state=state))

    recorder(STATE_LISTENING)
    log = write_log(paths, A, 10, records[:SESSION_RECORDS])
    open_until = time.monotonic() + 11  # two of the checks that run every 5 s
    while time.monotonic() < open_until:
        recorder(STATE_LISTENING)  # a status that is 10 s old would count as stopped
        assert processing_of(port) == NOTHING
        assert log.exists()
        time.sleep(0.5)

    recorder(STATE_STOPPED)
    stopped = time.monotonic()
    until(lambda: processing_of(port)["library_revision"] == 1)

    assert time.monotonic() - stopped < 15
    until(lambda: not processing_of(port)["running"])
    assert session_uids(port) == [A]


def test_small_recordings_without_a_session_show_nothing(
    launcher: Launcher, records: list[Record]
) -> None:
    """R2.3: what the recorder leaves from the game's menus."""
    paths = library_paths(launcher)
    menu = [r for r in records if decode_header(r.payload).session_uid == 0]
    write_log(paths, A, 10, menu)
    write_log(paths, B, 11, menu)
    empty = write_empty(paths, C, 12)

    port = free_port()
    app = launcher.library(port, paths.data_dir)
    state = processing_of(port)
    while state["running"]:
        assert (state["total"], state["problems"]) == (0, [])
        time.sleep(0.02)
        state = processing_of(port)

    time.sleep(6)  # the next check: compressing them started no new run

    assert processing_of(port) == NOTHING
    assert session_uids(port) == []
    assert output_of(app).count("ingested ") == 1
    assert empty.stat().st_size == 0
    assert sorted(p.name.split(".f1raw")[0] + ".f1raw" for p in paths.raw_dir.iterdir()) == [
        name_of(A, 10), name_of(B, 11), name_of(C, 12)
    ]


def test_one_broken_recording_among_three(launcher: Launcher, records: list[Record]) -> None:
    """R2.4."""
    paths = library_paths(launcher)
    write_log(paths, A, 10, records[:SESSION_RECORDS])
    write_log(paths, B, 11, records[:SESSION_RECORDS])
    broken = write_broken(paths, C, 12)
    content = broken.read_bytes()

    port = free_port()
    launcher.library(port, paths.data_dir)
    until(lambda: not processing_of(port)["running"])

    assert session_uids(port) == [A, B]
    assert processing_of(port) == {
        "running": False,
        "done": 3,
        "total": 3,
        "library_revision": 2,
        "problems": [
            {"name": broken.name, "message": "the file is damaged or isn't a recording"}
        ],
    }
    assert broken.read_bytes() == content


def family_of(pid: int) -> list[int]:
    """The processes that ``pid`` started, and theirs."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_char * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    parents = {}
    try:
        entry = Entry(dwSize=ctypes.sizeof(Entry))
        more = kernel.Process32First(snapshot, ctypes.byref(entry))
        while more:
            parents[entry.th32ProcessID] = entry.th32ParentProcessID
            more = kernel.Process32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    family = [pid]
    for parent in family:
        family += [p for p, of in parents.items() if of == parent and p not in family]
    return family[1:]


@pytest.mark.skipif(os.name != "nt", reason="waits on Windows process handles")
def test_no_process_is_left_after_the_app_is_killed_while_processing(
    launcher: Launcher, records: list[Record]
) -> None:
    """Q2."""
    import ctypes

    paths = library_paths(launcher)
    log = write_log(paths, A, 10, records[:SESSION_RECORDS])
    original = log.read_bytes()
    _, env = gated(launcher)  # never opened: the child stays in the middle of its work
    port = free_port()
    app = launcher.library(port, paths.data_dir, env=env)
    until(lambda: processing_of(port)["total"] == 1)
    child = json.loads((paths.derived_dir / ".write.lock").read_text(encoding="utf-8"))["pid"]
    family = family_of(app.pid)
    assert child in family

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    synchronize, terminate = 0x100000, 0x1
    handles = [kernel.OpenProcess(synchronize | terminate, False, pid) for pid in family]
    handles = [handle for handle in handles if handle]  # one that already ended has none
    assert handles
    try:
        app.kill()
        deadline = time.monotonic() + 2
        for handle in handles:
            left_ms = max(0, int((deadline - time.monotonic()) * 1000))
            assert kernel.WaitForSingleObject(handle, left_ms) == 0, "a process is still running"
    finally:
        for handle in handles:
            kernel.TerminateProcess(handle, 1)  # nothing to do unless the test failed
            kernel.CloseHandle(handle)
    assert log.read_bytes() == original


def test_the_default_browser_of_windows_is_asked_directly(monkeypatch) -> None:
    from f1dc.cli import main as cli

    asked: list[tuple[str, str]] = []
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(webbrowser, "open", lambda url: asked.append(("webbrowser", url)))
    monkeypatch.setattr(os, "startfile", lambda url: asked.append(("windows", url)), raising=False)

    monkeypatch.delenv("BROWSER", raising=False)
    cli._open_browser("http://a/")
    monkeypatch.setenv("BROWSER", "another")
    cli._open_browser("http://b/")
    monkeypatch.delenv("BROWSER")

    def no_default(_url: str) -> None:
        raise OSError("no application is associated")

    monkeypatch.setattr(os, "startfile", no_default, raising=False)
    cli._open_browser("http://c/")

    assert asked == [
        ("windows", "http://a/"), ("webbrowser", "http://b/"), ("webbrowser", "http://c/")
    ]


def test_the_server_does_not_load_pandas(launcher: Launcher) -> None:
    """It takes 0.8 s, on the first query, where it happens to be installed."""
    code = textwrap.dedent(
        """
        import sys, uvicorn
        import f1dc.api.main as api
        from f1dc.config import load_paths
        from pathlib import Path

        uvicorn.Server.run = lambda self, sockets: None
        import socket
        with socket.create_server(("127.0.0.1", 0)) as sock:
            api.serve(load_paths(Path(sys.argv[1])), sock)

        import duckdb, pyarrow as pa, pyarrow.parquet as pq
        assert duckdb.connect().execute("SELECT ?", [1]).fetchall() == [(1,)]
        pq.write_table(pa.table({"a": [1]}), sys.argv[2])
        assert pq.read_table(sys.argv[2]).to_pylist() == [{"a": 1}]
        assert "pandas" not in sys.modules
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(launcher.data_dir()), str(launcher.root / "a.parquet")],
        env=launcher.env, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr


# ---------------------------------------------------------------------------
# f1dc open --page live (feature 010, design 4.5 and D6)
# ---------------------------------------------------------------------------


def opened(launcher: Launcher) -> list[str]:
    return [call["url"] for call in launcher.browser_calls()]


@pytest.mark.parametrize("args", [["open", "--page", "drive"], ["serve", "--page", "live"]])
def test_live_is_the_only_page_and_only_for_open(launcher: Launcher, args: list[str]) -> None:
    code, output = launcher.run(*args, "--data-dir", str(launcher.data_dir()))
    assert code == 2, output
    assert opened(launcher) == []


def test_two_starts_at_once_give_one_library_and_both_open_the_live_page(
    launcher: Launcher,
) -> None:
    port, data_dir = free_port(), launcher.data_dir()
    args = ("open", "--page", "live", "--data-dir", str(data_dir), "--port", str(port))
    both = [launcher.start(*args), launcher.start(*args)]

    until(lambda: any(p.poll() is not None for p in both))
    until(lambda: answers(port))

    [ended] = [p for p in both if p.poll() is not None]
    assert ended.returncode == 0, output_of(ended)
    until(lambda: len(opened(launcher)) == 2)
    assert opened(launcher) == [f"http://{HOST}:{port}/#/live"] * 2


def test_a_library_already_running_only_opens_the_live_page(launcher: Launcher) -> None:
    port, data_dir = free_port(), launcher.data_dir()
    first = launcher.library(port, data_dir)
    before = len(opened(launcher))

    code, output = launcher.run(
        "open", "--page", "live", "--data-dir", str(data_dir), "--port", str(port)
    )

    assert code == 0, output
    assert opened(launcher)[before:] == [f"http://{HOST}:{port}/#/live"]
    assert first.poll() is None


def test_with_the_live_page_nothing_is_processed_while_the_recorder_is_open(
    launcher: Launcher, records: list[Record]
) -> None:
    paths = library_paths(launcher)
    write_log(paths, A, 10, records[:SESSION_RECORDS])

    def recorder(state: str) -> None:
        write_status(paths.status_path, RecorderStatus(state=state))

    recorder(STATE_LISTENING)
    port = free_port()
    launcher.start("open", "--page", "live", "--data-dir", str(paths.data_dir), "--port", str(port))
    until(lambda: answers(port))
    until(lambda: not processing_of(port)["running"])

    open_until = time.monotonic() + 3  # the first run would have begun after 0.3 s
    while time.monotonic() < open_until:
        recorder(STATE_LISTENING)
        assert processing_of(port) == NOTHING
        time.sleep(0.25)
    assert session_uids(port) == []

    recorder(STATE_STOPPED)
    until(lambda: processing_of(port)["library_revision"] == 1)
    until(lambda: not processing_of(port)["running"])
    assert session_uids(port) == [A]
    assert opened(launcher)[0] == f"http://{HOST}:{port}/#/live"
