"""T057 -- the read side of the derived Parquet files.

One session is read from its own files with pyarrow. Questions that cover several sessions
use DuckDB, over an **in-memory** connection created per query, whose views list the file of
each session. With no database file there is no single-writer lock to contend with, and the
derived store stays fully described by the Parquet files on disk.

A session can be replaced while it is read. The folders are always asked for with
``layout.readable_session_dirs``, and a read whose files disappeared is repeated by
``read_retrying`` (feature 007).

Starred recordings are the one piece of mutable user state. They live in a small JSON
file that ingest never writes, so starring a session cannot make ingest non-idempotent.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from numpy.typing import ArrayLike

from rdc.config import Paths
from rdc.models import GAME_ASSETTO_CORSA, GAME_F1_23
from rdc.store import layout, schema

SESSION_VIEW = "sessions"
LAP_VIEW = "laps"
STINT_VIEW = "stints"


#: What a read meets while its session is replaced. Windows can also answer that the file is
#: in use (PermissionError); DuckDB raises IOException for all of them.
REPLACED = (FileNotFoundError, PermissionError, duckdb.IOException)
RETRIES = 20
RETRY_AFTER_SECONDS = 0.02

#: The names of the game's ``formula`` numbers. The others keep their number, because nobody
#: has confirmed their name yet (feature 008, D16).
CAR_TYPES = {0: "F1 2023", 5: "Supercar"}

#: What the app says if the game's file with the assists couldn't be read (feature 012, R4.4).
ASSISTS_NOT_KNOWN = "assists not known"


def has_data(paths: Paths) -> bool:
    return bool(layout.readable_session_dirs(paths))


# ---------------------------------------------------------------------------- files


def read_retrying[T](read: Callable[[], T]) -> T:
    """Repeat ``read`` when a file disappeared or is in use, because its session was being replaced.

    ``read`` must ask for the folders again each time: the same paths would fail again.
    """
    for _ in range(RETRIES):
        try:
            return read()
        except REPLACED:
            time.sleep(RETRY_AFTER_SECONDS)
    return read()


def file_in(paths: Paths, session_uid: str, folder: Path, filename: str) -> Path | None:
    """A file of a session, or None if the session doesn't have it.

    Raises:
        FileNotFoundError: the folder is gone, or is an old version being deleted, so a
            missing file says nothing about the session.
    """
    file = folder / filename
    if file.exists() or filename in os.listdir(folder):
        return file
    replaced = folder == layout.old_session_dir(paths, session_uid)
    if replaced and layout.session_dir(paths, session_uid).exists():
        raise FileNotFoundError(f"{folder} is being deleted")
    return None


def session_file(paths: Paths, session_uid: str, filename: str) -> Path | None:
    """A file of one session. Call it inside ``read_retrying``, with the reading."""
    folder = layout.readable_session_dir(paths, session_uid)
    return folder and file_in(paths, session_uid, folder, filename)


def session_files(paths: Paths, filename: str) -> list[Path]:
    """That file of every session that has it. Call it inside ``read_retrying``."""
    return _files_in(paths, layout.readable_session_dirs(paths), filename)


def _files_in(paths: Paths, folders: dict[str, Path], filename: str) -> list[Path]:
    found = (file_in(paths, uid, folder, filename) for uid, folder in folders.items())
    return [file for file in found if file is not None]


def sql_files(files: Iterable[Path]) -> str:
    """The files as a DuckDB list, for ``read_parquet``. A view can't have parameters."""
    return "[" + ", ".join("'" + f.as_posix().replace("'", "''") + "'" for f in files) + "]"


def _read_table(file: Path, **options: Any) -> pa.Table:
    return pq.read_table(file, partitioning=None, **options)


def _session_rows(
    paths: Paths, session_uid: str, filename: str, order: str
) -> list[dict[str, Any]]:
    """The rows of one session's file, or none if there is no such session or file."""

    def read() -> list[dict[str, Any]]:
        file = session_file(paths, session_uid, filename)
        return _read_table(file).sort_by(order).to_pylist() if file else []

    return read_retrying(read)


@cache
def _database() -> duckdb.DuckDBPyConnection:
    """One database for all queries of this program, because making it takes as long as a query.

    It holds no data: per view a table without rows, which gives the columns that the files of
    older versions don't have. They are tables of DuckDB's own, because some queries fail on a
    view with an Arrow one.
    """
    database = duckdb.connect(":memory:")
    database.execute("SET enable_external_file_cache = false")  # a session can be replaced
    for view, columns in (
        (SESSION_VIEW, schema.SESSION_SCHEMA),
        (LAP_VIEW, schema.LAP_SCHEMA),
        (STINT_VIEW, schema.STINT_SCHEMA),
    ):
        database.register("empty", columns.empty_table())
        database.execute(f"CREATE TABLE {view}_columns AS SELECT * FROM empty")
        database.unregister("empty")
    return database


