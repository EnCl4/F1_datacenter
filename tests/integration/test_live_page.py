"""Feature 010: from the live service's packets to an open page, over the real sockets.

No port of the real app is used: each data folder has a ``wheel.json`` with a free one.
"""

from __future__ import annotations

import http.client
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from rdc.api import main as api
from rdc.capture.status import STATE_LISTENING, RecorderStatus, write_status
from rdc.cli.port import take_port
from rdc.config import Paths
from rdc.live.config import CONFIG_FILE, STATUS_FILE
from tests import live_packets as make
from tests.integration.test_open import free_port as free_tcp_port
from tests.integration.test_open import launcher, until  # noqa: F401 -- with a fixture
from tests.integration.test_recorder_lossless import free_port as free_udp_port
from tests.live_two_games import ac_copy, ac_state

HOST = "127.0.0.1"

#: What uvicorn itself imports. In the real app it is only a warning.
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def prepare(folder: Path) -> tuple[Paths, int]:
    paths = Paths(folder)
    paths.ensure()
    port = free_udp_port()
    (folder / CONFIG_FILE).write_text(json.dumps({"page_port": port}), encoding="utf-8")
    write_status(paths.status_path, RecorderStatus(state=STATE_LISTENING, since=time.time()))
    (folder / STATUS_FILE).write_text(json.dumps({"updated_at": time.time()}), encoding="utf-8")
    return paths, port


class Page:
    """Reads the stream in a thread, as a browser does."""

    def __init__(self, port: int, host: str | None = None) -> None:
        self.messages: list[tuple[str, dict]] = []
        self.ended = threading.Event()
        self.connection = http.client.HTTPConnection(HOST, port, timeout=30)
        self.connection.request("GET", "/api/live", headers={"Host": host} if host else {})
        self.answer = self.connection.getresponse()
        self._thread = threading.Thread(target=self._read, daemon=True)
        if self.answer.status == 200:
            self._thread.start()

    def _read(self) -> None:
        kind = ""
        try:
            while line := self.answer.readline():
                if line.startswith(b"event: "):
                    kind = line[7:-1].decode()
                elif line.startswith(b"data: "):
                    self.messages.append((kind, json.loads(line[6:])))
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            pass  # closed by the test, or by the library
        self.ended.set()

    def newest(self, kind: str) -> dict | None:
        return next((data for k, data in reversed(self.messages) if k == kind), None)

    def close(self) -> None:
        self.connection.sock.shutdown(socket.SHUT_RDWR)
        self.connection.close()


class Library:
    """``serve`` itself, in a thread."""

    def __init__(self, paths: Paths, monkeypatch) -> None:
        import uvicorn

        servers: list[uvicorn.Server] = []
        create = uvicorn.Server.__init__

        def remember(server, *args, **kwargs) -> None:
            create(server, *args, **kwargs)
            servers.append(server)

        monkeypatch.setattr(uvicorn.Server, "__init__", remember)
        apps: list = []
        create_app = api.create_app
        monkeypatch.setattr(
            api, "create_app", lambda paths: apps.append(create_app(paths)) or apps[0])
        self.port = free_tcp_port()
        self._hooks = list(sys.meta_path)
        self.thread = threading.Thread(
            target=api.serve, args=(paths, take_port(HOST, self.port)), daemon=True)
        self.thread.start()
        until(lambda: servers and servers[0].started)
        self.server, self.app = servers[0], apps[0]

    @property
    def hub(self):
        return self.app.state.live_hub

    def end(self) -> float:
        """How long it takes."""
        self.server.should_exit = True
        start = time.monotonic()
        self.thread.join(timeout=30)
        assert not self.thread.is_alive()
        sys.meta_path[:] = self._hooks
        return time.monotonic() - start


@pytest.fixture
def served(tmp_path: Path, monkeypatch):
    paths, live_port = prepare(tmp_path)
    library = Library(paths, monkeypatch)
    library.live_port = live_port
    yield library
    if library.thread.is_alive():
        library.end()


def send(port: int, *packets: bytes) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for packet in packets:
            sock.sendto(packet, (HOST, port))


def frame(t: float, uid: int = make.UID) -> list[bytes]:
    cars = {0: {"lap": 1, "metre": 50 * t, "clock_ms": round(1000 * t)}}
    return [make.session(t, uid=uid), make.lap_data(t, cars, uid=uid), make.telemetry(t, uid=uid)]


def test_the_live_part_starts_with_the_first_page_and_shows_a_drive_by_itself(served) -> None:
    assert served.hub is None
    page = Page(served.port)
    assert page.answer.status == 200
    assert page.answer.getheader("Content-Type").startswith("text/event-stream")
    assert page.answer.getheader("Cache-Control") == "no-store"
    until(lambda: page.newest("state"))
    assert page.newest("state")["state"] == "waiting"

    send(served.live_port, *frame(0.1))
    until(lambda: page.newest("fast"))
    assert page.newest("state")["state"] == "live"
    assert page.newest("drive")["uid"] == str(make.UID)
    # Another page gets everything there is, at once.
    second = Page(served.port)
    until(lambda: second.newest("fast"))
    kinds = list(dict.fromkeys(kind for kind, _ in second.messages))
    assert kinds == ["state", "drive", "race", "car", "laps", "log", "fast"]

    send(served.live_port, *frame(0.1, uid=9))
    until(lambda: all(p.newest("drive")["uid"] == "9" for p in (page, second)))


