"""T055, T058 -- ingest orchestration.

The unit of work is a session, not a file: stopping and restarting the recorder leaves
several raw logs of one session, and they are read together, in capture order (feature 006).
A session is never replaced by one built from fewer recordings, because its entry may be all
that is left of a recording that was pruned.

Idempotent by construction (FR-015, constitution principle VII): each session is written
to a temporary directory and renamed into place. A failed run leaves nothing half-written,
and a repeated run produces identical bytes because the inputs and the code are the same.
The version being replaced is deleted only once the new one is in place, so a run can be
ended at any moment (feature 007).

Runs in its own process. It never executes inside the recorder. The library app runs it as a
child and follows its progress through ``on_event`` (feature 007).

Drives that the driver doesn't want, or is choosing about, are left for a later run
(feature 009, design 5.4).
"""

from __future__ import annotations

import logging
import shutil
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from f1dc.capture.rawlog import RawLogError, iter_records
from f1dc.config import Paths
from f1dc.ingest import INGEST_VERSION
from f1dc.ingest.compress import ZST_SUFFIX, compress_log, is_compressed, open_raw
from f1dc.ingest.laps import build
from f1dc.ingest.sessionizer import RawSession, Sessionizer
from f1dc.ingest.traces import to_rows
from f1dc.models import Recording
from f1dc.store import catalog, journal, layout
from f1dc.store.lock import WriteLockBusy, write_lock
from f1dc.store.recorder import is_gone, recorder_status
from f1dc.store.schema import (
    EVENT_SCHEMA,
    EXCURSION_SCHEMA,
    FIELD_LAPS_SCHEMA,
    FIELD_SCHEMA,
    LAP_CAR_SCHEMA,
    LAP_SCHEMA,
    RECORDING_SCHEMA,
    SESSION_SCHEMA,
    SETUP_SCHEMA,
    STINT_SCHEMA,
    TIMELINE_SCHEMA,
    TRACE_SCHEMA,
    TYRE_SET_SCHEMA,
    table_from_rows,
)
from f1dc.store.window import left_out, read_window

log = logging.getLogger("f1dc.ingest")

EXIT_OK = 0
EXIT_UNKNOWN_FORMAT = 6
EXIT_NO_LOGS = 7
EXIT_BUSY = 8

#: A session whose recordings take less than this on disk is processed before the others and
#: isn't counted: the recorder writes such files in the game's menus (design 007, 5.5). Those
#: take at most 4 KB, and the smallest one with a session takes 459 KB.
SMALL_SESSION_BYTES = 100_000


@dataclass
class IngestReport:
    sessions_written: int = 0
    sessions_skipped: int = 0
    logs_processed: int = 0
    menu_records_discarded: int = 0
    unknown_packets: int = 0
    unknown_detail: list[str] = field(default_factory=list)
    compressed_bytes_saved: int = 0
    left_alone: list[str] = field(default_factory=list)
    """Sessions deliberately not touched, each with the reason."""

    errors: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.unknown_packets:
            return EXIT_UNKNOWN_FORMAT
        return EXIT_OK


class _Progress:
    """The events of design 007, 4.3, and ``left_out`` (feature 009).

    Without ``on_event``, none is sent.

    ``counted``: whether the session is one of the ``total`` of the ``start`` event.
    """

    def __init__(self, on_event: Callable[[dict], None] | None) -> None:
        self.on_event = on_event
        self.done = 0

    def _send(self, event: str, *, counted: bool = False, **fields) -> None:
        if self.on_event is None:
            return
        if counted:
            fields["done"] = self.done
        self.on_event({"event": event, **fields})

    def start(self, total: int) -> None:
        self._send("start", total=total)

    def session(self, uid: str, *, counted: bool) -> None:
        self._send("session", uid=uid, counted=counted)

    def skipped(self) -> None:
        """A counted session that turned out to hold nothing to show."""
        self._send("skipped", counted=True)

    def left_out(self, recordings: list[str]) -> None:
        """Recordings that a later run has to look at again."""
        self._send("left_out", recordings=recordings)

    def problem(self, name: str, error: str | Exception, *, counted: bool = False) -> None:
        """``message`` is one line without a full stop: the page adds it."""
        if isinstance(error, RawLogError):
            error = "the file is damaged or isn't a recording"  # stderr has the details
        message = " ".join(str(error).split()).rstrip(". ") or type(error).__name__
        self._send("problem", name=name, message=message, counted=counted)


