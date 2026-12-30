"""T054 -- where derived data lives on disk.

One directory per session. That is what makes idempotence structural rather than a matter
of careful transaction handling: re-ingesting a session rewrites its directory and touches
nothing else, and rebuilding the whole store is a delete plus a re-run.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from f1dc.config import Paths

log = logging.getLogger("f1dc.store")

SESSION_FILE = "session.parquet"
LAPS_FILE = "laps.parquet"
STINTS_FILE = "stints.parquet"
TRACES_FILE = "traces.parquet"
LAP_CAR_FILE = "lap_car.parquet"
EXCURSIONS_FILE = "excursions.parquet"
FIELD_FILE = "field.parquet"
FIELD_LAPS_FILE = "field_laps.parquet"
TIMELINE_FILE = "timeline.parquet"
EVENTS_FILE = "events.parquet"
TYRE_SETS_FILE = "tyre_sets.parquet"
SETUP_FILE = "setup.parquet"
RECORDINGS_FILE = "recordings.parquet"
STARRED_FILE = "starred.json"

TEMP_SUFFIX = ".tmp"
OLD_SUFFIX = ".old"

PART_SUFFIX = ".part"
"""Added to the name of a compressed raw log until it is verified."""

RENAME_FOR_SECONDS = 5.0
RENAME_EVERY_SECONDS = 0.01


def session_dir(paths: Paths, session_uid: str) -> Path:
    return paths.sessions_dir / session_uid


def temp_session_dir(paths: Paths, session_uid: str) -> Path:
    """Written first, then renamed into place, so a failed run leaves nothing half-done."""
    return paths.sessions_dir / f".{session_uid}{TEMP_SUFFIX}"


def old_session_dir(paths: Paths, session_uid: str) -> Path:
    """The previous version while it is being replaced. Read only if there is no other."""
    return paths.sessions_dir / f".{session_uid}{OLD_SUFFIX}"


def session_parquet(paths: Paths, session_uid: str) -> Path:
    return session_dir(paths, session_uid) / SESSION_FILE


def laps_parquet(paths: Paths, session_uid: str) -> Path:
    return session_dir(paths, session_uid) / LAPS_FILE


def stints_parquet(paths: Paths, session_uid: str) -> Path:
    return session_dir(paths, session_uid) / STINTS_FILE


def recordings_parquet(paths: Paths) -> Path:
    return paths.derived_dir / RECORDINGS_FILE


def starred_path(paths: Paths) -> Path:
    """User state, not derived output. Ingest never writes it."""
    return paths.derived_dir / STARRED_FILE


def iter_session_dirs(paths: Paths) -> Iterator[Path]:
    if not paths.sessions_dir.exists():
        return
    for entry in sorted(paths.sessions_dir.iterdir()):
        if entry.is_dir() and not entry.name.startswith("."):
            yield entry


def ingested_session_uids(paths: Paths) -> set[str]:
    return {d.name for d in iter_session_dirs(paths) if (d / SESSION_FILE).exists()}


def _scan_session_dirs(paths: Paths) -> dict[str, Path]:
    """One look at the folder: each session's own folder, or its old one if it has no other."""
    current: dict[str, Path] = {}
    old: dict[str, Path] = {}
    if not paths.sessions_dir.exists():
        return {}
    with os.scandir(paths.sessions_dir) as entries:  # knows what is a folder without asking again
        for entry in entries:
            if not entry.name.startswith("."):
                if entry.is_dir():
                    current[entry.name] = paths.sessions_dir / entry.name
            elif entry.name.endswith(OLD_SUFFIX):
                old[entry.name[1 : -len(OLD_SUFFIX)]] = paths.sessions_dir / entry.name
    return dict(sorted({**old, **current}.items()))


def readable_session_dirs(paths: Paths) -> dict[str, Path]:
    """Session uid -> the folder to read it from, sorted by uid.

    One scan can miss a session that is renamed during it, so it scans until two scans in a
    row are equal.
    """
    found = _scan_session_dirs(paths)
    while (again := _scan_session_dirs(paths)) != found:
        found = again
    return found


def readable_session_dir(paths: Paths, session_uid: str) -> Path | None:
    return readable_session_dirs(paths).get(session_uid)


def rename_when_free(source: Path, target: Path, for_seconds: float | None = None) -> None:
    """Rename a session folder, waiting for its readers.

    Windows refuses to rename a folder while a file in it is open.
    """
    when_free(lambda: source.rename(target), for_seconds)


def when_free[T](action: Callable[[], T], for_seconds: float | None = None) -> T:
    """Do something with a file or folder that a reader may have open for a moment."""
    give_up = time.monotonic() + (RENAME_FOR_SECONDS if for_seconds is None else for_seconds)
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= give_up:
                raise
        time.sleep(RENAME_EVERY_SECONDS)


def recover(paths: Paths) -> None:
    """Clean up after a run that was interrupted. Only while holding the write lock.

    Raises:
        OSError: a session's only version couldn't be put back. Nothing may be written or
            deleted then, because the session would look as if it didn't exist.
    """
    from f1dc.store import journal  # it needs this module

    journal.recover(paths)  # first: it can bring back a folder that is looked at below
    if paths.sessions_dir.exists():
        for entry in list(paths.sessions_dir.iterdir()):
            if not entry.name.startswith("."):
                continue
            if entry.name.endswith(TEMP_SUFFIX):
                _remove(entry)
            elif entry.name.endswith(OLD_SUFFIX):
                final = session_dir(paths, entry.name[1 : -len(OLD_SUFFIX)])
                if final.exists():
                    _remove(entry)
                else:
                    rename_when_free(entry, final)

    if paths.raw_dir.exists():
        for part in list(paths.raw_dir.glob(f"*.f1raw.zst{PART_SUFFIX}")):
            if part.with_name(part.name.removesuffix(f".zst{PART_SUFFIX}")).exists():
                _remove(part)
            else:
                log.warning("%s has no original next to it, so it was left there", part.name)


def _remove(path: Path) -> None:
    """Remove a leftover. If that fails, the next run tries again."""
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError as exc:
        log.warning("could not remove %s: %s", path.name, exc)


def raw_logs(paths: Paths) -> list[Path]:
    """Every raw log, compressed or not, oldest first."""
    if not paths.raw_dir.exists():
        return []
    logs = [
        p
        for p in paths.raw_dir.iterdir()
        if p.is_file() and (p.suffix == ".f1raw" or p.name.endswith(".f1raw.zst"))
    ]
    return sorted(logs, key=lambda p: p.name)
