"""The drives of a recorder window, read from the end of their recordings (feature 009, D3).

When the window is closed, it asks which drives to keep. They aren't processed yet, and
processing a long race takes far longer than the driver should wait. So only the start of the
first recording and the end of the last one are read: the game repeats its list of finished
laps about once a second, and the last one holds them all.

Assetto Corsa has no such list: each copy says how many laps are finished (spec 012). So there
the first and the last copy of every recording of the drive are read.

The rules are those of ``sessionizer`` and ``laps``, and of ``ac.drive`` for Assetto Corsa, so
that the numbers here are the ones the library shows later. Nothing here loads duckdb or
pyarrow, which takes longer than reading the recordings, unless a drive is already in the
library.
"""

from __future__ import annotations

import math
import re
import time
from collections import deque
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from rdc.capture.rawlog import (
    FILE_HEADER,
    MAX_DATAGRAM,
    RECORD_HEADER,
    RawLogError,
    read_file_header,
)
from rdc.config import Paths
from rdc.ingest.ac.names import track_name, track_number
from rdc.models import GAME_ASSETTO_CORSA, GAME_F1_23
from rdc.store import layout
from rdc.wire import f1_2023  # noqa: F401  registers the codecs
from rdc.wire.ac import CopyCodec, Graphics, StateCodec, Static
from rdc.wire.ac.settings import UI_TRACK
from rdc.wire.f1_2023.enums import RACE
from rdc.wire.f1_2023.session import SessionData
from rdc.wire.f1_2023.session_history import SessionHistoryData
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_FORMAT,
    AC_LAYOUT_UNKNOWN,
    AC_STATE,
    HEADER_SIZE,
    MAX_CARS,
    PacketHeader,
    decode_header,
)
from rdc.wire.registry import default_registry

SMALL_DRIVE_BYTES = 100_000
"""`rdc.ingest.pipeline.SMALL_SESSION_BYTES`: the recorder writes such files in the game's
menus. That module isn't imported, because it loads pyarrow and duckdb."""

START_BYTES = 1 << 20
END_BYTES = (8 << 20, 64 << 20)
"""How much of the end is read. The second is for a drive followed by hours in the menus."""

AC_END_BYTES = (1 << 18, 8 << 20)
"""The same for Assetto Corsa, where a copy has about 1 kB and nothing is written in menus."""

AC_GRID_BYTES = 32 << 20
"""How far the start of a race is looked for: about 9 minutes on the grid."""


RECORDS_IN_A_ROW = 4
"""So many have to fit, one after the other, for a place to be the start of a record."""

LISTS = 5
LIST_AGAIN_AFTER_S = 0.05

UNKNOWN_CIRCUIT = "Unknown circuit"
STARRED = "starred"
EARLIER_PART = "earlier_part"

#: The name the recorder gives (`capture/recorder.py`): when it started, and the session.
_NAME = re.compile(r"(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d)_(\d+)\.f1raw(?:\.zst)?")


@dataclass(frozen=True)
class RecordedDrive:
    """One drive of the window. The values are None if its recordings couldn't be read."""

    session_uid: str
    started_at: str
    game: str
    track_id: int | None
    track_name: str
    session_type: int | None
    session_type_name: str | None
    duration_s: float | None
    full_laps: int | None
    last_lap: int | None
    bytes: int
    locked: str | None
    """Why it can't be deleted: ``STARRED``, ``EARLIER_PART``, or None if it can."""

    recordings: tuple[Path, ...]
    """Its files of this window, oldest first. Files of earlier windows aren't here."""

    def to_dict(self) -> dict:
        """What ``rdc window list`` prints."""
        values = asdict(self)
        del values["recordings"]
        return values


@dataclass(frozen=True)
class _File:
    path: Path
    started: datetime
    uid: str
    size: int

    @property
    def recording_id(self) -> str:
        return self.path.name.split(".f1raw")[0]

    @property
    def compressed(self) -> bool:
        return self.path.suffix == ".zst"


