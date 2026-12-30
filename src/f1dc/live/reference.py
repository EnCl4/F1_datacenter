"""Past-best reference laps for the live delta (feature 004, research R4).

Read-only against the derived store (principle VII): the live service never writes it.
"Comparable" follows principle VI: the same circuit, the same car type, the same assists and
the same tyre family (dry, intermediate or wet). What else differs is named with the lap
(feature 010, D13). The session being driven is excluded, so replaying a session that is
already in the library does not measure it against itself.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from f1dc.config import Paths
from f1dc.live.engine import (
    COMPOUNDS,
    REF_PAST,
    PastReferenceProvider,
    ReferenceLap,
    times_by_metre,
)
from f1dc.store import catalog

log = logging.getLogger("f1dc.live.reference")

#: ``compare.CONTEXT_FIELDS``, and where the library has them.
_CONTEXT = {
    "session_type_name": "s.session_type_name",
    "formula": "s.formula",
    "assists_summary": "s.assists_summary",
    "tyre": "l.tyre_visual_compound_name",
    "tyre_age_laps": "l.tyre_age_laps",
    "fuel_in_tank_start": "l.fuel_in_tank_start",
    "weather_name": "s.weather_name",
    "track_temp_c": "s.track_temp_c",
    "ai_difficulty": "s.ai_difficulty",
}


def local_day(started_at: str) -> date:
    """The day of a drive on this computer's calendar. The library's times are in UTC."""
    return datetime.fromisoformat(started_at).astimezone().date()


def day_in_words(day: date) -> str:
    """ "9 October", with the year if it isn't this one."""
    words = f"{day.day} {_MONTHS[day.month - 1]}"
    return words if day.year == date.today().year else f"{words} {day.year}"


#: Not ``strftime``, which writes them in the computer's language.
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def make_provider(paths: Paths) -> PastReferenceProvider:
    def find(track_id: int, formula: int, summary: str, family: str,
             exclude_uid: str) -> ReferenceLap | None:
        if not catalog.has_data(paths):
            return None
        visual = [v for v, (_code, fam) in COMPOUNDS.items() if fam == family]

        def read() -> list[dict]:
            with catalog.connect(paths) as con:
                return catalog.query_rows(
                    con,
                    f"SELECT l.session_uid, l.lap_number, l.lap_time_ms, s.started_at, "
                    f"{', '.join(f'{column} AS {name}' for name, column in _CONTEXT.items())} "
                    f"FROM {catalog.LAP_VIEW} l JOIN {catalog.SESSION_VIEW} s USING (session_uid) "
                    f"WHERE s.track_id = ? AND s.formula = ? AND s.assists_summary = ? "
                    f"AND s.session_uid <> ? AND l.counts AND l.lap_time_ms > 0 "
                    f"AND l.tyre_visual_compound IN ({','.join('?' * len(visual))}) "
                    f"ORDER BY l.lap_time_ms LIMIT 10",
                    [track_id, formula, summary, exclude_uid, *visual],
                )

        for row in catalog.read_retrying(read):
            uid, lap = row["session_uid"], int(row["lap_number"])
            trace = catalog.get_trace(paths, uid, lap)
            if not trace or trace["distance_m"][-1] < 100:
                continue
            times = [float("nan") if v is None else v for v in trace["time_ms"]]
            day = local_day(row["started_at"])
            return ReferenceLap(
                REF_PAST, int(row["lap_time_ms"]), times_by_metre(trace["distance_m"], times),
                f"lap {lap} on {day_in_words(day)}",
                date=day.isoformat(), session_uid=uid, lap_number=lap,
                context={name: row[name] for name in _CONTEXT},
            )
        return None

    def provide(track_id: int, formula: int, summary: str, family: str,
                exclude_uid: str) -> ReferenceLap | None:
        try:
            return find(track_id, formula, summary, family, exclude_uid)
        except Exception:  # whatever is wrong with the library, the wheel goes on without it
            log.exception("past reference lookup failed")
            return None

    return provide
