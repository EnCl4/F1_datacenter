"""The wheel's serial link: no reset on open, never queues, reconnects (feature 004, R5)."""

from __future__ import annotations

import threading
import time

import serial

from f1dc.live import link as link_mod
from f1dc.live.frames import TYPE_LOG, WheelMessage, encode
from f1dc.live.link import MAX_PENDING_BYTES, SerialLink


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
    link = SerialLink(None, detector=lambda cfg: (None, "no ESP32-style USB serial port found"))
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