def drives_since(
    paths: Paths, since: float, only: Collection[str] | None = None
) -> list[RecordedDrive]:
    """The drives whose recording started at or after this Unix time, oldest first.

    ``only``: look at no other sessions than these.

    Raises:
        OSError: the folder of the recordings, or the library, can't be read.
    """
    for _ in range(LISTS - 1):
        try:
            return _drives_since(paths, since, only)
        except FileNotFoundError:  # an open library has just compressed one of them
            time.sleep(LIST_AGAIN_AFTER_S)
    return _drives_since(paths, since, only)


def whole_drive(paths: Paths, session_uid: str) -> dict | None:
    """The start, circuit, type, length and laps of all there is of a drive, whether it is
    processed or not. None if there is nothing of it, or nothing that says where it was.

    The keys are those of ``RecordedDrive``. Nothing is left out in silence: what follows is
    the deletion of the drive.

    Raises:
        OSError: something of it can't be read at this moment.
    """
    files = sorted(
        (file for file in _files(paths) if file.uid == session_uid),
        key=lambda f: (f.started, f.path.name),
    )
    ids = {file.recording_id for file in files}
    found, built_from = [], set()
    if session_uid in layout.readable_session_dirs(paths):
        from rdc.store import catalog  # not at the top: it is slow to load

        if session := catalog.get_session(paths, session_uid):
            built_from = catalog.stored_recording_ids(paths, {session_uid}).get(session_uid)
            built_from = built_from or {session["recording_id"]}
            found.append(_from_library(paths, session_uid))
    if ids - built_from:  # some of it isn't in the library
        found.append(_from_recordings(int(session_uid), _one_of_each(files), strict=True))
    found = [values for values in found if values and values["track_id"] is not None]
    if not found:
        return None
    # Both only when an old recording was pruned and a new one isn't processed yet.
    values = dict(found[0])
    for name in ("duration_s", "full_laps", "last_lap"):
        values[name] = max((v[name] for v in found if v[name] is not None), default=None)

    # Not the start in the library, which was wrong before ingest 1.4.0 (design D11).
    names = [match[1] for name in ids | built_from if (match := _NAME.match(f"{name}.f1raw"))]
    if not names:
        return None
    started = datetime.strptime(min(names), "%Y-%m-%dT%H-%M-%S")
    return {"session_uid": session_uid, "started_at": _iso(started), **values}


def _iso(started: datetime) -> str:
    return started.strftime("%Y-%m-%dT%H:%M:%SZ")


def _drives_since(
    paths: Paths, since: float, only: Collection[str] | None
) -> list[RecordedDrive]:
    # The name holds the time in whole seconds.
    files = [
        file
        for file in _files(paths)
        if file.started.timestamp() >= math.floor(since) and (only is None or file.uid in only)
    ]
    groups: dict[str, list[_File]] = {}
    for file in sorted(files, key=lambda f: (f.started, f.path.name)):
        groups.setdefault(file.uid, []).append(file)
    # Assetto Corsa records nothing in its menus: every recording of it is of a drive.
    groups = {
        uid: group
        for uid, group in groups.items()
        if not _is_small(group) or _is_ac(group, strict=False)
    }
    if not groups:
        return []

    in_library = groups.keys() & layout.readable_session_dirs(paths).keys()
    built_from: dict[str, set[str]] = {}
    if in_library:
        from rdc.store import catalog  # not at the top: it is slow to load

        built_from = catalog.stored_recording_ids(paths, in_library)
    starred = _starred_text(paths)
    return [
        _drive(
            paths,
            uid,
            group,
            built_from=built_from.get(uid, set()) if uid in in_library else set(),
            starred=f'"{uid}"' in starred,
        )
        for uid, group in groups.items()
    ]


def _files(paths: Paths) -> Iterator[_File]:
    """Only files named by the recorder: no other can be a drive of a window."""
    for path in layout.raw_logs(paths):
        if match := _NAME.fullmatch(path.name):
            try:
                started = datetime.strptime(match[1], "%Y-%m-%dT%H-%M-%S").replace(tzinfo=UTC)
            except ValueError:
                continue
            yield _File(path, started, match[2], path.stat().st_size)


def _is_small(group: list[_File]) -> bool:
    return sum(file.size for file in _one_of_each(group)) < SMALL_DRIVE_BYTES


