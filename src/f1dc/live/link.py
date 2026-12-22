"""Serial link to the steering wheel (feature 004, research R5; port detection: feature 005).

Three rules shape this module:

* **Opening the port must not reset the wheel.** Many ESP32 boards wire DTR/RTS to EN and
  GPIO0 for auto-reset; pyserial raises both lines on ``open()`` unless they are set low
  *before* opening.
* **Never queue.** The caller's ``send()`` never waits. Frames go into a tiny mailbox that
  a dedicated writer thread drains with a blocking write; if the mailbox already holds
  about three frames (a slow or stalled wheel), the new frame is dropped and counted
  (FR-010). Old data is worthless on a dashboard. A writer thread is used instead of
  pyserial's ``write_timeout=0`` because on Windows that mode reuses one OVERLAPPED
  structure for every write, so overlapping writes are not safe.
* **Reconnect by itself.** Any serial error closes the port; the manager thread retries
  once a second (SC-005). The wheel can be unplugged and replugged at will.

Frames from the wheel (types 0x80-0xFF) are decoded and handed to ``on_message``; in this
version they are only logged (FR-021).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import serial
from serial.tools import list_ports

from f1dc.live.frames import StreamDecoder

log = logging.getLogger("f1dc.live.link")

#: USB (vendor, product) of the Wheelbase's STM32, set by its firmware (WB-FW). Both must
#: match: vendor 0x0483 alone is every ST device, ST-Link programmers included.
WHEELBASE_USB_ID = (0x0483, 0xF1DC)
RETRY_S = 1.0
MAX_PENDING_BYTES = 192  # about three frames
WRITE_TIMEOUT_S = 0.5


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str
    is_wheelbase: bool


def list_candidate_ports() -> list[PortInfo]:
    return [
        PortInfo(p.device, p.description or "", (p.vid, p.pid) == WHEELBASE_USB_ID)
        for p in sorted(list_ports.comports(), key=lambda p: p.device)
    ]


def detect_port(configured: str | None) -> tuple[str | None, str]:
    """(port, reason). The configured port wins; otherwise the only Wheelbase.

    Nothing else is ever picked: the link searches again only after a disconnect, so a
    fallback opened while the Wheelbase resets would keep the wrong board.
    """
    if configured:
        return configured, "configured"
    found = [p for p in list_candidate_ports() if p.is_wheelbase]
    if len(found) == 1:
        return found[0].device, "detected Wheelbase"
    if not found:
        return None, "no Wheelbase found"
    names = ", ".join(p.device for p in found)
    return None, f"several Wheelbases ({names}): set the port in wheel.json"


class SerialLink:
    def __init__(
        self,
        port: str | None = None,
        baud: int = 115200,
        on_message: Callable[[int, int, object], None] | None = None,
        opener: Callable[[str, int], serial.Serial] | None = None,
        detector: Callable[[str | None], tuple[str | None, str]] = detect_port,
    ) -> None:
        self.configured_port = port
        self.baud = baud
        self.on_message = on_message or (lambda t, s, m: log.info("wheel 0x%02X: %r", t, m))
        self._open_port = opener or _open_low
        self._detect = detector

        self._ser: serial.Serial | None = None
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._pending: list[bytes] = []
        self._pending_bytes = 0
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

        self.port: str | None = None
        self.state = "starting"
        self.detail = ""
        self.frames_sent = 0
        self.frames_dropped = 0
        self.messages_received = 0
        self.connects = 0

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        for name, target in (("wheel-manager", self._manage), ("wheel-writer", self._write_loop)):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        with self._wake:
            self._wake.notify_all()
        for t in self._threads:
            t.join(timeout=2)
        self._close("stopped")

    @property
    def connected(self) -> bool:
        return self._ser is not None

    def status(self) -> dict:
        return {
            "state": self.state, "port": self.port, "detail": self.detail,
            "baud": self.baud, "frames_sent": self.frames_sent,
            "frames_dropped": self.frames_dropped,
            "messages_received": self.messages_received, "connects": self.connects,
        }

    # ---------------------------------------------------------------- sending

    def send(self, frame: bytes) -> bool:
        """Never blocks. False if the frame was dropped (no wheel, or the wheel is slow)."""
        with self._wake:
            if self._ser is None:
                return False
            if self._pending_bytes + len(frame) > MAX_PENDING_BYTES:
                self.frames_dropped += 1
                return False
            self._pending.append(frame)
            self._pending_bytes += len(frame)
            self._wake.notify()
        return True

    def _write_loop(self) -> None:
        while not self._stop.is_set():
            with self._wake:
                while not self._pending and not self._stop.is_set():
                    self._wake.wait(0.5)
                batch, self._pending, self._pending_bytes = self._pending, [], 0
                ser = self._ser
            if not batch or ser is None:
                continue
            try:
                ser.write(b"".join(batch))
                self.frames_sent += len(batch)
            except (serial.SerialException, OSError) as exc:
                self._close(f"write failed: {exc}")

    # ---------------------------------------------------------------- connection

    def _manage(self) -> None:
        decoder = StreamDecoder()
        while not self._stop.is_set():
            ser = self._ser
            if ser is None:
                self._try_open()
                if self._ser is None:
                    self._stop.wait(RETRY_S)
                decoder = StreamDecoder()
                continue
            try:
                data = ser.read(ser.in_waiting or 1)
            except (serial.SerialException, OSError, TypeError, AttributeError) as exc:
                # TypeError/AttributeError: pyserial internals after a USB unplug.
                self._close(f"read failed: {exc}")
                continue
            if data:
                for type_, seq, message in decoder.feed(data):
                    if type_ >= 0x80:
                        self.messages_received += 1
                        try:
                            self.on_message(type_, seq, message)
                        except Exception:
                            log.exception("wheel message handler failed")

    def _try_open(self) -> None:
        port, reason = self._detect(self.configured_port)
        self.port = port
        if port is None:
            self.state, self.detail = "no wheel", reason
            return
        try:
            ser = self._open_port(port, self.baud)
        except (serial.SerialException, OSError, ValueError) as exc:
            # "Access is denied" means another program (often the Arduino serial
            # monitor) holds the port.
            self.state, self.detail = "unavailable", f"{port}: {exc}"
            return
        with self._wake:
            self._ser = ser
            self._pending, self._pending_bytes = [], 0
        self.connects += 1
        self.state, self.detail = "connected", f"{port} at {self.baud} baud ({reason})"
        log.info("wheel connected on %s", port)

    def _close(self, why: str) -> None:
        with self._wake:
            ser, self._ser = self._ser, None
            self._pending, self._pending_bytes = [], 0
        if ser is not None:
            log.info("wheel link closed: %s", why)
            try:
                ser.close()
            except Exception:
                pass
            self.state, self.detail = "reconnecting", why
            time.sleep(0)  # let the writer observe the closed port


def _open_low(port: str, baud: int) -> serial.Serial:
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.1
    ser.write_timeout = WRITE_TIMEOUT_S
    ser.dtr = False  # set BEFORE open(): no auto-reset of the ESP32
    ser.rts = False
    ser.open()
    return ser
