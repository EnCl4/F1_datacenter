"""What earlier drives at a circuit say about the drive now (feature 010, D10, D12, D14).

Read-only, from the library. A value the library can't answer is None, so that the live page
says "not known" instead of showing a number without a source.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from statistics import median

import numpy as np

from f1dc.config import Paths
from f1dc.ingest.traces import GAP_THRESHOLD_M
from f1dc.live.reference import day_in_words, local_day
from f1dc.live.stop_loss import PUBLISHED, SOURCE
from f1dc.store import catalog, layout
from f1dc.wire.f1_2023.enums import RACE, session_category

log = logging.getLogger("f1dc.live.earlier")

ENGINE_DRIVES = 5
NORMAL_LAPS = 3
SHAPE_STEP_M = 8


@dataclass(frozen=True)
class Earlier:
    engine_c: float | None = None
    engine_from: str | None = None  # "5 drives here"
    stop_loss_s: float | None = None
    stop_from: str | None = None  # "real F1, ..." or "your race here on 9 October"
    shape: list[list[float]] | None = None  # [[x, z], ...], from the line on


def load(
    paths: Paths, track_id: int, formula: int, session_type: int, exclude_uid: str
) -> Earlier:
    """``exclude_uid`` is the drive being driven: the library may hold a part of it."""
    uid = str(exclude_uid)

    def known[T](read: Callable[[], T | None]) -> T | None:
        try:
            return catalog.read_retrying(read) if catalog.has_data(paths) else None
        except Exception:  # one unreadable file mustn't take the other values away
            log.exception("reading earlier drives failed")
            return None

    engine = known(lambda: _engine(paths, track_id, formula, session_type, uid))
    # The published value first (D12); the driver's own stops where there is none.
    if (published := PUBLISHED.get(track_id)) is not None:
        stop = (published, SOURCE)
    else:
        stop = known(lambda: _stop_loss(paths, track_id, formula, uid))
    return Earlier(*(engine or (None, None)), *(stop or (None, None)),
                   known(lambda: _shape(paths, track_id, uid)))


# ---------------------------------------------------------------------------- engine


def _engine(
    paths: Paths, track_id: int, formula: int, session_type: int, exclude_uid: str
) -> tuple[float, str] | None:
    """The middle of the highest engine temperature of each counting lap (D10)."""
    files = catalog.session_files(paths, layout.LAP_CAR_FILE)
    if not files:
        return None
    with catalog.connect(paths) as con:
        rows = con.execute(
            f"SELECT s.session_uid, c.engine_temp_max "
            f"FROM {catalog.SESSION_VIEW} s JOIN {catalog.LAP_VIEW} l USING (session_uid) "
            f"JOIN read_parquet({catalog.sql_files(files)}, union_by_name=true) c "
            f"ON c.session_uid = l.session_uid AND c.lap_number = l.lap_number "
            f"WHERE s.track_id = ? AND s.formula = ? AND s.session_category = ? "
            f"AND s.session_uid <> ? AND l.counts "
            f"AND c.engine_temp_max > 0 AND NOT isnan(c.engine_temp_max) "
            f"ORDER BY s.started_at DESC, s.session_uid",
            [track_id, formula, session_category(session_type), exclude_uid],
        ).fetchall()
    by_drive: dict[str, list[float]] = defaultdict(list)
    for uid, highest in rows:
        by_drive[uid].append(highest)
    drives = list(by_drive.values())[:ENGINE_DRIVES]
    if not drives:
        return None
    source = "1 drive here" if len(drives) == 1 else f"{len(drives)} drives here"
    return round(median(value for drive in drives for value in drive), 1), source


# ---------------------------------------------------------------------------- stops


def _stop_loss(
    paths: Paths, track_id: int, formula: int, exclude_uid: str
) -> tuple[float, str] | None:
    """The driver's own stops in the newest race here that has any (D12)."""
    with catalog.connect(paths) as con:
        rows = catalog.query_rows(
            con,
            f"SELECT s.started_at, l.session_uid, l.lap_number, l.lap_time_ms, l.counts, "
            f"l.pit_status, l.num_pit_stops, l.stint_index, l.under_safety_car "
            f"FROM {catalog.SESSION_VIEW} s JOIN {catalog.LAP_VIEW} l USING (session_uid) "
            f"WHERE s.track_id = ? AND s.formula = ? AND s.session_category = ? "
            f"AND s.session_uid <> ? ORDER BY s.started_at DESC, s.session_uid, l.lap_number",
            [track_id, formula, RACE, exclude_uid],
        )
    races: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        races[row["session_uid"]].append(row)
    for laps in races.values():
        losses = stop_losses(laps)
        if losses:
            day = day_in_words(local_day(laps[0]["started_at"]))
            return round(median(losses) / 1000, 1), f"your race here on {day}"
    return None