def captured_at_from(path: Path) -> datetime:
    """Recover the capture start from the filename, falling back to the file's mtime."""
    stem = path.name.split(".f1raw")[0]
    timestamp = stem.split("_")[0]
    try:
        return datetime.strptime(timestamp, "%Y-%m-%dT%H-%M-%S").replace(tzinfo=UTC)
    except ValueError:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)


def recording_id_for(path: Path) -> str:
    return path.name.split(".f1raw")[0]


def session_uid_for(path: Path) -> str:
    return recording_id_for(path).split("_")[-1]


def group_recordings(logs: list[Path]) -> list[list[Path]]:
    """The raw logs of each session, in capture order, each recording once.

    Where a recording exists both compressed and not, the uncompressed file is used: it is
    removed only after its copy is verified, so while it exists the copy may be incomplete.
    """
    unique: dict[str, Path] = {}
    for path in logs:
        recording_id = recording_id_for(path)
        if recording_id not in unique or not is_compressed(path):
            unique[recording_id] = path

    groups: dict[str, list[Path]] = {}
    for path in sorted(unique.values(), key=lambda p: (captured_at_from(p), p.name)):
        groups.setdefault(session_uid_for(path), []).append(path)
    return list(groups.values())


def _would_shrink(
    uid: str, ids: set[str], stored: dict[str, set[str]], report: IngestReport
) -> bool:
    """True, and reported, if the entry was built from a recording that is not in ``ids``."""
    missing = stored.get(uid, set()) - ids
    if missing:
        report.left_alone.append(
            f"session {uid} kept as it is: it was built from {', '.join(sorted(missing))}, "
            f"which cannot be read again"
        )
    return bool(missing)


def ingest_recordings(
    paths: Paths,
    logs: list[Path],
    *,
    stored: dict[str, set[str]],
    report: IngestReport,
) -> list[str]:
    """Interpret all the raw logs of one session. Returns the session uids written.

    ``stored``: session uid -> the recordings its library entry was built from.
    """
    sessionizer = Sessionizer(captured_at_from(logs[0]))
    unknown_per_log: list[int] = []
    for index, log_path in enumerate(logs):
        if index:
            sessionizer.start_recording(captured_at_from(log_path))
        unknown_before = sum(sessionizer.unknown.values())
        with open_raw(log_path) as handle:
            for record in iter_records(handle):
                sessionizer._feed_one(record)
        unknown_per_log.append(sum(sessionizer.unknown.values()) - unknown_before)
    sessions = sessionizer.result()

    report.menu_records_discarded += sessionizer.menu_records
    report.unknown_packets += sum(sessionizer.unknown.values())
    for key, count in sessionizer.unknown.items():
        report.unknown_detail.append(
            f"{count} packet(s) with format {key[0]}, id {key[1]}, version {key[2]}"
        )

    written: list[str] = []

    for raw in sessions:
        if not raw.laps and raw.session_data is None:
            # Nothing interpretable -- a few stray packets, not a session.
            report.sessions_skipped += 1
            continue

        recordings = _recordings_of(raw, logs, unknown_per_log)
        if _would_shrink(
            str(raw.session_uid), {r.recording_id for r in recordings}, stored, report
        ):
            continue
        result = build(raw, recordings[0].recording_id)
        result.traces = build_traces(raw, result)
        result.tables = car_tables(raw, result.session.session_uid, result.stints)
        if setups := setup_rows(raw, result):
            result.tables[layout.SETUP_FILE] = (setups, SETUP_SCHEMA)
        result.recordings = recordings
        _write_session(paths, result)
        written.append(result.session.session_uid)
        report.sessions_written += 1

    return written


def _recordings_of(
    raw: RawSession, logs: list[Path], unknown_per_log: list[int]
) -> list[Recording]:
    """One entry per raw log of this session.

    A log named after the session is listed even if it held nothing of it. Otherwise it would
    look like a new recording, and the session would be rebuilt, on every run.
    """
    parts = {part.index: part for part in raw.parts}
    ingested_at = datetime.now(UTC).isoformat()
    recordings: list[Recording] = []
    for index, log_path in enumerate(logs):
        part = parts.get(index)
        if part is None and session_uid_for(log_path) != str(raw.session_uid):
            continue
        recordings.append(
            Recording(
                recording_id=recording_id_for(log_path),
                path=str(log_path),
                captured_at=captured_at_from(log_path).isoformat(),
                size_bytes=log_path.stat().st_size,
                packets_received=part.packets if part else 0,
                frames_lost=round(part.loss.frames_lost) if part else 0,
                loss_pct=round(part.loss.loss_pct, 4) if part else 0.0,
                queue_high_water=0,
                packet_format=raw.packet_format,
                game_version=raw.game_version,
                unknown_packets=unknown_per_log[index],
                compressed=is_compressed(log_path),
                starred=False,
                ingest_version=INGEST_VERSION,
                ingested_at=ingested_at,
            )
        )
    return recordings


