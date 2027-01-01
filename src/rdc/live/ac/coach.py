"""The coach of the live page in Assetto Corsa: where the last lap lost time, and what the pace
and the tyres say (feature 013, design 4.4 and 5.6).

It shows facts and differences. It doesn't say why, and recommends nothing (R8.9, R8.10).

**The numbers are those of the Lap page** for the same two laps (R8.8): the zones, the comparison
(``zones.compare_zones``) and the channels (``catalog.channels_by_metre``) are the same. Three
rules decide which laps are compared:

* **The reference** is the lap that was it while the lap was driven, also if this lap is faster.
* **The zones** are those of the fastest counting lap of this circuit and car, in the library or
  in this drive, up to the lap that just ended. So they can move when a lap is the fastest one,
  and they are then those that the Lap page would use if the drive had ended with this lap. What
  was already said isn't changed afterwards.
* **This drive in the library** is left out everywhere, as the drive itself is the newer one. It
  is there if the recorder was started again during the drive.

Threads: ``take`` only keeps what is needed of a finished lap, in the thread that feeds the
engine. ``turn`` belongs to the thread that tells the pages, and starts the work in a thread of
its own. So nothing waits for it, and while the drive so far is read quickly, the old laps are
only kept and not worked on: the coach speaks about the newest lap.
"""

from __future__ import annotations

import math
import threading
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import combinations
from statistics import median
from typing import TYPE_CHECKING, Any

import numpy as np

from rdc.analysis import car, zones
from rdc.analysis.compare import CompareError
from rdc.analysis.zones import Channels, Zone
from rdc.config import Paths
from rdc.games.ac_files import Section
from rdc.ingest.ac.drive import AcDrive, DrivenLap
from rdc.ingest.car import WHEELS
from rdc.live.ac.engine import FinishedLap
from rdc.live.engine import ReferenceLap
from rdc.models import EXCLUSION_INCOMPLETE
from rdc.store import catalog

if TYPE_CHECKING:
    from rdc.live.ac.drive import Trouble

MOST_LOST = 3
CLEAR_MS = zones.EQUAL_MS
"""A smaller loss or gain isn't one, as in the sentences of the Lap page."""
CLEAR_M = 3
CLEAR_KPH = 3

PACE_FROM = 4
PACE_LAPS = 10
"""The pace is that of so many counting laps, the newest ones."""

BEST_LAPS = 5
ENOUGH_BEST = 3

NO_REFERENCE = "no_reference"
"""The other reasons are those for which a lap doesn't count: ``rdc.models.EXCLUSION_*``."""


# ---------------------------------------------------------------------------- what is said


@dataclass(frozen=True)
class Corner:
    """A zone, and what was different there. None: the same, or not known."""

    zone: int
    name: str | None
    """None: the page says its number and where it is."""
    at_m: int
    from_m: int
    to_m: int
    """The loss is that from here to there."""
    loss_ms: int
    """Below 0: time was gained."""
    brake_m: int | None
    """Above 0: braked later than on the reference lap."""
    slowest_kph: int | None
    """Above 0: faster at the slowest point."""
    throttle_m: int | None
    """Above 0: full throttle later."""


@dataclass(frozen=True)
class AgainstBest:
    lap: float | None
    """The average of the lap."""
    best: float | None
    """The middle one of the best laps. None with fewer than 3 of them."""
    diff: float | None
    """Above 0: the lap was higher."""


@dataclass(frozen=True)
class TyreAgainstBest:
    """One tyre. Pressure in psi, and the surface inside, in the middle and outside in °C."""

    laps: int
    """How many best laps there are, up to 5."""
    psi: AgainstBest
    in_c: AgainstBest
    mid_c: AgainstBest
    out_c: AgainstBest