_DATABASE_LOCK = threading.Lock()


def _own_connection() -> duckdb.DuckDBPyConnection:
    """A connection whose views only it sees. Queries run in several threads at once."""
    with _DATABASE_LOCK:
        return _database().cursor()


def connect(
    paths: Paths, views: Collection[str] = (SESSION_VIEW, LAP_VIEW)
) -> duckdb.DuckDBPyConnection:
    """Connection of its own with views over the derived Parquet files.

    Sessions processed by different versions are joined by the names of their columns, and
    every view has every column of its schema (feature 012, D11).

    ``views``: the ones that the query needs. Each one opens a file of every session, which is
    most of the time that a query takes.

    Raises:
        duckdb.IOException: a session was replaced meanwhile, or no session has one of the
            files. A query can raise it too, so do both inside ``read_retrying``.
    """
    con = _own_connection()
    try:
        folders = layout.readable_session_dirs(paths)
        if folders:
            for view, filename, changed in (
                (SESSION_VIEW, layout.SESSION_FILE,
                 f"REPLACE (coalesce(game, '{GAME_F1_23}') AS game)"),
                (LAP_VIEW, layout.LAPS_FILE, ""),
                (STINT_VIEW, layout.STINTS_FILE, ""),
            ):
                if view not in views:
                    continue
                files = _files_in(paths, folders, filename)
                if not files:
                    raise duckdb.IOException(f"no session has a {filename}")
                con.execute(
                    f"CREATE TEMP VIEW {view} AS SELECT * {changed} FROM ("
                    f"SELECT * FROM read_parquet({sql_files(files)}, union_by_name=true) "
                    f"UNION ALL BY NAME SELECT * FROM {view}_columns)"
                )
    except (FileNotFoundError, PermissionError) as exc:
        con.close()
        raise duckdb.IOException(str(exc)) from exc
    except BaseException:
        con.close()
        raise
    return con


def query_rows(
    con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None
) -> list[dict[str, Any]]:
    cursor = con.execute(sql, params or [])
    columns = [d[0] for d in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


# ---------------------------------------------------------------------------- starred


def get_starred(paths: Paths) -> set[str]:
    path = layout.starred_path(paths)
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, TypeError):
        return set()