def _one_of_each(group: list[_File]) -> list[_File]:
    """Each recording once. The original is used while it exists, as in ``pipeline``."""
    unique: dict[str, _File] = {}
    for file in group:
        if file.recording_id not in unique or not file.compressed:
            unique[file.recording_id] = file
    return list(unique.values())


def _starred_text(paths: Paths) -> str:
    """The file itself, so that a damaged one still protects the sessions it names."""
    try:
        return layout.starred_path(paths).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def _drive(
    paths: Paths, uid: str, group: list[_File], *, built_from: set[str], starred: bool
) -> RecordedDrive:
    ids = {file.recording_id for file in group}
    locked = None
    if starred:
        locked = STARRED
    elif built_from & ids and built_from - ids:
        locked = EARLIER_PART

    recordings = _one_of_each(group)
    # Reaching the end of a compressed recording takes seconds. The library has the values.
    if recordings[-1].compressed and ids <= built_from:
        values = _from_library(paths, uid)
    else:
        values = None
    return RecordedDrive(
        session_uid=uid,
        # Not with the time of the first packet added: that counts from the start of the
        # recorder, not of this recording.
        started_at=_iso(group[0].started),
        **(values or _from_recordings(int(uid), recordings)),
        bytes=sum(file.size for file in group),
        locked=locked,
        recordings=tuple(file.path for file in group),
    )


def _from_library(paths: Paths, uid: str) -> dict | None:
    from rdc.store import catalog

    session = catalog.get_session(paths, uid)
    if session is None:
        return None
    known = session["track_id"] >= 0
    return {
        "game": session["game"],
        "track_id": session["track_id"] if known else None,
        "track_name": session["track_name"] if known else UNKNOWN_CIRCUIT,
        "session_type": session["session_type"] if known else None,
        "session_type_name": session["session_type_name"] if known else None,
        "duration_s": round(session["duration_s"], 1),
        "full_laps": session["num_full_laps"],
        "last_lap": max((lap["lap_number"] for lap in catalog.get_laps(paths, uid)), default=None),
    }


# ---------------------------------------------------------------------- the recordings


@dataclass
class _Seen:
    """What a piece of a recording says about its session."""

    uid: int
    player: int | None = None
    first_time: float | None = None
    last_time: float | None = None
    session: SessionData | None = None
    history: SessionHistoryData | None = None
    laps: set[int] = field(default_factory=set)
    timed: set[int] = field(default_factory=set)
    """Laps whose time came with the first packet of the next lap."""

    def read(self, data: bytes, at: int) -> None:
        for payload in _records(data, at):
            self._packet(payload)

    def _packet(self, payload: bytes) -> None:
        header = decode_header(payload)
        if header.session_uid != self.uid:
            return
        codec = default_registry.get(header.dispatch_key)
        if codec is None or len(payload) != codec.wire_size:
            return
        if self.player is None:
            self.player = header.player_car_index
        # Closing packets have no frame counter, and a time that means nothing.
        if header.has_frame_counter and math.isfinite(header.session_time):
            if self.first_time is None:
                self.first_time = header.session_time
            self.last_time = max(self.last_time or 0.0, header.session_time)

        if header.packet_id == 1:
            self.session = self.session or codec.decode(payload)
        elif header.packet_id == 2 and self.player < MAX_CARS:
            lap = codec.decode_car(payload, self.player)
            number = lap.current_lap_num
            if number > 0 and number not in self.laps:
                self.laps.add(number)
                if number - 1 in self.laps and lap.last_lap_time_ms > 0:
                    self.timed.add(number - 1)
        elif header.packet_id == 11:
            if payload[HEADER_SIZE] == self.player:  # the other cars' lists aren't decoded
                self.history = codec.decode(payload)


def _records(data: bytes, at: int) -> Iterator[bytes]:
    """Every complete record from ``at`` on. The last one is often cut (design 6)."""
    size = len(data)
    while at + RECORD_HEADER.size <= size:
        length, _ = RECORD_HEADER.unpack_from(data, at)
        at += RECORD_HEADER.size
        if length > MAX_DATAGRAM or at + length > size:
            return
        if length >= HEADER_SIZE:
            yield data[at : at + length]
        at += length