def build_traces(raw: RawSession, result) -> dict[str, list] | None:
    """Per-metre traces for every lap with channel data (feature 002).

    The finish anchor uses the lap time feature 001 already established, from
    SessionHistory, so the running time gap at the line matches the official lap times.
    """
    lap_times = {lap.lap_number: lap.lap_time_ms for lap in result.laps}
    track_length = result.session.track_length_m
    merged: dict[str, list] | None = None
    for number in raw.traces.lap_numbers():
        trace = raw.traces.build(number, track_length, lap_times.get(number))
        if trace is None:
            continue
        columns = to_rows(result.session.session_uid, number, trace)
        if merged is None:
            merged = columns
        else:
            for name, values in columns.items():
                merged[name].extend(values)
    return merged


def car_tables(raw: RawSession, uid: str, player_stints: list | None = None) -> dict:
    """Feature 003 tables for one session (data-model.md)."""
    car = raw.car
    cars, field_laps = car.field_rows(uid, raw.player_index, player_stints)
    return {
        layout.LAP_CAR_FILE: (car.lap_rows(uid), LAP_CAR_SCHEMA),
        layout.EXCURSIONS_FILE: (car.excursion_rows(uid), EXCURSION_SCHEMA),
        layout.FIELD_FILE: (cars, FIELD_SCHEMA),
        layout.FIELD_LAPS_FILE: (field_laps, FIELD_LAPS_SCHEMA),
        layout.TIMELINE_FILE: (car.timeline_rows(uid), TIMELINE_SCHEMA),
        layout.EVENTS_FILE: (car.event_rows(uid), EVENT_SCHEMA),
        layout.TYRE_SETS_FILE: (car.tyre_set_rows(uid), TYRE_SET_SCHEMA),
    }


def setup_rows(raw: RawSession, result) -> list[dict]:
    """The setup of each lap that has a lap time (feature 008).

    Unlike the feature 003 tables, no rows means no file.
    """
    rows = []
    for lap in result.laps:
        ctx = raw.laps.get(lap.lap_number)
        setup = ctx.setups.most_frequent() if ctx and lap.lap_time_ms else None
        if setup is not None:
            rows.append(
                {
                    "session_uid": result.session.session_uid,
                    "lap_number": lap.lap_number,
                    **asdict(setup),
                }
            )
    return rows


def _write_session(paths: Paths, result) -> None:
    """Write to a temp directory, then rename into place. Idempotence is structural."""
    uid = result.session.session_uid
    temp = layout.temp_session_dir(paths, uid)

    if temp.exists():
        shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True, exist_ok=True)

    pq.write_table(
        table_from_rows([result.session.to_row()], SESSION_SCHEMA),
        temp / layout.SESSION_FILE,
        compression="zstd",
    )
    pq.write_table(
        table_from_rows([lap.to_row() for lap in result.laps], LAP_SCHEMA),
        temp / layout.LAPS_FILE,
        compression="zstd",
    )
    pq.write_table(
        table_from_rows([stint.to_row() for stint in result.stints], STINT_SCHEMA),
        temp / layout.STINTS_FILE,
        compression="zstd",
    )
    if result.traces is not None:
        pq.write_table(
            pa.Table.from_pydict(result.traces, schema=TRACE_SCHEMA),
            temp / layout.TRACES_FILE,
            compression="zstd",
        )
    for filename, (rows, schema) in result.tables.items():
        pq.write_table(table_from_rows(rows, schema), temp / filename, compression="zstd")
    if result.recordings:
        pq.write_table(
            table_from_rows([r.to_row() for r in result.recordings], RECORDING_SCHEMA),
            temp / layout.RECORDINGS_FILE,
            compression="zstd",
        )

    _put_in_place(paths, uid)