@dataclass(frozen=True)
class Coach:
    lap: int
    reference: str | None
    """ "lap 2 of this drive"."""
    differs: tuple[str, ...]
    """What wasn't the same on the reference lap, in plain words."""
    why_none: str | None
    """Why there is no advice: ``no_reference``, ``pit``, ``first_lap`` (of a race, with its
    standing start), ``off_track`` or ``incomplete``."""
    zones: tuple[Zone, ...] = ()
    """All that were compared."""
    lost: tuple[Corner, ...] = ()
    """Up to 3, the largest loss first."""
    best: Corner | None = None
    pace_s: float | None = None
    """Per lap. Above 0: the laps get slower."""
    pace_laps: int = 0
    """From so many counting laps since the last change of tyres, 10 at most. Below 4, there is no
    pace yet."""
    tyre: str | None = None
    tyres: tuple[TyreAgainstBest, ...] | None = None
    """None: the lap has no averages that can be compared, because it touched the pits or wasn't
    recorded from line to line."""


# ---------------------------------------------------------------------------- the rules


def names(found: Iterable[Zone], sections: Sequence[Section], length_m: int) -> dict[int, str]:
    """Number of a zone -> the game's name for its slowest point. Zones with the same name get a
    number, in the order of the lap. Zones without a name aren't in the answer."""
    named = {
        zone.number: name
        for zone in found
        if length_m and (name := _section_at(zone.slowest_m / length_m, sections)) is not None
    }
    times, so_far = Counter(named.values()), Counter()
    for number, name in named.items():
        if times[name] > 1:
            so_far[name] += 1
            named[number] = f"{name} {so_far[name]}"
    return named


def _section_at(share: float, sections: Sequence[Section]) -> str | None:
    """Where two overlap, which two layouts of the game have, the shorter one says more."""

    def width(section: Section) -> float:
        return section.end - section.start + (section.end < section.start)

    here = [
        s
        for s in sections
        if (s.start <= share < s.end if s.start < s.end else share >= s.start or share < s.end)
    ]
    return min(here, key=width).name if here else None


def _clear(ours: int | None, theirs: int | None, limit: int) -> int | None:
    """The difference, unless it's too small to be one or isn't known."""
    if ours is None or theirs is None or abs(ours - theirs) < limit:
        return None
    return ours - theirs


def _corner(zone: Zone, ours: dict[str, Any], theirs: dict[str, Any]) -> Corner:
    return Corner(
        zone=zone.number,
        name=None,  # the game's files can come later
        at_m=zone.slowest_m,
        from_m=zone.start_m,
        to_m=zone.end_m,
        loss_ms=ours["loss_ms"],
        brake_m=_clear(ours["brake_start_m"], theirs["brake_start_m"], CLEAR_M),
        slowest_kph=_clear(ours["slowest_kph"], theirs["slowest_kph"], CLEAR_KPH),
        throttle_m=_clear(ours["full_throttle_m"], theirs["full_throttle_m"], CLEAR_M),
    )


def corners(
    lap: Channels, reference: Channels, found: Sequence[Zone]
) -> tuple[tuple[Corner, ...], Corner | None] | None:
    """The largest losses, and the zone with the largest gain.

    None if a gap in one of the two laps hides the loss of a zone: nobody can say then which
    ones are the largest.
    """
    compared = zones.compare_zones(lap, reference, found)
    if any(ours["loss_ms"] is None for ours in compared):
        return None
    every = [
        _corner(zone, ours, zones.zone_values(reference, zone))
        for zone, ours in zip(found, compared, strict=True)
    ]
    lost = sorted((c for c in every if c.loss_ms >= CLEAR_MS), key=lambda c: -c.loss_ms)
    gained = [c for c in every if c.loss_ms <= -CLEAR_MS]
    return tuple(lost[:MOST_LOST]), min(gained, key=lambda c: c.loss_ms, default=None)