def _from_recordings(uid: int, files: list[_File], *, strict: bool = False) -> dict:
    """What the recordings of a drive say about it, for either game.

    ``strict``: a recording that another program doesn't let us read is an error.
    """
    if _is_ac(files, strict):
        return {"game": GAME_ASSETTO_CORSA} | _from_ac_recordings(uid, files, strict)
    return {"game": GAME_F1_23} | _from_f1_recordings(uid, files, strict)


def _from_f1_recordings(uid: int, files: list[_File], strict: bool) -> dict:
    """The start of the first recording that can be read, and the end of the last."""
    start = _Seen(uid)
    for file in files:
        start = _start_of(file, uid, strict)
        if start.first_time is not None:
            break

    ends: list[_Seen] = []  # the last recording first
    for file in reversed(files):
        ends.append(_end_of(file, uid, start.player, strict))
        # A recorder that ran for a moment may have missed the list of laps.
        if ends[-1].history is not None and ends[-1].laps:
            break

    session = start.session or next((end.session for end in ends if end.session), None)
    laps = set().union(*(end.laps for end in ends))
    if session is None and not laps:
        return _nothing_known(None)

    # As ``laps.build_laps``: also laps from before the recording, which the game still lists.
    timed = set().union(*(end.timed for end in ends))
    if history := next((end.history for end in ends if end.history), None):
        timed |= {number for number, lap in enumerate(history.laps, 1) if lap.is_recorded}
    times = [end.last_time for end in ends if end.last_time is not None]
    duration = max(times) - start.first_time if times and start.first_time is not None else 0.0
    return {
        "track_id": session.track_id if session else None,
        "track_name": session.track_name if session else UNKNOWN_CIRCUIT,
        "session_type": session.session_type if session else None,
        "session_type_name": session.session_type_name if session else None,
        "duration_s": round(max(0.0, duration), 1),
        "full_laps": len(timed),
        "last_lap": max(laps | timed, default=None),
    }


def _start_of(file: _File, uid: int, strict: bool) -> _Seen:
    seen = _Seen(uid)
    with _as_far_as_possible(strict), _open(file) as handle:
        read_file_header(handle)
        seen.read(handle.read(START_BYTES), 0)
    return seen


def _end_of(file: _File, uid: int, player: int | None, strict: bool) -> _Seen:
    seen = _Seen(uid, player)
    with _as_far_as_possible(strict):
        for data, whole in _ends(file):
            seen = _Seen(uid, player)
            at = FILE_HEADER.size if whole else _first_record(data)
            if at is not None:
                seen.read(data, at)
            if seen.history is not None:
                break
    return seen


# ---------------------------------------------------------------------- Assetto Corsa


@dataclass
class _AcStart:
    """What the start of a recording says."""

    unknown_layout: bool = False
    static: Static | None = None
    ui_track: bytes = b""
    first: Graphics | None = None
    """The first copy. After a restart, its lap clock, the time of its last lap and its car are
    still those of the drive before (measured, see ``ac.drive``). None of them counts then: no
    lap is finished. Its finished laps, session and time left are new."""


def _is_ac(files: list[_File], strict: bool) -> bool:
    """By the format of the first record there is, which also chooses the builder."""
    for file in files:
        with _as_far_as_possible(strict), _open(file) as handle:
            read_file_header(handle)
            head = handle.read(RECORD_HEADER.size + 2)
            if len(head) == RECORD_HEADER.size + 2:
                return int.from_bytes(head[-2:], "little") == AC_FORMAT
    return False


def _ac_records(data: bytes, at: int, uid: int) -> Iterator[tuple[PacketHeader, bytes]]:
    for payload in _records(data, at):
        header = decode_header(payload)
        if header.packet_format == AC_FORMAT and header.session_uid == uid:
            yield header, payload


def _ac_decode(header: PacketHeader, payload: bytes):
    """The content of a record, or None if it can't be read."""
    codec = default_registry.get(header.dispatch_key)
    if codec is None or len(payload) < codec.wire_size:
        return None
    if codec in (CopyCodec, StateCodec) and len(payload) != codec.wire_size:
        return None
    return codec.decode(payload)