def _put_in_place(paths: Paths, uid: str) -> None:
    """Replace a session with its new version. One complete version exists at every moment."""
    final = layout.session_dir(paths, uid)
    old = layout.old_session_dir(paths, uid)

    if final.exists():
        layout.rename_when_free(final, old)
    try:
        layout.rename_when_free(layout.temp_session_dir(paths, uid), final)
    except OSError:
        if old.exists():
            layout.rename_when_free(old, final)
        raise
    shutil.rmtree(old, ignore_errors=True)  # if it fails, recover() does it in the next run


def run_ingest(
    paths: Paths,
    *,
    explicit: list[Path] | None = None,
    force: bool = False,
    compress_logs: bool = True,
    on_event: Callable[[dict], None] | None = None,
) -> int:
    """Ingest raw logs. Returns a process exit code.

    ``on_event`` receives the progress events of design 007, 4.3, except ``end``, which is
    the caller's: only it knows how the process ends.
    """
    report = IngestReport()
    progress = _Progress(on_event)
    logs = layout.raw_logs(paths)
    if explicit:
        found = []
        for path in explicit:
            if path.exists():
                found.append(path)
            else:
                report.errors.append(f"{path} does not exist")
                progress.problem(path.name, "the file does not exist")
        # Naming one recording means its session, so its other recordings come along.
        uids = {session_uid_for(path) for path in found}
        logs = [*found, *(path for path in logs if session_uid_for(path) in uids)]
    elif not logs and not journal.is_pending(paths):  # or the only drive has to be put back
        progress.start(0)
        print("no raw logs found", file=sys.stderr)
        return EXIT_NO_LOGS

    # Shared with session deletion (feature 003, FR-031): the two never interleave.
    try:
        with write_lock(paths, "ingest"):
            layout.recover(paths)
            if not explicit:
                # Listed again: drives may have been deleted until the lock was ours.
                logs = layout.raw_logs(paths)
            _ingest_all(paths, logs, report, progress, force=force or bool(explicit),
                        compress_logs=compress_logs)
    except WriteLockBusy as exc:
        progress.start(0)
        print(f"another writer is busy ({exc.holder}); try again shortly", file=sys.stderr)
        return EXIT_BUSY

    _print_report(report)
    return report.exit_code


@dataclass(frozen=True)
class _Known:
    """What the library holds, and what is being recorded, when the run starts."""

    versions: dict[str, str]
    stored: dict[str, set[str]]
    live_uid: str | None


_CURRENT, _LIVE, _SHRINKS = "current", "being recorded", "would shrink"


def _why_not_built(group: list[Path], known: _Known, *, force: bool) -> str | None:
    """Why this session is known not to need building, or None if it needs it."""
    uid = session_uid_for(group[0])
    ids = {recording_id_for(path) for path in group}
    stored = known.stored.get(uid, set())
    if not force and known.versions.get(uid) == INGEST_VERSION and ids <= stored:
        return _CURRENT
    if uid == known.live_uid:
        return _LIVE
    if stored - ids:
        return _SHRINKS
    return None


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None  # reading it will say what is wrong


def _is_small(group: list[Path]) -> bool:
    return sum(_size(path) or 0 for path in group) < SMALL_SESSION_BYTES


def _left_out_now(paths: Paths, group: list[Path]) -> bool:
    """Whether the recorder window wants this session left out at this moment."""
    status = recorder_status(paths.status_path)
    leave_out = left_out(status.get("state"), read_window(paths))
    return leave_out(session_uid_for(group[0]), [recording_id_for(path) for path in group])


def _ingest_all(paths, logs, report, progress, *, force, compress_logs) -> None:
    status = recorder_status(paths.status_path)
    known = _Known(
        versions=catalog.stored_ingest_versions(paths),
        stored=catalog.stored_recording_ids(paths),
        live_uid=str((status.get("session") or {}).get("uid")) if status["recording"] else None,
    )

    def ingest(group: list[Path], *, counted: bool) -> None:
        waits = session_uid_for(group[0]) in waiting
        # Asked again, because a run can take minutes and the window may be closed meanwhile.
        if waits or _left_out_now(paths, group):
            _leave_out(group, report, progress,
                       counted=counted and not waits
                       and _why_not_built(group, known, force=force) is None)
            return
        _ingest_group(paths, group, known, report, progress, force=force,
                      compress_logs=compress_logs, counted=counted)

    # An empty file holds nothing to read, and isn't a recording a session was built from.
    groups = group_recordings([path for path in logs if _size(path) != 0])
    # These stay out for the whole run, because the total of ``start`` doesn't count them.
    waiting = {session_uid_for(group[0]) for group in groups if _left_out_now(paths, group)}
    if progress.on_event is None:
        for group in groups:
            ingest(group, counted=False)
        return

    others = []
    for group in groups:
        if _is_small(group):
            ingest(group, counted=False)
        else:
            others.append(group)
    progress.start(sum(
        session_uid_for(group[0]) not in waiting
        and _why_not_built(group, known, force=force) is None
        for group in others
    ))
    for group in others:
        ingest(group, counted=True)


