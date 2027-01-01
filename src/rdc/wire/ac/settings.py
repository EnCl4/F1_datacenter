"""The files in which the game keeps its settings, as they were when the drive started.

They belong to the driver, who can change them, and to the game, which can too. So they
are read tolerantly: what is missing, empty or not a number becomes ``None`` and never a
default (R4.4).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, fields
from typing import NamedTuple

from rdc.wire.base import PacketCodec
from rdc.wire.header import AC_FILE, AC_FORMAT, HEADER_SIZE
from rdc.wire.registry import register

RACE_INI = "cfg/race.ini"
ASSISTS_INI = "cfg/assists.ini"
UI_CAR = "ui_car.json"
UI_TRACK = "ui_track.json"

NAME_LENGTH = struct.Struct("<H")

Number = int | float
Ini = dict[str, dict[str, str]]


class SavedFile(NamedTuple):
    name: str
    content: bytes
    """Empty if the recorder couldn't save the file."""


def pack_file(name: str, content: bytes) -> bytes:
    """The rest of a file record, after the header."""
    raw = name.encode("utf-8")
    return NAME_LENGTH.pack(len(raw)) + raw + content


@register
class FileCodec(PacketCodec):
    packet_format = AC_FORMAT
    packet_id = AC_FILE
    wire_size = 31
    """Only the part that every file record has: the name and the content follow."""
    name = "AcFile"

    @classmethod
    def computed_size(cls) -> int:
        return HEADER_SIZE + NAME_LENGTH.size

    @classmethod
    def decode(cls, buf: bytes | memoryview) -> SavedFile:
        (length,) = NAME_LENGTH.unpack_from(buf, HEADER_SIZE)
        end = cls.wire_size + length
        if len(buf) < end:
            raise ValueError(f"a file record of {len(buf)} bytes ends inside its name")
        name = bytes(buf[cls.wire_size : end]).decode("utf-8", errors="replace")
        return SavedFile(name, bytes(buf[end:]))


def parse_ini(content: bytes) -> Ini:
    """Sections and their values, all names in capitals.

    Lines that mean nothing are left out. A value that is there twice with different
    contents is left out too, because it isn't known which one the game uses.
    """
    sections: Ini = {}
    unclear: set[tuple[str, str]] = set()
    current: str | None = None
    for line in content.decode("utf-8-sig", errors="replace").splitlines():
        line = line.split(";", 1)[0].strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip().upper()
            sections.setdefault(current, {})
        elif "=" in line and current is not None:
            key, value = (part.strip() for part in line.split("=", 1))
            key = key.upper()
            if sections[current].setdefault(key, value) != value:
                unclear.add((current, key))
    for section, key in unclear:
        del sections[section][key]
    return sections


def _text(ini: Ini, section: str, key: str) -> str | None:
    return ini.get(section, {}).get(key) or None


def _number(ini: Ini, section: str, key: str) -> Number | None:
    value = _text(ini, section, key)
    if value is None:
        return None
    for kind in (int, float):
        try:
            number = kind(value)
        except ValueError:
            continue
        return number if abs(number) < 1e9 else None  # also leaves out "inf" and "nan"
    return None


@dataclass(frozen=True, slots=True)
class Assists:
    """The numbers of ``assists.ini`` as they are (R4.5).

    ABS and traction control: 0 off, 1 factory, 2 on. Stability control is a percentage. Both
    are from the files of the game's menu (design, C16). The others are 0 or 1.
    """

    abs: Number | None
    traction_control: Number | None
    stability_control: Number | None
    auto_shifter: Number | None
    auto_clutch: Number | None
    auto_blip: Number | None
    auto_brake: Number | None
    ideal_line: Number | None


def parse_assists(content: bytes) -> Assists | None:
    """``None`` if the file holds none of the eight assists."""
    ini = parse_ini(content)
    values = {f.name: _number(ini, "ASSISTS", f.name.upper()) for f in fields(Assists)}
    if all(value is None for value in values.values()):
        return None
    return Assists(**values)


def is_on(value: Number | None) -> bool | None:
    """Off or on for 0 and 1. ``None`` for every other number. Not for ABS and traction control,
    where 1 means "factory"."""
    return {0: False, 1: True}.get(value) if value is not None else None


@dataclass(frozen=True, slots=True)
class SessionSettings:
    name: str | None
    type: Number | None
    """The game's own number in this file. Not the one in the graphics area: practice is 1
    here and 0 there."""
    duration_minutes: Number | None
    """0 in the measured practice, which had no limit."""


@dataclass(frozen=True, slots=True)
class RaceSettings:
    """What ``race.ini`` says about the drive. The names of drivers aren't read."""

    track: str | None
    track_layout: str | None
    """``None`` also if the circuit has only one layout."""
    car: str | None
    cars: Number | None
    ai_level: Number | None
    """There even if the driver is alone, so look at ``cars`` first."""
    fixed_setup: Number | None
    penalties: Number | None
    weather: str | None
    air_temp: Number | None
    road_temp: Number | None
    allowed_tyres_out: Number | None
    online: Number | None
    sessions: tuple[SessionSettings, ...]


def parse_race(content: bytes) -> RaceSettings | None:
    """``None`` if the file has no section ``RACE``."""
    ini = parse_ini(content)
    if not ini.get("RACE"):
        return None
    numbers = sorted(
        int(name.removeprefix("SESSION_"))
        for name in ini
        if name.startswith("SESSION_") and name.removeprefix("SESSION_").isdecimal()
    )
    return RaceSettings(
        track=_text(ini, "RACE", "TRACK"),
        track_layout=_text(ini, "RACE", "CONFIG_TRACK"),
        car=_text(ini, "RACE", "MODEL"),
        cars=_number(ini, "RACE", "CARS"),
        ai_level=_number(ini, "RACE", "AI_LEVEL"),
        fixed_setup=_number(ini, "RACE", "FIXED_SETUP"),
        penalties=_number(ini, "RACE", "PENALTIES"),
        weather=_text(ini, "WEATHER", "NAME"),
        air_temp=_number(ini, "TEMPERATURE", "AMBIENT"),
        road_temp=_number(ini, "TEMPERATURE", "ROAD"),
        allowed_tyres_out=_number(ini, "LAP_INVALIDATOR", "ALLOWED_TYRES_OUT"),
        online=_number(ini, "REMOTE", "ACTIVE"),
        sessions=tuple(
            SessionSettings(
                name=_text(ini, f"SESSION_{number}", "NAME"),
                type=_number(ini, f"SESSION_{number}", "TYPE"),
                duration_minutes=_number(ini, f"SESSION_{number}", "DURATION_MINUTES"),
            )
            for number in numbers
        ),
    )
