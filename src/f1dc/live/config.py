"""Wheel settings, read from ``wheel.json`` in the data directory (FR-016).

Every key is optional; a missing or broken file means the defaults. Example::

    {
      "port": "COM5",
      "baud": 115200,
      "tyre_windows": {"dry": [85, 110], "inter": [60, 95], "wet": [45, 80]}
    }

``listen_port`` is where the recorder sends the packets, and ``page_port`` where the live
service passes them on to the library, for the live page (feature 010). 0 turns that off.

The tyre windows judge the tyre *core* temperature, in °C (research R8). They are starting
points, not values published by the game.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from f1dc.capture.recorder import DEFAULT_FORWARD_PORT
from f1dc.live.engine import DEFAULT_TYRE_WINDOWS

log = logging.getLogger("f1dc.live.config")
CONFIG_FILE = "wheel.json"
STATUS_FILE = "live-status.json"
#: Loopback port of the library's live part.
DEFAULT_PAGE_PORT = 20779


@dataclass(frozen=True)
class WheelConfig:
    port: str | None = None
    baud: int = 115200
    listen_port: int = DEFAULT_FORWARD_PORT
    page_port: int = DEFAULT_PAGE_PORT
    tyre_windows: dict[str, tuple[float, float]] = field(
        default_factory=lambda: dict(DEFAULT_TYRE_WINDOWS))


def load(data_dir: Path) -> WheelConfig:
    path = Path(data_dir) / CONFIG_FILE
    if not path.exists():
        return WheelConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        windows = dict(DEFAULT_TYRE_WINDOWS)
        for family, pair in (raw.get("tyre_windows") or {}).items():
            low, high = float(pair[0]), float(pair[1])
            if family in windows and low < high:
                windows[family] = (low, high)
        return WheelConfig(
            port=raw.get("port") or None,
            baud=int(raw.get("baud", 115200)),
            listen_port=int(raw.get("listen_port", DEFAULT_FORWARD_PORT)),
            page_port=int(raw.get("page_port", DEFAULT_PAGE_PORT)),
            tyre_windows=windows,
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        log.warning("ignoring unreadable %s; using defaults", path, exc_info=True)
        return WheelConfig()