def pace(laps: Sequence[tuple[int, int]]) -> float | None:
    """Seconds per lap, from the numbers and times of counting laps: the middle one of the slopes
    between all pairs, so that one bad lap doesn't change it."""
    if len(laps) < PACE_FROM:
        return None
    slopes = ((b_ms - a_ms) / (b - a) for (a, a_ms), (b, b_ms) in combinations(laps, 2))
    return round(median(slopes) / 1000, 3)


# ---------------------------------------------------------------------------- the tyres

#: Value -> what ``DrivenLap.values`` and the columns of the library call it.
_TYRE_VALUES = {
    "psi": ("pressure", "pressure_avg"),
    "in_c": ("surface_in", "tyre_surface_in_avg"),
    "mid_c": ("surface", "tyre_surface_avg"),
    "out_c": ("surface_out", "tyre_surface_out_avg"),
}


@dataclass(frozen=True)
class TyreLap:
    time_ms: int
    values: dict[str, tuple[float | None, ...]]
    """Name in ``_TYRE_VALUES`` -> the average of the lap for each tyre."""


def _averages(drive: AcDrive, lap: DrivenLap) -> dict[str, tuple[float | None, ...]]:
    """As ``ingest.ac.builder.lap_car_rows`` gives them to the library, with its 32 bits."""
    return {
        name: tuple(
            float(np.float32(mean.total / mean.count))
            if mean.count and source in drive.moves
            else None
            for mean in lap.values[source]
        )
        for name, (source, _) in _TYRE_VALUES.items()
    }


def _fastest(laps: Iterable[TyreLap]) -> tuple[TyreLap, ...]:
    """Of equal ones, those that come first."""
    return tuple(sorted(laps, key=lambda lap: lap.time_ms)[:BEST_LAPS])


def against_best(
    now: dict[str, tuple[float | None, ...]], best: Sequence[TyreLap]
) -> tuple[TyreAgainstBest, ...]:
    """Every value is rounded to what the page shows before the difference is taken."""

    def compared(name: str, wheel: int) -> AgainstBest:
        lap = _rounded(now[name][wheel])
        known = [v for of in best if (v := of.values[name][wheel]) is not None]
        middle = _rounded(median(known)) if len(known) >= ENOUGH_BEST else None
        diff = None if lap is None or middle is None else _rounded(lap - middle)
        return AgainstBest(lap, middle, diff)

    return tuple(
        TyreAgainstBest(len(best), **{name: compared(name, wheel) for name in _TYRE_VALUES})
        for wheel in range(len(WHEELS))
    )


def _rounded(value: float | None) -> float | None:
    return None if value is None or not math.isfinite(value) else round(value, 1)


def _tyres_in_library(
    paths: Paths, track_id: int, formula: int, tyre: str, without: str
) -> tuple[TyreLap, ...]:
    """The fastest counting laps with this tyre. Every lap in the library is the driver's own."""
    if not catalog.has_data(paths):
        return ()

    def read() -> list[tuple]:
        with catalog.connect(paths) as con:
            return con.execute(
                f"SELECT l.session_uid, l.lap_number, l.lap_time_ms "
                f"FROM {catalog.LAP_VIEW} l JOIN {catalog.SESSION_VIEW} s USING (session_uid) "
                f"WHERE s.track_id = ? AND s.formula = ? AND s.session_uid <> ? "
                f"AND l.tyre_visual_compound_name = ? AND l.counts AND l.lap_time_ms > 0 "
                f"ORDER BY l.lap_time_ms, s.started_at, l.lap_number",
                [track_id, formula, without, tyre],
            ).fetchall()

    found: list[TyreLap] = []
    read_already: dict[str, dict[int, dict]] = {}
    for uid, number, time_ms in catalog.read_retrying(read):
        if uid not in read_already:
            try:
                rows = car.lap_car(paths, uid)
            except CompareError:  # deleted meanwhile
                rows = []
            read_already[uid] = {row["lap_number"]: row for row in rows}
        if (row := read_already[uid].get(number)) is not None:
            found.append(TyreLap(int(time_ms), {
                name: tuple(row.get(f"{column}_{wheel}") for wheel in WHEELS)
                for name, (_, column) in _TYRE_VALUES.items()
            }))
        if len(found) == BEST_LAPS:
            break
    return tuple(found)


