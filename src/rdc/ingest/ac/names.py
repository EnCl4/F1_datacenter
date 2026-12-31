"""The numbers and the names of Assetto Corsa's circuits and cars (feature 012, design D10, 4.4).

The game knows them by the names of their folders only, such as `ks_nurburgring` with the layout
`layout_gp_a`. The library needs a number that is the same on every run, and the pages need the
name that the game shows. That name is in a small file that is saved with each drive.
"""

from __future__ import annotations

import json
import re
from zlib import crc32

FIRST_NUMBER = 1_000_000_000
"""F1 23 has no number this high, so a circuit or car of one game is never one of the other."""

_NAME = re.compile(r'"name"\s*:\s*("(?:[^"\\]|\\.)*")', re.DOTALL)


class SameNumber(Exception):
    """Two different circuits or cars got the same number, so their laps would be mixed."""


#: Number -> what it stands for, since this process started.
_given: dict[int, str] = {}


def track_number(track: str, layout: str = "") -> int:
    """The number of a circuit with this layout, which is empty if the circuit has only one.

    Raises:
        SameNumber: another circuit or car already has it.
    """
    return _number(f"ac:{track}/{layout}")


def car_number(car: str) -> int:
    """The number of a car model.

    Raises:
        SameNumber: another circuit or car already has it.
    """
    return _number(f"ac:car:{car}")


def _number(key: str) -> int:
    number = FIRST_NUMBER + crc32(key.encode()) % FIRST_NUMBER
    if (other := _given.setdefault(number, key)) != key:
        raise SameNumber(f"{key} and {other} have the same number, {number}")
    return number


def track_name(ui_track: bytes, track: str, layout: str = "") -> str:
    """The name in `ui_track.json`, which includes the layout; else the game's short name."""
    return _name_in(ui_track) or (f"{track}/{layout}" if layout else track)


def car_name(ui_car: bytes, car: str) -> str:
    """The name in `ui_car.json`; else the game's short name."""
    return _name_in(ui_car) or car


def _name_in(file: bytes) -> str | None:
    """The name, or None if there is none that can be read.

    Most of these files have line breaks inside their texts, which JSON doesn't allow, and some
    aren't UTF-8.
    """
    try:
        text = file.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = file.decode("cp1252", errors="replace")  # Latin-1 as Windows writes it
    try:
        values = json.loads(text, strict=False)
        name = values.get("name") if isinstance(values, dict) else None
    except (ValueError, RecursionError):
        name = _name_in_broken(text)
    return " ".join(name.split()) or None if isinstance(name, str) else None


def _name_in_broken(text: str) -> str | None:
    """The first name in a file that isn't JSON, for example because a comma is missing."""
    found = _NAME.search(text)
    try:
        return json.loads(found[1], strict=False) if found else None
    except ValueError:
        return None
