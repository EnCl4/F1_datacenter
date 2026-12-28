"""What an open recorder window says about its drives (feature 009, design 4.1 and 5.4).

The window writes ``window.json``; processing reads it to leave out the drives that the driver
doesn't want or hasn't decided on yet. In doubt nothing is left out: an extra drive in the
library can be deleted, one that is missing looks lost.

Light on purpose, because the recorder window and the start of the library import it: only the
standard library and ``f1dc.config``.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from f1dc.config import Paths

log = logging.getLogger("f1dc.store.window")

WINDOW_FILE = "window.json"

STATE_CHOOSING = "choosing"
"""The state in the recorder status while the driver chooses which drives to keep."""

_STATE_STOPPED = "stopped"
"""`f1dc.capture.status.STATE_STOPPED`."""

#: Windows refuses to read, replace or remove a file while another program has it open. These
#: files are open for less than a millisecond.
TRIES = 20
EVERY_SECONDS = 0.01


@dataclass(frozen=True)
class WindowState:
    opened_at: float
    """Unix time."""

    unwanted: frozenset[str]
    """Session uids."""


def window_path(paths: Paths) -> Path:
    return paths.data_dir / WINDOW_FILE


def write_window(paths: Paths, opened_at: float, unwanted: Iterable[str]) -> None:
    """Write atomically. A failure is only logged: it must never take the window down, and
    without the file every drive is processed."""
    path = window_path(paths)
    temp = path.with_name(path.name + ".tmp")
    text = json.dumps({"opened_at": opened_at, "unwanted": sorted({str(u) for u in unwanted})})
    try:
        temp.write_text(text, encoding="utf-8")
        _when_free(lambda: os.replace(temp, path))
    except OSError:
        log.warning("could not write %s", path.name, exc_info=True)


def clear_window(paths: Paths) -> None:
    """Remove the file. A failure is only logged: it doesn't count once the recorder has
    stopped, and the next window writes its own."""
    path = window_path(paths)
    try:
        _when_free(lambda: path.unlink(missing_ok=True))
    except OSError:
        log.warning("could not remove %s", path.name, exc_info=True)


def read_window(paths: Paths) -> WindowState | None:
    """None if the file is missing or damaged."""
    try:
        raw = json.loads(_when_free(lambda: window_path(paths).read_text(encoding="utf-8")))
        opened_at, unwanted = raw["opened_at"], raw["unwanted"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        log.warning("could not read %s, so no drive is left out", WINDOW_FILE)
        return None
    if (
        type(opened_at) not in (int, float)
        or not math.isfinite(opened_at)
        or not isinstance(unwanted, list)
        or not all(isinstance(uid, str) for uid in unwanted)
    ):
        log.warning("%s is damaged, so no drive is left out", WINDOW_FILE)
        return None
    return WindowState(opened_at, frozenset(unwanted))


def _when_free[T](action: Callable[[], T]) -> T:
    for _ in range(TRIES - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(EVERY_SECONDS)
    return action()


def left_out(
    state: str | None, window: WindowState | None
) -> Callable[[str, Iterable[str]], bool]:
    """Which sessions must not be processed now.

    ``state`` is the one of the recorder status, where a status that is too old is "stopped".
    The function returned gets a session uid and the names of its recordings.
    """
    if window is None or state == _STATE_STOPPED:
        return lambda _uid, _recordings: False

    since = math.floor(window.opened_at)  # the names hold whole seconds

    def leave_out(uid: str, recordings: Iterable[str]) -> bool:
        if uid in window.unwanted:
            return True
        return state == STATE_CHOOSING and any(
            (at := started_at(name)) is not None and at >= since for name in recordings
        )

    return leave_out


def started_at(name: str) -> float | None:
    """The Unix time in a recording's name (see `capture/recorder.py`), or None."""
    try:
        stamp = datetime.strptime(name.split("_")[0], "%Y-%m-%dT%H-%M-%S")
    except ValueError:
        return None
    return stamp.replace(tzinfo=UTC).timestamp()