def stop_losses(laps: list[dict]) -> list[int]:
    """Time lost in each stop of one race, in ms: lap in + lap out - 2 x the middle of the 3
    normal laps before. Left out are stops with a safety car, without 3 normal laps since the
    last stop, or without new tyres, which is how a drive-through looks."""
    by_number = {lap["lap_number"]: lap for lap in laps}
    losses = []
    normal: list[int] = []  # since the last stop
    for number, lap in sorted(by_number.items()):
        if lap["counts"]:
            normal.append(lap["lap_time_ms"])
        if not lap["pit_status"]:
            continue
        before, normal = normal[-NORMAL_LAPS:], []
        out, after = by_number.get(number + 1), by_number.get(number + 2)
        if (
            len(before) == NORMAL_LAPS
            and out is not None
            and after is not None
            and lap["lap_time_ms"]
            and out["lap_time_ms"]
            and not (lap["under_safety_car"] or out["under_safety_car"])
            and out["num_pit_stops"] == lap["num_pit_stops"] + 1
            and after["num_pit_stops"] == out["num_pit_stops"]
            and after["stint_index"] != lap["stint_index"]
        ):
            losses.append(round(lap["lap_time_ms"] + out["lap_time_ms"] - 2 * median(before)))
    return losses


# ---------------------------------------------------------------------------- shape


def _shape(paths: Paths, track_id: int, exclude_uid: str) -> list[list[float]] | None:
    """The line of the best lap of the newest drive that has a full one (D14).

    Any car type: the circuit is the same. A lap through the pits would draw the pit lane.
    """
    with catalog.connect(paths) as con:
        rows = con.execute(
            f"SELECT s.session_uid, l.lap_number, s.track_length_m "
            f"FROM {catalog.SESSION_VIEW} s JOIN {catalog.LAP_VIEW} l USING (session_uid) "
            f"WHERE s.track_id = ? AND s.session_uid <> ? AND s.track_length_m > 0 "
            f"AND l.lap_time_ms > 0 AND l.pit_status = 0 "
            f"ORDER BY s.started_at DESC, s.session_uid, l.counts DESC, l.lap_time_ms",
            [track_id, exclude_uid],
        ).fetchall()
    laps: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for uid, lap, length in rows:
        laps[uid].append((int(lap), int(length)))
    for uid, of_drive in laps.items():
        for lap, length in of_drive[:3]:  # more would read many files for a poor drive
            channels = catalog.get_lap_channels(paths, uid, ("x", "z"), lap).get(lap)
            if channels and (shape := shape_of(channels["x"], channels["z"], length)):
                return shape
    return None


def shape_of(x: np.ndarray, z: np.ndarray, length: int) -> list[list[float]] | None:
    """A point every 8 m, or None if the lap has a gap. Index = metre."""
    metres = np.arange(min(len(x), length + 1))
    known = metres[~(np.isnan(x[metres]) | np.isnan(z[metres]))]
    if not len(known) or max(np.diff([0, *known, length])) > GAP_THRESHOLD_M:
        return None
    points = np.arange(0, length, SHAPE_STEP_M)
    return [
        [round(a, 1), round(b, 1)]
        for a, b in zip(np.interp(points, known, x[known]).tolist(),
                        np.interp(points, known, z[known]).tolist(), strict=True)
    ]
