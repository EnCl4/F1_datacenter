"""End to end: game -> recorder -> loopback forward -> live service -> wheel (feature 004).

A fake link stands in for the serial port, so the test never touches real hardware.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import pytest

from rdc.capture.recorder import Recorder
from rdc.config import Paths
from rdc.live.config import STATUS_FILE, WheelConfig
from rdc.live.engine import LiveEngine
from rdc.live.frames import TYPE_CAR, TYPE_FAST, TYPE_SESSION, StreamDecoder
from rdc.live.service import LiveService, PassOn
from rdc.live.switch import F1_FORMAT, GameSwitch
from rdc.wire.header import AC_FORMAT
from tests.integration.test_recorder_lossless import (
    free_port,
    replay,
    replay_payloads,  # noqa: F401  (fixture)
    run_recorder,
    wait_until,
)
from tests.live_two_games import MadeUpAc, ac_copy, ac_state


class FakeLink:
    def __init__(self) -> None:
        self.decoder = StreamDecoder()
        self.frames: list = []
        self.started = self.stopped = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def send(self, data: bytes) -> bool:
        self.frames.extend(self.decoder.feed(data))
        return True

    def status(self) -> dict:
        return {"state": "connected", "port": "FAKE"}


def test_packets_flow_from_the_game_to_the_wheel(tmp_path: Path, replay_payloads) -> None:  # noqa: F811
    live_port, game_port = free_port(), free_port()
    link = FakeLink()
    service = LiveService(tmp_path, WheelConfig(listen_port=live_port, page_port=0), LiveEngine(), link)
    service_thread = threading.Thread(target=service.run, daemon=True)
    service_thread.start()

    recorder = Recorder(tmp_path / "raw", tmp_path / "status.json", port=game_port,
                        host="127.0.0.1", forward_port=live_port)
    recorder_thread = run_recorder(recorder)
    assert wait_until(lambda: recorder._sock is not None)

    # ~1000 packets/s, about three times the game's rate. (Bursts far beyond that, with
    # both in one process sharing the GIL, measure the test rig rather than the product;
    # as separate processes the recorder's output was identical with and without the
    # live service, 2026-12-10.)
    payloads = replay_payloads[:3000]
    replay(game_port, payloads, chunk=50, pause=0.05)
    assert wait_until(lambda: service.packets >= len(payloads), timeout=10)
    assert wait_until(lambda: (tmp_path / STATUS_FILE).exists(), timeout=3)
    status = json.loads((tmp_path / STATUS_FILE).read_text(encoding="utf-8"))

    recorder.stop()
    recorder_thread.join(timeout=15)
    service.stop()
    service_thread.join(timeout=5)

    kinds = {t for t, _, _ in link.frames}
    assert {TYPE_FAST, TYPE_CAR, TYPE_SESSION} <= kinds
    assert any(t == TYPE_FAST and f.session_active and f.speed_kph for t, _, f in link.frames)
    assert link.decoder.frames_bad_crc == 0
    assert status["wheel"]["port"] == "FAKE" and status["packets"] > 0
    assert link.started and link.stopped
    assert not (tmp_path / STATUS_FILE).exists()  # removed on shutdown
    # Recording is unaffected by the forward (SC-003).
    assert recorder.total_packets == len(payloads) and recorder.dropped_by_backpressure == 0


# ---------------------------------------------------------------- passing the packets on


class Bytes(FakeLink):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[bytes] = []

    def send(self, data: bytes) -> bool:
        self.sent.append(data)
        return True


def serve_wheel(tmp_path: Path, payloads: list[bytes], page_port: int) -> Bytes:
    """What the wheel gets for these packets, with a clock that the test gives."""
    link = Bytes()
    service = LiveService(
        tmp_path, WheelConfig(listen_port=free_port(), page_port=page_port), LiveEngine(), link)
    for i, payload in enumerate(payloads):
        service.scheduler.on_packet(payload, i / 380)
        service.pass_on(payload)
    service.pass_on.close()
    link.service = service
    return link


def test_the_wheels_frames_are_the_same_whoever_listens(
    tmp_path: Path, replay_payloads,  # noqa: F811
) -> None:
    payloads = replay_payloads[:3000]
    alone = serve_wheel(tmp_path, payloads, 0)
    assert alone.service.pass_on.sent == 0
    nobody = serve_wheel(tmp_path, payloads, free_port())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as hanging:  # it never reads
        hanging.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        hanging.bind(("127.0.0.1", 0))
        stuck = serve_wheel(tmp_path, payloads, hanging.getsockname()[1])
    assert len(alone.sent) > 400
    assert alone.sent == nobody.sent == stuck.sent


def test_the_library_gets_the_same_bytes_after_the_wheel(
    tmp_path: Path, replay_payloads  # noqa: F811
) -> None:
    order: list[tuple[str, bytes]] = []
    live_port = free_port()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as library:
        library.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22)
        library.bind(("127.0.0.1", 0))
        library.settimeout(5)
        link = Bytes()
        service = LiveService(
            tmp_path, WheelConfig(listen_port=live_port, page_port=library.getsockname()[1]),
            LiveEngine(), link)
        on_packet, pass_on = service.scheduler.on_packet, service.pass_on

        def wheel(payload: bytes, now: float) -> None:
            order.append(("wheel", payload))
            on_packet(payload, now)
            if len(order) == 21:
                raise RuntimeError("a bad packet for the wheel is still passed on")

        def page(payload: bytes) -> None:
            order.append(("page", payload))
            pass_on(payload)

        page.sent, page.errors, page.close = 0, 0, pass_on.close
        service.scheduler.on_packet, service.pass_on = wheel, page
        thread = threading.Thread(target=service.run, daemon=True)
        thread.start()
        try:
            assert wait_until(lambda: link.started)
            payloads = replay_payloads[:300]
            replay(live_port, payloads, chunk=20, pause=0.01)
            assert [library.recv(4096) for _ in payloads] == payloads
        finally:
            service.stop()
            thread.join(timeout=5)
    assert order == [(who, p) for p in payloads for who in ("wheel", "page")]


def test_without_its_engine_assetto_corsa_harms_nothing_and_is_passed_on(
    tmp_path: Path, caplog
) -> None:
    """Feature 013. Also its files, which are longer than any packet of F1 23."""
    from rdc.wire.header import AC_FILE, pack_ac_header

    records = [ac_state(), pack_ac_header(AC_FILE, 1, 0.0, 0) + bytes(59_971), ac_copy(1)]
    assert max(map(len, records)) == 60_000
    live_port = free_port()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as library:
        library.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22)
        library.bind(("127.0.0.1", 0))
        library.settimeout(5)
        link = FakeLink()
        config = WheelConfig(listen_port=live_port, page_port=library.getsockname()[1])
        only_f1 = GameSwitch({F1_FORMAT: LiveEngine()})
        service = LiveService(tmp_path, config, only_f1, link)
        thread = threading.Thread(target=service.run, daemon=True)
        thread.start()
        try:
            assert wait_until(lambda: link.started)
            replay(live_port, records)
            assert [library.recv(65536) for _ in records] == records
            assert wait_until(lambda: len(link.frames) >= 3)
        finally:
            service.stop()
            thread.join(timeout=5)
    assert not any(frame.session_active for _, _, frame in link.frames)
    assert service.pass_on.errors == 0 and not caplog.records


def test_a_drive_of_assetto_corsa_reaches_the_wheel_and_the_status(tmp_path: Path) -> None:
    """Feature 013, T5: the service has its engine without being told, and the state and the
    files of a drive that began before come from the recording."""
    from rdc.capture.rawlog import iter_records
    from tests.ac_recording import AcRecording

    paths = Paths(tmp_path)
    paths.ensure()
    with AcRecording(paths, "7001") as recording:
        recording.drive(20)
    records = [record.payload for record in iter_records(recording.logs[0])]
    live_port, link = free_port(), FakeLink()
    service = LiveService(
        tmp_path, WheelConfig(listen_port=live_port, page_port=0), LiveEngine(), link
    )
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    try:
        assert wait_until(lambda: link.started)
        # From the middle of the first lap on, without the state and the files.
        replay(live_port, records[305:], chunk=5, pause=0.01)
        assert wait_until(lambda: service.packets >= len(records) - 305, timeout=10)
        status = service.status(time.monotonic())
    finally:
        service.stop()
        thread.join(timeout=5)
    active = [(kind, frame) for kind, _, frame in link.frames if frame.session_active]
    assert active[0][0] == TYPE_SESSION and {f.game for k, f in active if k != TYPE_FAST} == {1}
    last = [frame for kind, frame in active if kind == TYPE_FAST][-1]
    assert (last.lap, last.gear, last.total_laps) == (2, 4, 0)
    assert (status["session_active"], status["track"]) == (True, "Test circuit")
    assert status["reference"] is None  # lap 1 wasn't seen from its start
    sessions = [f.track_name for k, f in active if k == TYPE_SESSION]
    assert sessions[-1] == "Test circuit"


def test_the_status_for_an_engine_that_has_only_frames(tmp_path: Path) -> None:
    """Feature 013: the window reads it, and a missing value must not end the service."""
    switch = GameSwitch({F1_FORMAT: LiveEngine(), AC_FORMAT: MadeUpAc()})
    service = LiveService(tmp_path, WheelConfig(page_port=0), switch, FakeLink())
    for i in range(30):
        service.scheduler.on_packet(ac_copy(i + 1), i / 60)
    status = service.status(0.5)
    assert switch.game == 1 and status["session_active"]
    assert (status["track"], status["reference"]) == (None, None)


@pytest.mark.parametrize("port", [-1, 99999])
def test_a_port_that_doesnt_exist_is_only_counted(port: int) -> None:
    pass_on = PassOn(port, 20778)
    pass_on(b"packet")
    assert (pass_on.sent, pass_on.errors) == (0, 1)
    pass_on.close()


def test_nothing_is_sent_to_itself_or_to_port_0() -> None:
    for port in (0, 20778):
        pass_on = PassOn(port, 20778)
        pass_on(b"packet")
        assert (pass_on.sent, pass_on.errors) == (0, 0)


def test_the_port_of_the_page_can_be_set(tmp_path: Path) -> None:
    from rdc.live import config

    assert config.load(tmp_path).page_port == 20779
    (tmp_path / config.CONFIG_FILE).write_text('{"page_port": 5}', encoding="utf-8")
    assert config.load(tmp_path).page_port == 5