def _ac_start_of(file: _File, uid: int, strict: bool) -> _AcStart:
    """The records up to the first copy."""
    start = _AcStart()
    with _as_far_as_possible(strict), _open(file) as handle:
        read_file_header(handle)
        for header, payload in _ac_records(handle.read(START_BYTES), 0, uid):
            if header.packet_version == AC_LAYOUT_UNKNOWN:
                start.unknown_layout = True
                break
            content = _ac_decode(header, payload)
            if content is None:
                continue
            if header.packet_id == AC_STATE:
                start.static = start.static or content
            elif header.packet_id == AC_FILE and content.name == UI_TRACK:
                start.ui_track = start.ui_track or content.content
            elif header.packet_id == AC_COPY:
                start.first = content.graphics
                break
    return start


def _ac_left_at_start(file: _File, uid: int, strict: bool) -> float:
    """The time left in the first copy that has one: before the start of a race it is infinite."""
    with _as_far_as_possible(strict), _open(file) as handle:
        read_file_header(handle)
        rest, read = b"", 0
        while read < AC_GRID_BYTES and (block := handle.read(START_BYTES)):
            read += len(block)
            data, used = rest + block, 0
            for payload in _records(data, 0):
                used += RECORD_HEADER.size + len(payload)
                header = decode_header(payload)
                if header.packet_id != AC_COPY or header.session_uid != uid:
                    continue
                copy = _ac_decode(header, payload)
                if copy and math.isfinite(copy.graphics.session_time_left):
                    return copy.graphics.session_time_left
            rest = data[used:]
    return math.inf


def _ac_end_of(file: _File, uid: int, strict: bool) -> Graphics | None:
    """The last copy of a recording."""
    with _as_far_as_possible(strict):
        for data, whole in _ends(file, AC_END_BYTES):
            at = FILE_HEADER.size if whole else _first_record(data)
            if at is None:
                continue
            last = None
            for header, payload in _ac_records(data, at, uid):
                if header.packet_id == AC_COPY:
                    last = header, payload
            if last and (copy := _ac_decode(*last)):
                return copy.graphics
    return None


def _from_ac_recordings(uid: int, files: list[_File], strict: bool) -> dict:
    """As ``ac.drive`` and ``ac.builder``: the length is what the time left fell by, and a
    finished lap has a time. Also a drive of a type that waits (spec 012, D9)."""
    # Not at the top: it loads zstandard, which only some recordings of F1 23 need.
    from rdc.ingest.ac.sessions import UNKNOWN_SESSION, session_category, session_name

    static: Static | None = None
    ui_track = b""
    first: Graphics | None = None
    last: Graphics | None = None
    left = math.inf
    """The time left at the start."""
    timed: set[int] = set()
    done = 0
    """The most laps that a copy has shown as finished."""
    for file in files:
        start = _ac_start_of(file, uid, strict)
        if start.unknown_layout:  # not even the circuit: its place in the memory may differ
            return _nothing_known(UNKNOWN_SESSION)
        static = static or start.static
        ui_track = ui_track or start.ui_track
        if start.first is None:
            continue
        first = first or start.first
        if not math.isfinite(left):
            left = start.first.session_time_left
            if not math.isfinite(left):
                left = _ac_left_at_start(file, uid, strict)
        last = _ac_end_of(file, uid, strict) or start.first
        before = start.first.completed_laps
        # The lap before the recording: the game still shows its time.
        if done < before and start.first.last_time_ms > 0:
            timed.add(before)
        timed.update(range(before + 1, last.completed_laps + 1))
        done = max(done, last.completed_laps)

    values = _nothing_known(None)
    if static is not None:
        track, track_layout = static.text("track"), static.text("track_configuration")
        values["track_id"] = track_number(track, track_layout)
        values["track_name"] = track_name(ui_track, track, track_layout)
    if first is not None:
        seconds = (left - last.session_time_left) / 1000
        race_laps = first.number_of_laps if session_category(first.session) == RACE else 0
        finished = 0 < race_laps <= done
        if finished:
            # What the driver does after the finish isn't part of the race (feature 013). The
            # lap clock counts from there. Of more laps after it, only the last one is known.
            seconds -= last.current_time_ms / 1000
            if done > race_laps:
                seconds -= max(0, last.last_time_ms) / 1000
            timed = {lap for lap in timed if lap <= race_laps}
            done = race_laps
        values["session_type"] = first.session
        values["session_type_name"] = session_name(first.session)
        values["duration_s"] = round(max(0.0, seconds), 1) if math.isfinite(seconds) else 0.0
        values["full_laps"] = len(timed)
        values["last_lap"] = done if finished else done + 1
    return values