def test_a_drive_of_assetto_corsa_and_one_of_f1_23_after_it(served) -> None:
    """Feature 013: another game begins with all messages anew, also on an open page."""
    page = Page(served.port)
    until(lambda: page.newest("state"))
    send(served.live_port, ac_state(), *(ac_copy(i) for i in range(1, 5)))
    until(lambda: page.newest("fast"))
    assert page.newest("state")["state"] == "live"
    assert page.newest("drive")["game"] == "assetto_corsa"
    assert list(dict.fromkeys(kind for kind, _ in page.messages)) == [
        "state", "drive", "race", "car", "laps", "coach", "fast"]
    assert page.newest("coach") is None  # no lap has ended

    until(lambda: page.newest("state")["state"] == "silent")
    seen = len(page.messages)
    send(served.live_port, *frame(0.1))
    until(lambda: page.newest("fast").get("lap_ms") == 100)
    kinds = [kind for kind, _ in page.messages[seen:] if kind != "state"]
    assert kinds[:6] == ["drive", "race", "car", "laps", "log", "fast"]
    assert page.newest("drive")["game"] == "f1_23"


@pytest.mark.parametrize(
    ("host", "status"),
    [("127.0.0.1:8420", 200), ("localhost", 200), ("[::1]:1", 200), ("evil.example", 403),
     ("127.0.0.1.evil.example:80", 403), ("192.168.0.5:8420", 403), ("[", 403)],
)
def test_only_this_computer_may_listen(served, host: str, status: int) -> None:
    page = Page(served.port, host)
    assert page.answer.status == status
    if status == 403:
        assert json.loads(page.answer.read())["error"]["code"] == "not_this_computer"
        assert served.hub is None  # and nothing was started for it


def test_a_page_that_is_closed_is_noticed(served) -> None:
    pages = [Page(served.port) for _ in range(3)]
    until(lambda: len(served.hub._pages) == 3)
    pages[0].close()
    until(lambda: len(served.hub._pages) == 2, timeout_s=5)
    send(served.live_port, *frame(0.1))
    until(lambda: pages[1].newest("fast") and pages[2].newest("fast"))


def test_the_library_ends_as_quickly_with_an_open_page(served) -> None:
    page = Page(served.port)
    send(served.live_port, *frame(0.1))
    until(lambda: page.newest("state"))
    assert served.end() < 1.5
    assert page.ended.wait(timeout=2)
    assert not any(t.name.startswith("live-") and t.is_alive() and t.name != "live-earlier"
                   for t in threading.enumerate())


def test_a_page_that_hangs_delays_nobody(served) -> None:
    """It has asked, and never reads: all buffers on the way are full after a while."""
    hanging = socket.socket()
    hanging.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
    with hanging:
        hanging.connect((HOST, served.port))
        hanging.sendall(b"GET /api/live HTTP/1.1\r\nHost: localhost\r\n\r\n")
        until(lambda: served.hub is not None and len(served.hub._pages) == 1)
        page = Page(served.port)
        big = make.participants(0.1, {i: ("x" * 40, i) for i in range(20)}, 20)
        send(served.live_port, *frame(0.1), big)
        until(lambda: page.newest("fast"))

        connections = served.server.server_state.connections
        for i in range(400):
            # Larger than real ones, so that it takes a moment only.
            served.hub._newest = {**served.hub._newest, "x": (-i, b": " + b"x" * 5000 + b"\n\n")}
            served.hub._wake()
            time.sleep(0.002)
        assert any(c.flow.write_paused for c in connections)
        waiting = [c.transport.get_write_buffer_size() for c in connections]
        assert max(waiting) < 100_000  # nothing gathers for it

        send(served.live_port, *frame(0.5))
        until(lambda: page.newest("fast")["t"] == 0.5, timeout_s=2)
        assert served.end() < api.LAST_ANSWERS_S + 1.5


def test_a_library_started_for_nothing_ends_although_a_live_page_is_open(
    launcher, tmp_path: Path  # noqa: F811
) -> None:
    """A page left open from before connects again to any library that comes (design 008, 5.1)."""
    paths, _ = prepare(tmp_path / "live")
    port = free_tcp_port()
    since = time.time() - 60
    process = launcher.start("open", "--data-dir", str(paths.data_dir), "--port", str(port),
                             "--after-drive", str(since))
    until(lambda: _answers(port))
    page = Page(port)
    assert page.answer.status == 200
    write_status(paths.status_path, RecorderStatus())  # the recorder has stopped
    process.wait(timeout=30)
    assert process.returncode == 0
    assert page.ended.wait(timeout=2)
    output = process.output.read_text(encoding="utf-8", errors="replace")
    assert "Traceback" not in output and "Cancel" not in output


def _answers(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False
