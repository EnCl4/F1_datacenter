"""The best earlier lap, for the live delta in Assetto Corsa (feature 013, design 5.4).

Read-only against the library, as ``rdc.live.reference`` for F1 23. The lap is one of the same
circuit, layout and car model, whatever its tyres and assists. What differs is named with it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from rdc.analysis.compare import context_of
from rdc.config import Paths
from rdc.live.engine import REF_PAST, ReferenceLap, times_by_metre
from rdc.live.reference import day_in_words, local_day
from rdc.store import catalog

log = logging.getLogger("rdc.live.ac.reference")

#: (number of the circuit with its layout, number of the car model, drive to leave out) -> the lap.
#: No number of a circuit or car is also one of F1 23 (``ingest.ac.names``).
AcReferenceProvider = Callable[[int, int, str], ReferenceLap | None]


def make_provider(paths: Paths) -> AcReferenceProvider:
    def find(track_id: int, car: int, exclude_uid: str) -> ReferenceLap | None:
        if not catalog.has_data(paths):
            return None

        def read() -> list[dict]:
            with catalog.connect(paths) as con:
                return catalog.query_rows(
                    con,
                    f"SELECT l.session_uid, l.lap_number "
                    f"FROM {catalog.LAP_VIEW} l JOIN {catalog.SESSION_VIEW} s USING (session_uid) "
                    f"WHERE s.track_id = ? AND s.formula = ? AND s.session_uid <> ? "
                    f"AND l.counts AND l.lap_time_ms > 0 "
                    f"ORDER BY l.lap_time_ms, s.started_at, l.lap_number LIMIT 10",
                    [track_id, car, exclude_uid],
                )

        for row in catalog.read_retrying(read):
            uid, number = row["session_uid"], int(row["lap_number"])
            trace = catalog.get_trace(paths, uid, number)
            session = catalog.get_session(paths, uid)
            lap = next((x for x in catalog.get_laps(paths, uid) if x["lap_number"] == number), None)
            if not trace or trace["distance_m"][-1] < 100 or session is None or lap is None:
                continue
            times = [float("nan") if v is None else v for v in trace["time_ms"]]
            day = local_day(session["started_at"])
            return ReferenceLap(
                REF_PAST,
                int(lap["lap_time_ms"]),
                times_by_metre(trace["distance_m"], times),
                f"lap {number} on {day_in_words(day)}",
                date=day.isoformat(),
                session_uid=uid,
                lap_number=number,
                context=context_of(session, lap),
                sectors_ms=lap["sectors_ms"],
            )
        return None

    def provide(track_id: int, car: int, exclude_uid: str) -> ReferenceLap | None:
        try:
            return find(track_id, car, exclude_uid)
        except Exception:  # whatever is wrong with the library, the wheel goes on without it
            log.exception("looking for an earlier lap failed")
            return None

    return provide
