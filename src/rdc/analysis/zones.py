"""Feature 008 -- braking zones: where they are, what each lap did in them, and in words.

A zone is the stretch around one slowest point. The fastest counting lap of a circuit and
car type defines the zones of every lap there (design D3), so zone 4 is the same place in
every drive. The rules and their numbers are in ``specs/008-new-pages/design.md``, 4.1.

Nothing here is stored. The results of a drive depend on the best lap of other drives, and a
session's files may depend only on its own recording (constitution principle VII).

Every value is rounded to what the app shows before it is used in a sentence, a median or a
sum, so nothing the driver reads can disagree with the numbers next to it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from typing import Any

import numpy as np

from rdc.analysis import compare
from rdc.analysis.compare import CompareError, LapRef
from rdc.config import Paths
from rdc.store import catalog, layout

CHANNELS = ("time_ms", "speed_kph", "throttle", "brake")

# Finding the zones
EDGE_M = 64  #: no slowest point this close to the start or the end of the lap
LOWEST_WITHIN_M = 80  #: it is the lowest speed this far to both sides
FALL_WITHIN_M = 320  #: how far back the higher speed is looked for
FALL_KPH = 25.0
APART_M = 112

# One lap in one zone
BRAKE_WITHIN_M = 350  #: how far before the slowest point braking can start
BRAKE_ON = 0.20
SLOWEST_WITHIN_M = 60
FULL_THROTTLE = 0.95
FULL_THROTTLE_FOR_M = 16
LATER_M = 100

# A whole drive
ENOUGH_LAPS = 3
LEFT_OUT_MS = 1500  #: a loss of this much or more says nothing about the zone

# The sentence
EQUAL_MS = 30
CLEAR_KPH = 3  #: under braking and on the way out
CLEAR_SLOWEST_KPH = 4


@dataclass(frozen=True)
class Zone:
    number: int
    start_m: int
    slowest_m: int
    end_m: int


@dataclass(frozen=True)
class Zones:
    """The zones of one circuit and car type, and the lap that defines them."""

    defined_by: LapRef
    lap_time_ms: int
    zones: tuple[Zone, ...]


Channels = dict[str, np.ndarray]


# ---------------------------------------------------------------------------- finding


def find_zones(speed_kph: np.ndarray) -> list[int]:
    """The slowest points of a lap, in metres. ``speed_kph[i]`` is the speed at metre ``i``.

    Where the lowest speed lasts for several metres, the first one is the slowest point.
    """
    found: list[int] = []
    for i in range(EDGE_M, len(speed_kph) - EDGE_M):
        first = max(0, i - LOWEST_WITHIN_M)
        # argmin gives the first of equal values, and a missing value before any other
        if first + int(np.argmin(speed_kph[first : i + LOWEST_WITHIN_M + 1])) != i:
            continue
        speed = speed_kph[i]
        if np.isnan(speed) or (found and i - found[-1] <= APART_M):
            continue
        if np.nanmax(speed_kph[max(0, i - FALL_WITHIN_M) : i]) - speed > FALL_KPH:
            found.append(i)
    return found


def _divide(slowest: list[int], end_m: int) -> tuple[Zone, ...]:
    """The whole lap divided into zones, each ending halfway to the next slowest point."""
    if not slowest:
        return ()
    borders = [0, *((a + b) // 2 for a, b in pairwise(slowest)), end_m]
    return tuple(
        Zone(number, start, metre, end)
        for number, (metre, (start, end)) in enumerate(
            zip(slowest, pairwise(borders), strict=True), start=1
        )
    )


def zones_of(speed_kph: np.ndarray) -> tuple[Zone, ...]:
    """The zones that a lap defines. Its last metre is the end of the last one."""
    return _divide(find_zones(speed_kph), len(speed_kph) - 1)


#: (data folder, circuit, car type, drive left out) -> the state of the library, and the zones it
#: gave.
_known: dict[tuple[str, int | None, int | None, str], tuple[tuple, Zones | None]] = {}


def zones_for(paths: Paths, track_id: int, formula: int, without: str = "") -> Zones | None:
    """The zones for every lap at this circuit with this car type, or None (D3).

    The fastest counting lap with a trace defines them; of equal laps, the one driven first.
    They are kept in memory only while no session was added, deleted or processed again.

    ``without``: a session whose laps don't take part. The live coach knows them better.
    """
    key = (str(paths.data_dir), track_id, formula, without)
    # The state is read before the laps. If a session is replaced in between, the next call
    # sees another state and works the zones out again.
    state = library_state(paths)
    known = _known.get(key)
    if known is None or known[0] != state:
        known = _known[key] = (state, _work_out(paths, track_id, formula, without))
    return known[1]


def library_state(paths: Paths) -> tuple:
    """Changes whenever a session is added, deleted or processed again."""
    return catalog.read_retrying(lambda: _session_files(paths))


def _session_files(paths: Paths) -> tuple:
    state = []
    for file in catalog.session_files(paths, layout.SESSION_FILE):
        found = file.stat()
        state.append((str(file), found.st_ino, found.st_mtime_ns, found.st_size))
    return tuple(state)


def _work_out(paths: Paths, track_id: int, formula: int, without: str) -> Zones | None:
    for ref, time_ms in _counting_laps(paths, track_id, formula, without):
        lap = catalog.get_lap_channels(
            paths, ref.session_uid, ("speed_kph",), lap_number=ref.lap_number
        ).get(ref.lap_number)
        if lap is not None:
            return Zones(ref, time_ms, zones_of(lap["speed_kph"]))
    return None


def _counting_laps(
    paths: Paths, track_id: int, formula: int, without: str
) -> list[tuple[LapRef, int]]:
    """With their times, fastest first."""
    if not catalog.has_data(paths):
        return []

    def read() -> list[tuple]:
        with catalog.connect(paths) as con:
            return con.execute(
                f"SELECT s.session_uid, l.lap_number, l.lap_time_ms "
                f"FROM {catalog.SESSION_VIEW} s JOIN {catalog.LAP_VIEW} l USING (session_uid) "
                f"WHERE s.track_id = ? AND s.formula = ? AND s.session_uid <> ? "
                f"AND l.counts AND l.lap_time_ms > 0 "
                f"ORDER BY l.lap_time_ms, s.started_at, l.lap_number",
                [track_id, formula, without],
            ).fetchall()

    return [(LapRef(uid, int(lap)), int(ms)) for uid, lap, ms in catalog.read_retrying(read)]


# ---------------------------------------------------------------------------- one lap


def _at(values: np.ndarray, metre: int) -> float | None:
    if metre >= len(values) or np.isnan(values[metre]):
        return None
    return float(values[metre])


def _first(found: np.ndarray, values: np.ndarray) -> int | None:
    """The first true place, or None if there is none or a value before it is missing."""
    if not found.any():
        return None
    first = int(np.argmax(found))
    return None if np.isnan(values[:first]).any() else first


def _braking_from(zone: Zone) -> int:
    return max(zone.start_m, zone.slowest_m - BRAKE_WITHIN_M)


def _brake_on(lap: Channels, zone: Zone) -> int | None:
    """First metre of the search where the brake is on, also if it was on before it."""
    brake = lap["brake"][_braking_from(zone) : zone.slowest_m + 1]
    first = _first(brake > BRAKE_ON, brake)
    return None if first is None else _braking_from(zone) + first


def zone_values(lap: Channels, zone: Zone) -> dict[str, Any]:
    """What a lap did in a zone, whatever it is compared with."""
    end = min(zone.end_m, len(lap["speed_kph"]))  # the border belongs to the next zone

    brake_start = _brake_on(lap, zone)
    if brake_start == _braking_from(zone):
        brake_start = None  # it was on before the search, so where it began isn't known

    slow_from = max(zone.start_m, zone.slowest_m - SLOWEST_WITHIN_M)
    around = lap["speed_kph"][slow_from : min(end, zone.slowest_m + SLOWEST_WITHIN_M + 1)]
    slowest_at = full_throttle = None
    if len(around) and not np.isnan(around).any():
        slowest_at = slow_from + int(np.argmin(around))
        after = slowest_at + 1
        # It starts inside the zone, but its 16 m may go on in the next one.
        throttle = lap["throttle"][after : end + FULL_THROTTLE_FOR_M - 1]
        if len(throttle) >= FULL_THROTTLE_FOR_M:
            full = np.convolve(throttle >= FULL_THROTTLE, np.ones(FULL_THROTTLE_FOR_M), "valid")
            found = _first(full == FULL_THROTTLE_FOR_M, throttle)
            full_throttle = None if found is None else after + found

    later = _at(lap["speed_kph"], min(zone.slowest_m + LATER_M, len(lap["speed_kph"]) - 1))
    return {
        "number": zone.number,
        "brake_start_m": brake_start,
        "slowest_kph": None if slowest_at is None else round(float(lap["speed_kph"][slowest_at])),
        "slowest_at_m": slowest_at,
        "full_throttle_m": full_throttle,
        "later_kph": None if later is None else round(later),
    }


def _loss(lap: Channels, reference: Channels, zone: Zone) -> int | None:
    times = [_at(t["time_ms"], m) for t in (lap, reference) for m in (zone.start_m, zone.end_m)]
    if None in times:
        return None
    start, end, reference_start, reference_end = times
    return round((end - start) - (reference_end - reference_start))


# ---------------------------------------------------------------------------- in words


def _braking_difference(
    lap: Channels, reference: Channels, until: int | None, zone: Zone
) -> float | None:
    """Mean speed difference from the earlier braking point to ``until``, the reference's slowest.

    Braking that began before the search counts from where the search starts. 0 if there was no
    braking before ``until``, and None if missing data hides it.
    """
    if until is None:
        return None
    starts = []
    for channels in (lap, reference):
        if (start := _brake_on(channels, zone)) is not None:
            starts.append(start)
        elif np.isnan(channels["brake"][_braking_from(zone) : zone.slowest_m + 1]).any():
            return None
    if not starts or min(starts) > until:
        return 0.0
    part = slice(min(starts), until + 1)
    difference = float(np.mean(lap["speed_kph"][part] - reference["speed_kph"][part]))
    return None if np.isnan(difference) else difference


def _minus(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a - b


def sentence(
    loss_ms: int | None, braking: float | None, later: int | None, slowest: int | None
) -> str | None:
    """The first of the five rules of design 4.1 that fits, or None if a value it needs is missing.

    The other three are speed differences in km/h; below 0 the lap was slower.
    """
    if loss_ms is None:
        return None
    if abs(loss_ms) < EQUAL_MS:
        return "This zone was as good as on the reference lap."
    if braking is None or later is None:
        return None

    def agrees(difference: float) -> bool:
        return (difference < 0) == (loss_ms > 0)

    clear = [
        (difference, f"{'slower' if difference < 0 else 'faster'} {where}")
        for difference, where in ((braking, "under braking"), (later, "on the way out"))
        if abs(difference) >= CLEAR_KPH
    ]
    if any(agrees(difference) for difference, _ in clear):
        return f"You were {', then '.join(words for _, words in clear)}."
    if slowest is None:
        return None
    if abs(slowest) >= CLEAR_SLOWEST_KPH and agrees(slowest):
        return f"Your slowest speed was {abs(slowest)} km/h {'lower' if slowest < 0 else 'higher'}."
    return "The difference is spread over the zone, with no single clear cause."


# ---------------------------------------------------------------------------- two laps


def compare_zones(
    lap: Channels, reference: Channels, zones: Sequence[Zone]
) -> list[dict[str, Any]]:
    """What a lap did in each zone, its loss against the reference lap, and that in words.

    The Lap page and the live coach both ask here, so they give the same numbers (feature 013,
    R8.8). Both laps come from ``catalog.channels_by_metre``.
    """
    found = []
    for zone in zones:
        ours, theirs = zone_values(lap, zone), zone_values(reference, zone)
        loss = _loss(lap, reference, zone)
        words = sentence(
            loss,
            _braking_difference(lap, reference, theirs["slowest_at_m"], zone),
            _minus(ours["later_kph"], theirs["later_kph"]),
            _minus(ours["slowest_kph"], theirs["slowest_kph"]),
        )
        found.append(ours | {"loss_ms": loss, "sentence": words})
    return found


# ---------------------------------------------------------------------------- a drive


@dataclass(frozen=True)
class _Reference:
    ref: LapRef
    lap_time_ms: int
    channels: Channels


def _reference(paths: Paths, session: dict[str, Any], ref: LapRef) -> _Reference:
    """A lap of any drive at this circuit, chosen by the driver.

    Raises:
        CompareError: the lap doesn't exist, is of another game or circuit, wasn't completed or has
            no trace; the same errors as ``compare``.
    """
    lap = compare.trace(paths, ref)
    compare.check_same_place(session, lap)
    if not lap["lap_time_ms"]:
        raise CompareError(
            "reference_incomplete",
            f"Lap {ref.lap_number} was not completed, so it cannot be the reference",
            409,
        )
    channels = lap["channels"]
    return _Reference(
        ref,
        lap["lap_time_ms"],
        catalog.channels_by_metre(
            channels["distance_m"], {name: channels[name] for name in CHANNELS}
        ),
    )


def drive_zones(paths: Paths, session_uid: str, reference: LapRef | None = None) -> dict[str, Any]:
    """The zones of a drive, with every full lap in each of them (design 4.1)."""
    session = catalog.get_session(paths, session_uid)
    if session is None:
        raise CompareError("session_not_found", f"No session with uid {session_uid}", 404)
    full = [lap for lap in catalog.get_laps(paths, session_uid) if lap["lap_time_ms"]]
    channels = catalog.get_lap_channels(paths, session_uid, CHANNELS)
    traced = {lap["lap_number"]: lap for lap in full if lap["lap_number"] in channels}

    best = session["best_lap_number"]
    if best not in traced:  # no counting lap, or its trace is missing
        best = min(traced, key=lambda number: traced[number]["lap_time_ms"], default=None)
    own = best and _Reference(
        LapRef(session_uid, best), traced[best]["lap_time_ms"], channels[best]
    )
    chosen = own if reference is None else _reference(paths, session, reference)

    found = zones_for(paths, session["track_id"], session["formula"])
    zones = found.zones if found else ()
    of_lap = {n: compare_zones(channels[n], chosen.channels, zones) for n in traced}
    reference_values = [zone_values(chosen.channels, zone) for zone in zones] if chosen else []
    against_best = {n: [_loss(channels[n], own.channels, zone) for zone in zones] for n in traced}

    enough = len(full) >= ENOUGH_LAPS
    counting = [n for n, lap in traced.items() if lap["counts"]]
    joined = None
    if enough and found and best is not None and best == session["best_lap_number"]:
        joined = own.lap_time_ms + sum(
            min([0, *(loss for n in counting if (loss := against_best[n][k]) is not None)])
            for k in range(len(zones))
        )
    # Behind the safety car or through the pit lane, the braking point says nothing about how
    # steady the driver is. `pit_status` says where the car was, not what the game suggested.
    steady = [
        n for n, lap in traced.items() if not lap["pit_status"] and not lap["under_safety_car"]
    ]
    empty = {"usual_loss_ms": None, "brake_spread_m": None, "typical_lap": None}

    def of_drive(k: int) -> dict[str, Any]:
        losses = {n: against_best[n][k] for n in traced if n != best}
        starts = [of_lap[n][k]["brake_start_m"] for n in steady]
        return _usual(losses, counting) | {"brake_spread_m": _spread(starts)}

    return {
        "defined_by": found and _lap_json(found.defined_by),
        "reference": chosen and _lap_json(chosen.ref) | {"lap_time_ms": chosen.lap_time_ms},
        "full_laps": len(full),
        "enough_laps": enough,
        "best_zones_joined_ms": joined,
        "best_zones_gain_ms": None if joined is None else own.lap_time_ms - joined,
        "zones": [
            {
                "number": zone.number,
                "start_m": zone.start_m,
                "slowest_m": zone.slowest_m,
                "end_m": zone.end_m,
            }
            | (of_drive(k) if enough else empty)
            for k, zone in enumerate(zones)
        ],
        "reference_zones": reference_values,
        "laps": [
            {"lap_number": n, "counts": lap["counts"], "zones": of_lap[n]}
            for n, lap in traced.items()
        ],
    }


def _lap_json(ref: LapRef) -> dict[str, Any]:
    return {"session_uid": ref.session_uid, "lap_number": ref.lap_number}


def _usual(losses: dict[int, int | None], counting: list[int]) -> dict[str, Any]:
    """The usual loss, and the counting lap closest to it; the later one of equal laps."""
    known = {n: loss for n, loss in losses.items() if loss is not None}
    usual = [loss for loss in known.values() if abs(loss) < LEFT_OUT_MS]
    if not usual:
        return {"usual_loss_ms": None, "typical_lap": None}
    usual_ms = round(median(usual))
    candidates = [n for n in counting if n in known]
    typical = min(candidates, key=lambda n: (abs(known[n] - usual_ms), -n), default=None)
    return {"usual_loss_ms": usual_ms, "typical_lap": typical}


def _spread(brake_starts: list[int | None]) -> float | None:
    known = [metre for metre in brake_starts if metre is not None]
    return round(float(np.std(known)), 1) if len(known) >= ENOUGH_LAPS else None
