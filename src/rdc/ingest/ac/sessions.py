"""The types of session, and which of them this version can show (feature 012, D9 and 5.5).

A type is measured once a real recording of it was checked. Until then its drives are recorded
and wait. Adding its number to ``MEASURED_SESSIONS`` is all that it takes to show them: the next
run of ingest processes them. Of the races, only those over a number of laps are measured
(feature 013, R1.9).
"""

from __future__ import annotations

import struct
from collections.abc import Iterable
from pathlib import Path

import zstandard

from rdc.capture.rawlog import RawLogError, iter_records
from rdc.ingest.ac.names import track_name
from rdc.ingest.compress import open_raw
from rdc.models import GAME_ASSETTO_CORSA
from rdc.store.waiting import WaitingDrive
from rdc.wire.ac import CopyCodec, FileCodec, Graphics, StateCodec, Static
from rdc.wire.ac.graphics import SESSION_PRACTICE
from rdc.wire.ac.settings import UI_TRACK
from rdc.wire.f1_2023.enums import PRACTICE, QUALIFYING, RACE, UNKNOWN_CATEGORY
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_FORMAT,
    AC_LAYOUT_UNKNOWN,
    AC_STATE,
    decode_header,
)

SESSION_RACE = 2

MEASURED_SESSIONS = frozenset({SESSION_PRACTICE, SESSION_RACE})

#: From the game's public documentation. Only practice and race are measured, so the others are
#: used for nothing but the name of a drive that waits.
SESSION_NAMES = {
    SESSION_PRACTICE: "Practice",
    1: "Qualifying",
    SESSION_RACE: "Race",
    3: "Hotlap",
    4: "Time attack",
    5: "Drift",
    6: "Drag",
}
_CATEGORIES = {SESSION_PRACTICE: PRACTICE, 1: QUALIFYING, SESSION_RACE: RACE}

UNKNOWN_SESSION = "Unknown"
UNKNOWN_CIRCUIT = "Unknown circuit"


def session_name(session: int) -> str:
    return SESSION_NAMES.get(session, UNKNOWN_SESSION)


def session_category(session: int) -> str:
    """The names of F1 23, on which the rule for counting laps branches."""
    return _CATEGORIES.get(session, UNKNOWN_CATEGORY)


def is_measured(first: Graphics, static: Static | None) -> bool:
    """Whether this version can show the drive that begins with this copy."""
    if first.session == SESSION_RACE:
        timed = static is not None and static.is_timed_race
        if first.number_of_laps <= 0 or timed:
            return False
    return first.session in MEASURED_SESSIONS


def packet_format(logs: Iterable[Path]) -> int | None:
    """The format of the first record, which chooses the builder. None if there is no record."""
    for path in logs:
        with open_raw(path) as handle:
            for record in iter_records(handle):
                return int.from_bytes(record.payload[:2], "little")
    return None


def what_waits(logs: Iterable[Path]) -> WaitingDrive | None:
    """The drive, if it is one of Assetto Corsa that this version can't show, else None.

    Reads up to the first copy. A recording that can't be read isn't waiting: processing it
    says what is wrong.
    """
    try:
        for path in logs:
            with open_raw(path) as handle:
                known, drive = _first_look(iter_records(handle))
            if known:
                return drive
    except (OSError, RawLogError, ValueError, struct.error, zstandard.ZstdError):
        pass
    return None


def _first_look(records) -> tuple[bool, WaitingDrive | None]:
    """Whether these records say what kind of drive it is, and the drive if it has to wait."""
    static, circuit, ui_track = None, None, b""
    for record in records:
        if int.from_bytes(record.payload[:2], "little") != AC_FORMAT:
            return True, None
        header = decode_header(record.payload)
        if header.packet_version == AC_LAYOUT_UNKNOWN:
            # Not even the circuit: its place in the memory may be another one.
            return True, WaitingDrive(GAME_ASSETTO_CORSA, UNKNOWN_SESSION, UNKNOWN_CIRCUIT)
        if header.packet_id == AC_STATE:
            static = StateCodec.decode(record.payload)
            circuit = static.text("track"), static.text("track_configuration")
        elif header.packet_id == AC_FILE:
            name, content = FileCodec.decode(record.payload)
            ui_track = content if name == UI_TRACK else ui_track
        elif header.packet_id == AC_COPY:
            first = CopyCodec.decode(record.payload).graphics
            if is_measured(first, static):
                return True, None
            name = track_name(ui_track, *circuit) if circuit else UNKNOWN_CIRCUIT
            return True, WaitingDrive(GAME_ASSETTO_CORSA, session_name(first.session), name)
    return False, None
