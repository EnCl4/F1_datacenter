"""End to end: game -> recorder -> loopback forward -> live service -> wheel (feature 004).

A fake link stands in for the serial port, so the test never touches real hardware.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from f1dc.capture.recorder import Recorder
from f1dc.live.config import STATUS_FILE, WheelConfig
from f1dc.live.engine import LiveEngine
from f1dc.live.frames import TYPE_CAR, TYPE_FAST, TYPE_SESSION, StreamDecoder
from f1dc.live.service import LiveService
from tests.integration.test_recorder_lossless import (
    free_port,
    replay,
    replay_payloads,  # noqa: F401  (fixture)
    run_recorder,
    wait_until,
)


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
    service = LiveService(tmp_path, WheelConfig(listen_port=live_port), LiveEngine(), link)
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