def _leave_out(
    group: list[Path], report: IngestReport, progress: _Progress, *, counted: bool
) -> None:
    """Nothing of it is touched, also if it is in the library already.

    ``counted``: whether it was part of the total, because it became left out during the run.
    """
    report.left_alone.append(
        f"session {session_uid_for(group[0])} left out while the recorder window is open; "
        f"run ingest again when it is closed"
    )
    progress.left_out([recording_id_for(path) for path in group])
    if counted:
        progress.done += 1
        progress.skipped()


def _ingest_group(
    paths, group, known, report, progress, *, force, compress_logs, counted
) -> None:
    uid = session_uid_for(group[0])
    why_not = _why_not_built(group, known, force=force)
    if why_not == _CURRENT:
        report.sessions_skipped += 1
        if compress_logs and uid != known.live_uid:
            # Left by a run that was interrupted, or that didn't compress.
            _compress_all(group, report, progress)
        return
    if why_not == _LIVE:
        # Stored now, it would look complete to every later run.
        report.left_alone.append(
            f"session {uid} is being recorded; run ingest again when it ends"
        )
        return
    if why_not == _SHRINKS:
        ids = {recording_id_for(path) for path in group}
        _would_shrink(uid, ids, known.stored, report)
        return

    try:
        written = ingest_recordings(paths, group, stored=known.stored, report=report)
        report.logs_processed += len(group)
    except Exception as exc:  # one bad session must not stop the rest
        if any(is_gone(path) for path in group):
            # Deleted after it was listed, which is no problem. What is left of the session
            # is built by the next run.
            uid = session_uid_for(group[0])
            report.left_alone.append(f"session {uid} skipped: a recording of it was deleted")
            if rest := [recording_id_for(path) for path in group if not is_gone(path)]:
                progress.left_out(rest)
            progress.done += counted
            if counted:
                progress.skipped()
            return
        names = ", ".join(path.name for path in group)
        log.exception("failed to ingest %s", names)
        report.errors.append(f"{names}: {exc}")
        progress.done += counted
        progress.problem(names, exc, counted=counted)
        return

    progress.done += counted
    for written_uid in written:
        progress.session(written_uid, counted=counted)
    if counted and not written:
        progress.skipped()

    if compress_logs:
        _compress_all(group, report, progress)


def _compress_all(group: list[Path], report: IngestReport, progress: _Progress) -> None:
    for path in group:
        _compress(path, report, progress)


def _compress(log_path: Path, report: IngestReport, progress: _Progress) -> None:
    if is_compressed(log_path) or is_gone(log_path):
        return
    if log_path.with_name(log_path.name + ZST_SUFFIX).exists():
        return  # two copies of one recording: neither is replaced nor removed here
    try:
        before = log_path.stat().st_size
        after_path = compress_log(log_path)
        report.compressed_bytes_saved += before - after_path.stat().st_size
    except OSError as exc:
        report.errors.append(f"{log_path.name}: compression failed, original kept ({exc})")
        progress.problem(log_path.name, f"compression failed, original kept ({exc})")


def _print_report(report: IngestReport) -> None:
    print(
        f"ingested {report.sessions_written} session(s) from "
        f"{report.logs_processed} log(s)"
    )
    if report.sessions_skipped:
        print(f"  skipped {report.sessions_skipped} already current or uninterpretable")
    for line in report.left_alone:
        print(f"  {line}")
    if report.menu_records_discarded:
        print(f"  discarded {report.menu_records_discarded} menu-state record(s)")
    if report.compressed_bytes_saved > 0:
        print(f"  compression saved {report.compressed_bytes_saved / 1e6:.1f} MB")
    if report.unknown_packets:
        print(f"  {report.unknown_packets} packet(s) in an unrecognised format:", file=sys.stderr)
        for line in report.unknown_detail:
            print(f"    {line}", file=sys.stderr)
    for error in report.errors:
        print(f"  error: {error}", file=sys.stderr)