def circuit_name(paths: Paths, session_uid: str) -> str | None:
    """The name of the circuit of a drive in Assetto Corsa as the game shows it, from the
    start of its newest recording: for the recorder window, while the drive is recorded.

    None while the recording doesn't say it, also if it can't be read.
    """
    try:
        logs = sorted(paths.raw_dir.glob(f"*_{session_uid}.f1raw"))
        static = None
        with logs[-1].open("rb") as handle:
            read_file_header(handle)
            start = handle.read(START_BYTES)
        for header, payload in _ac_records(start, 0, int(session_uid)):
            content = _ac_decode(header, payload)
            if header.packet_id == AC_STATE:
                static = content
            elif header.packet_id == AC_COPY:
                break
            elif header.packet_id == AC_FILE and content.name == UI_TRACK and static:
                track = static.text("track"), static.text("track_configuration")
                return track_name(content.content, *track)
    except Exception:  # the window shows the game's short name: nothing may disturb it
        pass
    return None


def _nothing_known(session_type_name: str | None) -> dict:
    return {
        "track_id": None,
        "track_name": UNKNOWN_CIRCUIT,
        "session_type": None,
        "session_type_name": session_type_name,
        "duration_s": None,
        "full_laps": None,
        "last_lap": None,
    }


# ---------------------------------------------------------------------- reading files


@contextmanager
def _as_far_as_possible(strict: bool) -> Iterator[None]:
    """What can't be read stays unknown, and the drive is still listed. A file that is gone is
    another matter: ``drives_since`` then looks again."""
    try:
        yield
    except FileNotFoundError:
        raise
    except (OSError, RawLogError) as exc:
        if strict and isinstance(exc, PermissionError):
            raise


@contextmanager
def _open(file: _File) -> Iterator[BinaryIO]:
    if not file.compressed:
        with file.path.open("rb") as handle:
            yield handle
        return
    import zstandard  # only then: it takes time to load

    from rdc.ingest.compress import open_raw

    try:
        with open_raw(file.path) as handle:
            yield handle
    except zstandard.ZstdError as exc:
        raise RawLogError(f"{file.path.name} is damaged") from exc


def _ends(file: _File, sizes: tuple[int, ...] = END_BYTES) -> Iterator[tuple[bytes, bool]]:
    """The last bytes, more each time, and whether they are the whole recording."""
    with _open(file) as handle:
        read_file_header(handle)
        if not file.compressed:
            for size in sizes:
                handle.seek(max(0, file.size - size))
                yield handle.read(), size >= file.size
                if size >= file.size:
                    return
            return

        # It can only be read from the start, so once is enough for every size.
        chunks: deque[bytes] = deque([bytes(FILE_HEADER.size)])
        kept, whole = FILE_HEADER.size, True
        while chunk := handle.read(1 << 20):
            chunks.append(chunk)
            kept += len(chunk)
            while kept - len(chunks[0]) >= sizes[-1]:
                kept -= len(chunks.popleft())
                whole = False
    data = b"".join(chunks)
    for size in sizes:
        yield data[-size:], whole and size >= len(data)
        if size >= len(data):
            return


def _first_record(data: bytes) -> int | None:
    """The first place where several records in a row fit, or None."""
    return next((at for at in range(len(data)) if _records_fit(data, at)), None)


def _records_fit(data: bytes, at: int) -> bool:
    before, packet_format = 0.0, None
    for _ in range(RECORDS_IN_A_ROW):
        if at + RECORD_HEADER.size + HEADER_SIZE > len(data):
            return False
        length, received = RECORD_HEADER.unpack_from(data, at)
        # The times of the recorder never go back, and one game sends one format.
        if not HEADER_SIZE <= length <= MAX_DATAGRAM or not before <= received < math.inf:
            return False
        at += RECORD_HEADER.size
        found = data[at : at + 2]
        if packet_format not in (None, found):
            return False
        before, packet_format = received, found
        at += length
    return True