# ---------------------------------------------------------------------------- during a drive


@dataclass(frozen=True)
class _Lap:
    """A lap of this drive."""

    number: int
    time_ms: int
    channels: Channels


@dataclass(frozen=True)
class _Work:
    """What is known about the newest lap. Nothing of it is changed any more."""

    said: Coach
    """Without what has to be compared."""
    uid: str
    track_id: int
    formula: int
    length_m: int
    driven: Channels | None
    reference: ReferenceLap | None
    own_reference: Channels | None
    """If the reference is a lap of this drive."""
    best: _Lap | None
    """The fastest counting lap of this drive, with the newest one."""
    averages: dict[str, tuple[float | None, ...]] | None
    own_tyres: tuple[TyreLap, ...]


class LapCoach:
    """For one drive."""

    def __init__(self, paths: Paths, trouble: Trouble) -> None:
        self.said: Coach | None = None
        """About the last lap. None before the first one has ended."""
        self.changes = 0
        """How often ``said`` was replaced."""
        self._paths = paths
        self._trouble = trouble

        self._best: _Lap | None = None
        self._tyres: dict[str, tuple[TyreLap, ...]] = {}
        """Name of a tyre -> the fastest counting laps of this drive."""
        self._since_change: list[tuple[int, int]] = []
        """Number and time of each counting lap since the last change of tyres."""

        self._work: _Work | None = None
        self._thread: threading.Thread | None = None
        self._found: Coach | None = None

        # Only for the thread that works. There is never more than one.
        self._past: tuple[tuple[str, int], Channels] | None = None
        self._own_zones: tuple[int, tuple[Zone, ...]] | None = None
        self._library_tyres: tuple[tuple, tuple[TyreLap, ...]] | None = None

    # ------------------------------------------------------------------ a lap has ended

    def take(self, done: FinishedLap) -> None:
        """Keep what is needed of it. This is quick, and never raises."""
        try:
            self._work = self._keep(done)
        except Exception as exc:
            self._trouble.note("keeping a lap for the coach", exc)
            self._work = None
            self._say(None)

    def _keep(self, done: FinishedLap) -> _Work:
        lap, row, reference, before = done.lap, done.row, done.reference, self._best
        if lap.new_tyres:
            self._since_change.clear()
        if row.counts:
            self._since_change = [*self._since_change, (lap.number, row.lap_time_ms)][-PACE_LAPS:]
        since_change = self._since_change
        if lap.tyre_change:  # this lap is the last one of the old tyres
            self._since_change = []

        driven = None
        if done.trace is not None:
            driven = catalog.channels_by_metre(
                done.trace["distance_m"], {name: done.trace[name] for name in zones.CHANNELS}
            )
        if row.counts and driven is not None:  # the rule of ``AcEngine.best``
            if before is None or row.lap_time_ms < before.time_ms:
                self._best = _Lap(lap.number, row.lap_time_ms, driven)

        averages, tyre = _averages(done.drive, lap), row.tyre_visual_compound_name
        if row.counts and tyre is not None:
            laps = (*self._tyres.get(tyre, ()), TyreLap(row.lap_time_ms, averages))
            self._tyres[tyre] = _fastest(laps)
        if not lap.recorded or lap.pit_box or lap.pit_lane:
            averages = None

        why_none = row.exclusion_reason
        if why_none is None and driven is None:  # the circuit has no length
            why_none = EXCLUSION_INCOMPLETE
        if why_none is None and reference is None:
            why_none = NO_REFERENCE
        uid = done.session.session_uid
        own = (
            reference is not None
            and before is not None
            and (reference.session_uid, reference.lap_number) == (uid, before.number)
        )
        return _Work(
            said=Coach(
                lap=lap.number,
                reference=(reference and reference.label) or None,
                differs=reference.differs if reference else (),
                why_none=why_none,
                pace_s=pace(since_change),
                pace_laps=len(since_change),
                tyre=tyre,
            ),
            uid=uid,
            track_id=done.session.track_id,
            formula=done.session.formula,
            length_m=done.drive.track_length_m,
            driven=driven,
            reference=reference,
            own_reference=before.channels if own else None,
            best=self._best,
            averages=averages,
            own_tyres=self._tyres.get(tyre, ()),
        )

    # ------------------------------------------------------------------ the work

    def turn(self) -> None:
        """Take what was found, and begin with a new lap. Called again and again."""
        if self._thread is not None:
            if self._thread.is_alive():
                return
            self._thread = None
            if self._work is None:  # or it's about an older lap already
                self._say(self._found)
        if self._work is not None:
            work, self._work = self._work, None
            self._thread = threading.Thread(
                target=self._run, args=(work,), name="live-coach", daemon=True
            )
            self._thread.start()

    @property
    def working(self) -> bool:
        return self._thread is not None or self._work is not None

    def _say(self, said: Coach | None) -> None:
        self.said = said
        self.changes += 1

    def _run(self, work: _Work) -> None:
        try:
            self._found = self._answer(work)
        except Exception as exc:  # the rest of the page goes on
            self._found = None
            self._trouble.note("the coach", exc)

    def _answer(self, work: _Work) -> Coach:
        said = work.said
        if said.why_none is None:
            said = self._compare(work)
        if work.averages is not None:
            said = replace(said, tyres=against_best(work.averages, self._best_tyres(work)))
        return said

    def _compare(self, work: _Work) -> Coach:
        reference = work.own_reference
        if reference is None:
            reference = self._past_channels(work.reference)
        if reference is None:  # deleted from the library meanwhile
            return replace(work.said, why_none=NO_REFERENCE)
        found = self._zones(work)
        # The Lap page gives every lap of a drive the length of the longest one, which is the
        # length of the circuit, and the reference lap its own.
        metres = np.arange(len(work.driven["time_ms"]))
        driven = catalog.channels_by_metre(metres, work.driven, work.length_m + 1)
        compared = corners(driven, reference, found)
        if compared is None:
            return replace(work.said, why_none=EXCLUSION_INCOMPLETE)
        lost, best = compared
        return replace(work.said, zones=found, lost=lost, best=best)

    def _past_channels(self, reference: ReferenceLap) -> Channels | None:
        """Of a lap in the library. It's read once and kept."""
        key = reference.session_uid, reference.lap_number
        if self._past is None or self._past[0] != key:
            uid, number = key
            lap = catalog.get_lap_channels(
                self._paths, uid, zones.CHANNELS, lap_number=number
            ).get(number)
            if lap is None:
                return None
            self._past = key, lap
        return self._past[1]

    def _zones(self, work: _Work) -> tuple[Zone, ...]:
        found = zones.zones_for(self._paths, work.track_id, work.formula, without=work.uid)
        best = work.best
        # Of equal laps the one driven first defines them, which is the one in the library.
        if best is None or (found is not None and found.lap_time_ms <= best.time_ms):
            return found.zones if found is not None else ()
        if self._own_zones is None or self._own_zones[0] != best.number:
            self._own_zones = best.number, zones.zones_of(best.channels["speed_kph"])
        return self._own_zones[1]

    def _best_tyres(self, work: _Work) -> tuple[TyreLap, ...]:
        if (tyre := work.said.tyre) is None:
            return ()  # nobody can say that two laps had the same one
        key = tyre, zones.library_state(self._paths)
        if self._library_tyres is None or self._library_tyres[0] != key:
            place = work.track_id, work.formula
            self._library_tyres = key, _tyres_in_library(self._paths, *place, tyre, work.uid)
        return _fastest((*self._library_tyres[1], *work.own_tyres))