def set_starred(paths: Paths, session_uid: str, starred: bool) -> None:
    current = get_starred(paths)
    if starred:
        current.add(session_uid)
    else:
        current.discard(session_uid)
    path = layout.starred_path(paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Whole or not at all: a process ended here must not lose every other star.
    temp = path.with_name(path.name + layout.TEMP_SUFFIX)
    temp.write_text(json.dumps(sorted(current), indent=2), encoding="utf-8")
    layout.when_free(lambda: os.replace(temp, path))


# ---------------------------------------------------------------------------- queries


def car_type_name(formula: int | None, car_name: str | None = None) -> str | None:
    """What the app calls a car type, or None if the session doesn't say which it was.

    ``car_name``: of the session. Only Assetto Corsa has one.
    """
    if car_name:
        return car_name
    return None if formula is None else CAR_TYPES.get(formula, f"Car type {formula}")


def _in_words(session: dict[str, Any]) -> None:
    """Add what the app says about any session, wherever it was read from."""
    session["car_type_name"] = car_type_name(session["formula"], session["car_name"])
    if session["game"] == GAME_ASSETTO_CORSA and not session["assists_known"]:
        session["assists_summary"] = ASSISTS_NOT_KNOWN


def list_sessions(
    paths: Paths,
    *,
    track_id: int | None = None,
    session_category: str | None = None,
    session_type: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    include_abandoned: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    """The library list. Ordered most recent first (FR-018)."""
    if not has_data(paths):
        return 0, []

    where: list[str] = []
    params: list[Any] = []
    if track_id is not None:
        where.append("track_id = ?")
        params.append(track_id)
    if session_category:
        where.append("session_category = ?")
        params.append(session_category)
    if session_type is not None:
        where.append("session_type = ?")
        params.append(session_type)
    if date_from:
        where.append("started_at >= ?")
        params.append(date_from)
    if date_to:
        where.append("started_at <= ?")
        params.append(date_to + "T23:59:59")
    if not include_abandoned:
        where.append("ended_naturally")

    clause = f"WHERE {' AND '.join(where)}" if where else ""

    def read() -> tuple[int, list[dict[str, Any]]]:
        with connect(paths) as con:
            total = con.execute(
                f"SELECT count(*) FROM {SESSION_VIEW} {clause}", params
            ).fetchone()[0]
            items = query_rows(
                con,
                f"SELECT s.*, coalesce(full_laps, 0) AS num_full_laps FROM {SESSION_VIEW} s "
                f"LEFT JOIN (SELECT session_uid, count(*) AS full_laps FROM {LAP_VIEW} "
                f"WHERE lap_time_ms > 0 GROUP BY session_uid) USING (session_uid) {clause} "
                f"ORDER BY started_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            )
        return total, items

    total, items = read_retrying(read)
    starred = get_starred(paths)
    for item in items:
        item["starred"] = item["session_uid"] in starred
        _in_words(item)
    return total, items


def get_session(paths: Paths, session_uid: str) -> dict[str, Any] | None:
    def read() -> tuple[list[dict[str, Any]], set[str], list[int | None]]:
        folder = layout.readable_session_dir(paths, session_uid)
        file = folder and file_in(paths, session_uid, folder, layout.SESSION_FILE)
        if not file:
            return [], set(), []
        return (
            _read_table(file).to_pylist(),
            _recording_ids(paths, session_uid, folder),
            _column(paths, session_uid, folder, layout.LAPS_FILE, "lap_time_ms"),
        )

    rows, recording_ids, lap_times = read_retrying(read)
    if not rows:
        return None
    # A file of an older version doesn't have every column.
    session = dict.fromkeys(schema.SESSION_SCHEMA.names) | rows[0]
    session["game"] = session["game"] or GAME_F1_23
    session["starred"] = session_uid in get_starred(paths)
    _in_words(session)
    # `num_laps` also counts an unfinished lap.
    session["num_full_laps"] = sum(bool(ms) for ms in lap_times)
    # More than one when the recorder was restarted during the session (feature 006).
    session["recording_parts"] = max(1, len(recording_ids))
    return session


def get_laps(paths: Paths, session_uid: str) -> list[dict[str, Any]]:
    """Every lap, including those that do not count.

    Returning all of them with ``counts`` and ``exclusion_reason`` attached -- rather than
    a pre-filtered list -- is what keeps the validity rule in exactly one place
    (constitution principle VI).
    """
    every = dict.fromkeys(schema.LAP_SCHEMA.names)  # an older version doesn't have them all
    laps = _session_rows(paths, session_uid, layout.LAPS_FILE, "lap_number")
    return [every | lap for lap in laps]


def get_stints(paths: Paths, session_uid: str) -> list[dict[str, Any]]:
    return _session_rows(paths, session_uid, layout.STINTS_FILE, "stint_index")


def list_tracks(paths: Paths) -> list[dict[str, Any]]:
    if not has_data(paths):
        return []

    def read() -> list[dict[str, Any]]:
        with connect(paths, [SESSION_VIEW]) as con:
            return query_rows(
                con,
                f"SELECT track_id, any_value(track_name) AS track_name, "
                f"count(*) AS session_count FROM {SESSION_VIEW} "
                f"GROUP BY track_id ORDER BY track_name",
            )

    return read_retrying(read)


def session_count(paths: Paths) -> int:
    if not has_data(paths):
        return 0

    def read() -> int:
        with connect(paths, [SESSION_VIEW]) as con:
            return con.execute(f"SELECT count(*) FROM {SESSION_VIEW}").fetchone()[0]

    return read_retrying(read)


def stored_ingest_versions(paths: Paths) -> dict[str, tuple[str, str]]:
    """Session uid -> its game and the ingest version that produced it, for ingest to skip
    current ones. Each game has a version of its own (feature 013)."""

    def read() -> dict[str, tuple[str, str]]:
        found = {
            uid: _columns(paths, uid, folder, layout.SESSION_FILE, ("game", "ingest_version"))
            for uid, folder in layout.readable_session_dirs(paths).items()
        }
        return {
            uid: ((columns.get("game") or [None])[0] or GAME_F1_23, versions[0])
            for uid, columns in found.items()
            if (versions := columns.get("ingest_version"))
        }

    return read_retrying(read)


def stored_recording_ids(
    paths: Paths, session_uids: Collection[str] | None = None
) -> dict[str, set[str]]:
    """Session uid -> the recordings its library entry was built from.

    ``session_uids``: read only these, which is much quicker than the whole library.
    """

    def read() -> dict[str, set[str]]:
        return {
            uid: ids
            for uid, folder in layout.readable_session_dirs(paths).items()
            if (session_uids is None or uid in session_uids)
            and (ids := _recording_ids(paths, uid, folder))
        }

    return read_retrying(read)


def _recording_ids(paths: Paths, session_uid: str, folder: Path) -> set[str]:
    return set(_column(paths, session_uid, folder, layout.RECORDINGS_FILE, "recording_id"))


def _column(paths: Paths, session_uid: str, folder: Path, filename: str, name: str) -> list:
    """One column of a session's file, or an empty list if it can't be read."""
    return _columns(paths, session_uid, folder, filename, [name]).get(name, [])


def _columns(
    paths: Paths, session_uid: str, folder: Path, filename: str, names: Iterable[str]
) -> dict[str, list]:
    """Those of these columns that a session's file has, or none if it can't be read."""
    file = file_in(paths, session_uid, folder, filename)
    if file is None:
        return {}
    try:
        # Not `read_table`: its first use loads pandas, which takes longer than all the rest.
        with pq.ParquetFile(file) as parquet:
            return parquet.read(columns=list(names)).to_pydict()
    except (FileNotFoundError, PermissionError):
        raise  # replaced meanwhile: the caller reads again
    except (OSError, KeyError, pa.ArrowException):
        return {}


def find_path(paths: Paths, session_uid: str) -> Path:
    """The folder to read a session from, or where it would be if it doesn't exist."""
    folder = layout.readable_session_dir(paths, session_uid)
    return folder or layout.session_dir(paths, session_uid)


# ---------------------------------------------------------------------------- traces

_TRACE_KEY_COLUMNS = ("session_uid", "lap_number")

#: Columns that only Assetto Corsa fills.
_SURFACE_SIDES = ("tyre_surface_in_", "tyre_surface_out_")


def get_trace(paths: Paths, session_uid: str, lap_number: int) -> dict[str, list] | None:
    """One lap's per-metre trace, columnar: column name -> values in distance order.

    Reads only this session's traces file. Float NaNs (a recording gap) come back as None.
    The inside and outside of the tyres are left out if the game doesn't give them.
    """

    def read() -> pa.Table | None:
        file = session_file(paths, session_uid, layout.TRACES_FILE)
        if file is None:
            return None
        return _read_table(file, filters=[("lap_number", "==", lap_number)])

    table = read_retrying(read)
    if table is None or not table.num_rows:
        return None
    table = table.sort_by("distance_m")
    return {
        name: column_to_list(table.column(name))
        for name in table.column_names
        if name not in _TRACE_KEY_COLUMNS
        and not (name.startswith(_SURFACE_SIDES) and table[name].null_count == table.num_rows)
    }


def channels_by_metre(
    distance_m: ArrayLike, values: Mapping[str, ArrayLike], length: int | None = None
) -> dict[str, np.ndarray]:
    """Channels of one lap with metre ``i`` at index ``i``, in the 32-bit numbers of the library.

    The rows can be those of a trace that is stored, or of a lap that was just driven: both give
    the same numbers, so the coach can't disagree with the Lap page (feature 013, R8.8).

    ``length``: how many metres, for laps that are longer than this one. A metre without a value
    is NaN.
    """
    metre = np.asarray(distance_m).astype(int)
    found = {}
    for name, given in values.items():
        channel = np.full(int(metre.max()) + 1 if length is None else length, np.nan, np.float32)
        channel[metre] = np.asarray(given, np.float32)  # None becomes NaN
        found[name] = channel
    return found


def get_lap_channels(
    paths: Paths, session_uid: str, channels: Iterable[str], lap_number: int | None = None
) -> dict[int, dict[str, np.ndarray]]:
    """Some channels of every lap of a drive, or of one lap: lap number -> channel -> values.

    Index ``i`` is metre ``i`` of the lap, for every lap. A metre without a value is NaN: a
    recording gap, the metres after the end of a trace, and the metre or two that many laps
    have no row for just before the line. Laps without a trace aren't in the answer.
    """
    channels = list(channels)
    filters = None if lap_number is None else [("lap_number", "==", lap_number)]

    def read() -> pa.Table | None:
        file = session_file(paths, session_uid, layout.TRACES_FILE)
        if file is None:
            return None
        return _read_table(file, columns=["lap_number", "distance_m", *channels], filters=filters)

    table = read_retrying(read)
    if table is None or not table.num_rows:
        return {}
    number, metre = (table.column(name).to_numpy() for name in ("lap_number", "distance_m"))
    values = {name: table.column(name).to_numpy() for name in channels}
    length = int(metre.max()) + 1
    found = {}
    for lap in np.unique(number):
        rows = number == lap
        of_lap = {name: column[rows] for name, column in values.items()}
        found[int(lap)] = channels_by_metre(metre[rows], of_lap, length)
    return found


def column_to_list(column: pa.ChunkedArray) -> list:
    """The values, with NaN as None. Through numpy where possible, which is much faster."""
    whole, decimal = pa.types.is_integer(column.type), pa.types.is_floating(column.type)
    if column.null_count or not (whole or decimal):
        return [None if value != value else value for value in column.to_pylist()]
    array = column.to_numpy(zero_copy_only=False)
    values = array.tolist()
    if decimal:
        for index in np.flatnonzero(np.isnan(array)):
            values[index] = None
    return values
