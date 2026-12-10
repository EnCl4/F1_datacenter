"""Past-best reference laps for the live delta (feature 004, research R4).

Read-only against the derived store (principle VII): the live service never writes it.
"Comparable" follows principle VI: the same circuit, the same assists and the same tyre
family (dry, intermediate or wet). The session being driven is excluded, so replaying a
session that is already in the library does not measure it against itself.
"""

from __future__ import annotations

import logging

import duckdb
import numpy as np

from f1dc.config import Paths
from f1dc.live.engine import COMPOUNDS, REF_PAST, PastReferenceProvider, ReferenceLap
from f1dc.store import catalog

log = logging.getLogger("f1dc.live.reference")


def make_provider(paths: Paths) -> PastReferenceProvider:
    def provide(track_id: int, summary: str, family: str, exclude_uid: str) -> ReferenceLap | None:
        if not catalog.has_data(paths):
            return None
        visual = [v for v, (_code, fam) in COMPOUNDS.items() if fam == family]
        try:
            with catalog.connect(paths) as con:
                rows = con.execute(
                    f"SELECT l.session_uid, l.lap_number, l.lap_time_ms, s.started_at "
                    f"FROM {catalog.LAP_VIEW} l JOIN {catalog.SESSION_VIEW} s USING (session_uid) "
                    f"WHERE s.track_id = ? AND s.assists_summary = ? AND s.session_uid <> ? "
                    f"AND l.counts AND l.lap_time_ms > 0 "
                    f"AND l.tyre_visual_compound IN ({','.join('?' * len(visual))}) "
                    f"ORDER BY l.lap_time_ms LIMIT 10",
                    [track_id, summary, exclude_uid, *visual],
                ).fetchall()
        except duckdb.Error:
            log.exception("past reference lookup failed")
            return None
        for uid, lap, lap_time, started in rows:
            trace = catalog.get_trace(paths, uid, int(lap))
            if not trace or trace["distance_m"][-1] < 100:
                continue
            times = np.array([np.nan if v is None else v for v in trace["time_ms"]], dtype=float)
            return ReferenceLap(REF_PAST, int(lap_time), times,
                                f"lap {lap} of {str(started)[:10]}")
        return None

    return provide
