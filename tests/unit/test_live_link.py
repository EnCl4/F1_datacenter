"""The wheel's serial link: no reset on open, never queues, reconnects (feature 004, R5).

Port detection: feature 005.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
import serial

from f1dc.live import link as link_mod
from f1dc.live.frames import TYPE_LOG, WheelMessage, encode
from f1dc.live.link import MAX_PENDING_BYTES, SerialLink, detect_port


def wait_until(cond, timeout=3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class FakeSerial:
    def __init__(self, incoming: bytes = b"", block: threading.Event | None = None) -> None:
        self.written = bytearray()
        self.incoming = bytearray(incoming)
        self.block = block
        self.fail_writes = False
        self.closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.incoming)

    def read(self, n: int) -> bytes:
        if self.closed:
            raise serial.SerialException("closed")
        if not self.incoming:
            time.sleep(0.01)
            return b""
        out, self.incoming = bytes(self.incoming[:n]), self.incoming[n:]
        return out

    def write(self, data: bytes) -> int:
        if self.block is not None:
            self.block.wait(5)
        if self.fail_writes:
            raise serial.SerialException("device unplugged")
        self.written += data
        return len(data)

    def close(self) -> None:
        self.closed = True


def make_link(ports: list[FakeSerial]) -> SerialLink:
    opened = iter(ports)
    return SerialLink("COMX", opener=lambda port, baud: next(opened),
                      detector=lambda cfg: (cfg, "configured"))


def test_dtr_and_rts_are_low_before_the_port_opens(monkeypatch) -> None:
    seen = {}

    class Recorder:
        def __init__(self) -> None:
            self.dtr = self.rts = True

        def open(self) -> None:
            seen["dtr"], seen["rts"] = self.dtr, self.rts

    monkeypatch.setattr(link_mod.serial, "Serial", Recorder)
    link_mod._open_low("COM9", 115200)
    assert seen == {"dtr": False, "rts": False}


def test_frames_reach_the_port_in_order() -> None:
    port = FakeSerial()
    link = make_link([port])
    link.start()
    assert wait_until(lambda: link.connected)
    frames = [encode(WheelMessage(TYPE_LOG, bytes([i])), i) for i in range(5)]
    for f in frames:
        assert link.send(f)
    assert wait_until(lambda: link.frames_sent == 5)
    link.stop()
    assert bytes(port.written) == b"".join(frames)


def test_a_stalled_wheel_drops_frames_instead_of_queueing() -> None:
    gate = threading.Event()
    port = FakeSerial(block=gate)
    link = make_link([port])
    link.start()
    assert wait_until(lambda: link.connected)
    frame = bytes(41)
    results = []
    start = time.perf_counter()
    for _ in range(200):
        results.append(link.send(frame))
    elapsed = time.perf_counter() - start
    gate.set()
    link.stop()
    assert elapsed < 0.1  # send() never waited on the stalled port
    assert link.frames_dropped > 150
    assert results.count(True) * len(frame) <= MAX_PENDING_BYTES + 2 * len(frame)


def test_reconnects_after_the_wheel_is_unplugged() -> None:
    first, second = FakeSerial(), FakeSerial()
    link = make_link([first, second])
    link.start()
    assert wait_until(lambda: link.connected)
    first.fail_writes = True
    link.send(b"x")
    assert wait_until(lambda: link.connects == 2, timeout=4)  # retried within ~1 s
    assert link.send(b"y")
    assert wait_until(lambda: bytes(second.written) == b"y")
    link.stop()


def test_no_port_means_frames_are_dropped_silently() -> None:
    link = SerialLink(None, detector=lambda cfg: (None, "no Wheelbase found"))
    link.start()
    assert wait_until(lambda: link.state == "no wheel")
    assert link.send(b"abc") is False
    link.stop()


def test_messages_from_the_wheel_are_handed_over() -> None:
    got = []
    port = FakeSerial(incoming=b"\x00junk" + encode(WheelMessage(TYPE_LOG, b"hello"), 3))
    link = SerialLink("COMX", on_message=lambda t, s, m: got.append((t, s, m)),
                      opener=lambda p, b: port, detector=lambda c: (c, "configured"))
    link.start()
    assert wait_until(lambda: got)
    link.stop()
    assert got[0][0] == TYPE_LOG and got[0][1] == 3 and got[0][2].payload == b"hello"


# ---------------------------------------------------------------- detection (feature 005)

WHEELBASE = (0x0483, 0xF1DC)
ST_LINK = (0x0483, 0x374B)
CH340 = (0x1A86, 0x7523)
ESPRESSIF = (0x303A, 0x1001)
LEGACY = (None, None)  # e.g. the motherboard's COM port


@pytest.fixture
def plug(monkeypatch):
    def _plug(**ports: tuple[int | None, int | None]) -> None:
        found = [
            SimpleNamespace(device=d, description="USB serial", vid=v, pid=p)
            for d, (v, p) in ports.items()
        ]
        monkeypatch.setattr(link_mod.list_ports, "comports", lambda: found)

    return _plug


def test_the_wheelbase_is_found_among_other_boards(plug) -> None:
    plug(COM2=LEGACY, COM3=CH340, COM4=ST_LINK, COM5=ESPRESSIF, COM6=WHEELBASE)
    assert detect_port(None) == ("COM6", "detected Wheelbase")


@pytest.mark.parametrize("other", [LEGACY, CH340, ESPRESSIF, ST_LINK, (0x1A86, 0xF1DC)])
def test_nothing_but_the_wheelbase_is_picked(plug, other) -> None:
    plug(COM5=other)
    assert detect_port(None) == (None, "no Wheelbase found")


def test_no_ports_at_all(plug) -> None:
    plug()
    assert detect_port(None) == (None, "no Wheelbase found")


def test_two_wheelbases_ask_for_the_port(plug) -> None:
    plug(COM7=WHEELBASE, COM6=WHEELBASE)
    port, reason = detect_port(None)
    assert port is None
    assert reason == "several Wheelbases (COM6, COM7): set the port in wheel.json"


def test_the_configured_port_wins(plug) -> None:
    plug(COM5=CH340, COM6=WHEELBASE)
    assert detect_port("COM5") == ("COM5", "configured")


def test_a_reset_wheelbase_is_awaited_and_found_on_its_new_port(plug, monkeypatch) -> None:
    monkeypatch.setattr(link_mod, "RETRY_S", 0.02)
    first, second = FakeSerial(), FakeSerial()
    ports = {"COM6": first, "COM8": second}
    opened = []

    def opener(port: str, baud: int) -> FakeSerial:
        opened.append(port)
        return ports[port]

    plug(COM5=CH340, COM6=WHEELBASE)
    link = SerialLink(None, opener=opener)
    link.start()
    assert wait_until(lambda: link.connected)
    plug(COM5=CH340)  # the Wheelbase resets; the ESP32 stays plugged in
    first.closed = True
    assert wait_until(lambda: link.state == "no wheel")
    time.sleep(0.1)  # several retries
    plug(COM5=CH340, COM8=WHEELBASE)
    assert wait_until(lambda: link.connects == 2)
    link.stop()
    assert opened == ["COM6", "COM8"]
