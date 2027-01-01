"""Feature 008 -- questions about the whole library: its circuits and its car setups.

The answers are described in ``specs/008-new-pages/design.md``, 4.3 and 4.4. Nothing is stored.
"""

from __future__ import annotations

import hashlib
from itertools import groupby
from typing import Any

import numpy as np

from rdc.analysis.compare import LapRef
from rdc.config import Paths
from rdc.ingest import INGEST_VERSION
from rdc.store import catalog, layout

OUTLINE_EVERY_M = 32

Row = dict[str, Any]
Points = list[list[int]]


# ---------------------------------------------------------------------------- circuits


def circuits(paths: Paths) -> list[Row]:
    """Every circuit with a full lap, the one driven last first.

    ``best`` holds the fastest counting lap of each session type and car, fastest first;
    of equal laps, the one driven first. It is empty if no lap at the circuit counts.
    """
    if not catalog.has_data(paths):
        return []

    def read() -> tuple[list[Row], list[Row]]:
        with catalog.connect(paths) as con:
            laps = f"{catalog.SESSION_VIEW} s JOIN {catalog.LAP_VIEW} l USING (session_uid)"
            found = catalog.query_rows(
                con,
                f"SELECT track_id, any_value(track_name) AS track_name, "
                f"any_value(game) AS game, "
                f"arg_max(track_length_m, started_at) AS length_m, "
                f"count(DISTINCT session_uid) AS drives, max(started_at) AS last_at "
                f"FROM {laps} WHERE lap_time_ms > 0 GROUP BY track_id ORDER BY last_at DESC",
            )
            full = catalog.query_rows(
                con,
                f"SELECT track_id, formula, car_name, session_uid, lap_number, lap_time_ms, "
                f"session_type_name, counts FROM {laps} WHERE lap_time_ms > 0 "
                f"ORDER BY counts DESC, lap_time_ms, started_at, lap_number",
            )
        return found, full

    found, full = catalog.read_retrying(read)
    for circuit in found:
        driven = [lap for lap in full if lap["track_id"] == circuit["track_id"]]
        here = [lap for lap in driven if lap["counts"]]
        circuit["outline"] = _outline(paths, here or driven)
        best: dict[tuple, Row] = {}
        for lap in here:
            best.setdefault((lap["session_type_name"], lap["formula"]), lap)
        circuit["best"] = [
            {
                "session_uid": lap["session_uid"],
                "lap_number": lap["lap_number"],
                "lap_time_ms": lap["lap_time_ms"],
                "session_type_name": lap["session_type_name"],
                "formula": lap["formula"],
                "car_name": lap["car_name"],
                "car_type_name": catalog.car_type_name(lap["formula"], lap["car_name"]),
            }
            for lap in best.values()
        ]
    return found


def _outline(paths: Paths, laps_here: list[Row]) -> Points:
    """The circuit's shape from the first of these laps with a trace, or no points without one.

    They are the counting laps, fastest first; that lap also defines the zones of its car type
    (design D3). If no lap at the circuit counts, they are all full laps: one that left the
    track still shows the shape (spec 012, C17).
    """
    laps = (LapRef(lap["session_uid"], lap["lap_number"]) for lap in laps_here)
    return next((points for lap in laps if (points := _points(paths, lap))), [])


#: Lap -> its traces file as it was when read, and its points.
_known_points: dict[tuple[str, LapRef], tuple[tuple, Points]] = {}


def _points(paths: Paths, lap: LapRef) -> Points:
    def state() -> tuple | None:
        file = catalog.session_file(paths, lap.session_uid, layout.TRACES_FILE)
        if file is None:
            return None
        found = file.stat()
        return found.st_ino, found.st_mtime_ns, found.st_size

    # Asked before the lap is read: if it is replaced in between, the next call reads it again.
    now = catalog.read_retrying(state)
    key = (str(paths.data_dir), lap)
    known = _known_points.get(key)
    if known is None or known[0] != now:
        channels = catalog.get_lap_channels(
            paths, lap.session_uid, ("x", "z"), lap_number=lap.lap_number
        ).get(lap.lap_number)
        if now is None or channels is None:
            return []  # no trace, or deleted meanwhile
        points = np.stack((channels["x"], channels["z"]), axis=1)[::OUTLINE_EVERY_M]
        points = points[~np.isnan(points).any(axis=1)]
        known = _known_points[key] = (now, np.rint(points).astype(int).tolist())
    return known[1]


# ---------------------------------------------------------------------------- setups


def setups(paths: Paths) -> Row:
    """The setups of every drive, as runs of laps, the newest drive first."""
    if not catalog.has_data(paths):
        return {"items": [], "waiting": 0}

    def read() -> tuple[list[Row], list[str]]:
        files = catalog.session_files(paths, layout.SETUP_FILE)
        with catalog.connect(paths, [catalog.SESSION_VIEW]) as con:
            laps = files and catalog.query_rows(
                con,
                f"SELECT l.* FROM read_parquet({catalog.sql_files(files)}, union_by_name=true) l "
                f"JOIN {catalog.SESSION_VIEW} s USING (session_uid) "
                f"ORDER BY s.started_at DESC, session_uid, lap_number",
            )
            old = con.execute(
                f"SELECT session_uid FROM {catalog.SESSION_VIEW} "
                f"WHERE ingest_version IS DISTINCT FROM ?",
                [INGEST_VERSION],
            ).fetchall()
        return laps, [uid for (uid,) in old]

    laps, old = catalog.read_retrying(read)
    items = []
    for (uid, setup_id), run in groupby(map(_lap_setup, laps), key=lambda lap: lap[:2]):
        run = list(run)
        items.append(
            {
                "session_uid": uid,
                "setup_id": setup_id,
                "from_lap": run[0][2],
                "to_lap": run[-1][2],
                "values": run[0][3],
            }
        )
    return {"items": items, "waiting": _still_to_process(paths, old)}


def _lap_setup(row: Row) -> tuple[str, str, int, Row]:
    """Drive, setup id, lap and values. Fuel load isn't part of the id: it is no setting."""
    # The files hold 32-bit numbers, so 0.05 comes back as 0.05000000074505806.
    values = {
        name: round(value, 4) if isinstance(value, float) else value
        for name, value in row.items()
        if name not in ("session_uid", "lap_number")
    }
    settings = sorted((name, value) for name, value in values.items() if name != "fuel_load")
    setup_id = hashlib.sha256(repr(settings).encode()).hexdigest()[:12]
    return row["session_uid"], setup_id, row["lap_number"], values


def _still_to_process(paths: Paths, uids: list[str]) -> int:
    """How many of these drives will be processed again: those whose recordings all exist."""
    if not uids:
        return 0
    built_from = catalog.stored_recording_ids(paths)
    exist = {file.name.split(".f1raw")[0] for file in layout.raw_logs(paths)}
    return sum(bool(ids := built_from.get(uid)) and ids <= exist for uid in uids)
