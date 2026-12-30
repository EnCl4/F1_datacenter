"""One race in numbers and words, for the Race page (feature 008, design 4.2).

The game's position of the other cars isn't stored, so positions and gaps are worked out
from the sums of the lap times. A sum needs every lap from the first one, so positions stop
at a missing lap instead of being guessed.
"""

from __future__ import annotations

import math
import re
from itertools import accumulate, pairwise, takewhile
from statistics import median
from typing import Any

import pyarrow.parquet as pq

from f1dc.analysis.compare import CompareError
from f1dc.config import Paths
from f1dc.store import catalog, layout

#: A lap that differs by this much had a pit stop, a mistake or a safety car in it.
UNUSUAL_LAP_MS = 4_000
#: What the game calls a car that stopped.
STOPPED = ("did not finish", "retired")
#: Speed traps (SPTP) are left out.
EVENT_KINDS = {
    "OVTK": "overtake",
    "PENA": "penalty",
    "FTLP": "fastest",
    "RTMT": "retired",
    "RCWN": "winner",
}

PENALTY_TYPE = re.compile(r"\(type (\d+), infringement \d+\)$")
#: Not a penalty: the game sends it for each car that retires, as measured in all recorded
#: races. It can come without the "retired" event.
RETIRED_PENALTY = 16

Row = dict[str, Any]


def race(paths: Paths, session_uid: str) -> dict[str, Any]:
    """Every car's laps, positions and gaps to the player, and what happened in the race.

    Raises:
        CompareError: ``session_not_found``, ``not_a_race``, or ``data_unavailable`` for a
            session processed before the data of the other cars existed.
    """
    files = _read(paths, session_uid)
    field, laps = files[layout.FIELD_FILE], files[layout.LAPS_FILE]
    lap_ms = _lap_times(field, files[layout.FIELD_LAPS_FILE])
    me = next(car for car in field if car["is_player"])
    mine = lap_ms[me["car_idx"]]
    last = len(mine)
    finished = bool(me["finish_position"])
    events = _with_retirements(files[layout.EVENTS_FILE])
    retired = {event["vehicle_idx"] for event in events if event["code"] == "RTMT"}

    sums = {idx: _sums(times) for idx, times in lap_ms.items()}
    positions = _positions(lap_ms, sums)
    line_position = _line_position(positions[me["car_idx"]], laps, last)
    places = _places(field, sums, positions, me, line_position, last)
    fastest = min((car["best_lap_ms"] for car in field if car["best_lap_ms"]), default=None)

    cars = [
        {
            "car_idx": car["car_idx"],
            "name": car["name"],
            "is_player": car["is_player"],
            "place": places[car["car_idx"]],
            "best_lap_ms": car["best_lap_ms"],
            "fastest_of_race": fastest is not None and car["best_lap_ms"] == fastest,
            "stints": car["stints"],
            "out_on_lap": _out_on_lap(car, len(lap_ms[car["car_idx"]]), retired),
            **_against(car, lap_ms, sums, me["car_idx"], finished),
            "position": positions[car["car_idx"]],
        }
        for car in field
    ]
    cars.sort(key=lambda car: (car["place"] is None, car["place"] or 0, car["car_idx"]))

    return {
        "finished": finished,
        "laps_recorded": last,
        "total_laps": files[layout.SESSION_FILE][0]["total_laps"],
        "line_position": line_position,
        "final_position": me["finish_position"] or None,
        "penalties_s": laps[-1]["penalties_s"] if laps else None,
        "pit_laps": _pit_laps(laps),
        "start_rival": _start_rival(cars),
        "cars": cars,
        "tyres": _tyres(files[layout.STINTS_FILE], laps),
        "conditions": _conditions(files[layout.TIMELINE_FILE], laps),
        "safety_car_laps": [lap["lap_number"] for lap in laps if lap["under_safety_car"]],
        "events": _events(events, field, me["car_idx"]),
    }


# ---------------------------------------------------------------------------- reading


def _read(paths: Paths, session_uid: str) -> dict[str, list[Row]]:
    """The rows of each file, all from the same version of the session."""
    order = {
        layout.SESSION_FILE: "session_uid",
        layout.FIELD_FILE: "car_idx",
        layout.FIELD_LAPS_FILE: "lap_number",
        layout.LAPS_FILE: "lap_number",
        layout.STINTS_FILE: "stint_index",
        layout.TIMELINE_FILE: "session_time_s",
        layout.EVENTS_FILE: "session_time_s",
    }

    def read() -> dict[str, list[Row] | None]:
        folder = layout.readable_session_dir(paths, session_uid)
        if folder is None:
            return {}
        found: dict[str, list[Row] | None] = {}
        for name, column in order.items():
            file = catalog.file_in(paths, session_uid, folder, name)
            found[name] = file and pq.read_table(file, partitioning=None).sort_by(column).to_pylist()
        return found

    files = catalog.read_retrying(read)
    if not files.get(layout.SESSION_FILE):
        raise CompareError("session_not_found", f"No session with uid {session_uid}", 404)
    if files[layout.SESSION_FILE][0]["session_category"] != "race":
        raise CompareError("not_a_race", "This drive isn't a race.", 409)
    if any(rows is None for rows in files.values()):
        raise CompareError(
            "data_unavailable",
            "This race was processed before the data of the other cars existed. "
            "Open the library again to add it.",
            409,
        )
    field = files[layout.FIELD_FILE]
    if not any(car["is_player"] for car in field):
        raise CompareError("not_a_race", "This race has no data about your car.", 409)
    if len(field) == 1:
        raise CompareError("not_a_race", "This race has no other cars.", 409)
    return files


def _lap_times(field: list[Row], field_laps: list[Row]) -> dict[int, list[int | None]]:
    """Each car's lap times. Index 0 is lap 1, and None is a lap that isn't known."""
    times: dict[int, list[int | None]] = {car["car_idx"]: [] for car in field}
    for row in field_laps:
        laps = times[row["car_idx"]]
        laps += [None] * (row["lap_number"] - 1 - len(laps))
        laps.append(row["lap_time_ms"])
    return times


# ---------------------------------------------------------------------------- order


def _sums(times: list[int | None]) -> list[int]:
    """Time from the start to the end of each lap, up to the first missing lap."""
    return list(accumulate(takewhile(lambda ms: ms is not None, times)))


def _positions(
    lap_ms: dict[int, list[int | None]], sums: dict[int, list[int]]
) -> dict[int, list[int]]:
    """Position at the end of each lap.

    A car that is out no longer counts. But when a car drove on after a missing lap, its
    place among the others isn't known, so from that lap on nobody gets a position.
    """
    known = min(
        (len(sums[idx]) for idx, times in lap_ms.items() if len(sums[idx]) < len(times)),
        default=max(map(len, sums.values())),
    )
    at_line = [[s[lap] for s in sums.values() if len(s) > lap] for lap in range(known)]
    return {
        idx: [1 + sum(t < own for t in at_line[lap]) for lap, own in enumerate(s[:known])]
        for idx, s in sums.items()
    }


def _line_position(positions: list[int], laps: list[Row], last: int) -> int | None:
    """The player's position after the last finished lap, or the game's own without sums."""
    if last and len(positions) == last:
        return positions[-1]
    own = next((lap["car_position"] for lap in laps if lap["lap_number"] == last), None)
    return own or None  # 0 is "not received"


def _places(
    field: list[Row],
    sums: dict[int, list[int]],
    positions: dict[int, list[int]],
    me: Row,
    line_position: int | None,
    last: int,
) -> dict[int, int | None]:
    """The game's result, or the order after the player's last lap."""
    if me["finish_position"]:
        return {car["car_idx"]: car["finish_position"] or None for car in field}
    if not last or len(positions[me["car_idx"]]) < last:
        return {car["car_idx"]: None for car in field} | {me["car_idx"]: line_position}

    def order(car: Row) -> tuple:
        own = sums[car["car_idx"]][:last]
        return (-len(own), own[-1] if own else 0, not car["is_player"])

    return {car["car_idx"]: place for place, car in enumerate(sorted(field, key=order), 1)}


def _start_rival(cars: list[Row]) -> int | None:
    """The car placed just ahead of the player, or the one behind if the player is first."""
    placed = [car for car in cars if car["place"] is not None]
    mine = next((i for i, car in enumerate(placed) if car["is_player"]), None)
    if mine is None or len(placed) < 2:
        return None
    return placed[mine - 1 if mine else 1]["car_idx"]


def _out_on_lap(car: Row, laps: int, retired: set[int]) -> int | None:
    """The lap a car was on when it stopped, or None if the game doesn't say that it stopped.

    It is the lap after its last one with a time. The lap of the "retired" event isn't
    used, because that is the player's lap at that moment.
    """
    return laps + 1 if car["car_idx"] in retired or car["result_status"] in STOPPED else None


# ---------------------------------------------------------------------------- against you


def _against(
    car: Row,
    lap_ms: dict[int, list[int | None]],
    sums: dict[int, list[int]],
    me: int,
    finished: bool,
) -> Row:
    """One car's laps against the player's."""
    idx = car["car_idx"]
    times, mine, last = lap_ms[idx], lap_ms[me], len(lap_ms[me])
    to_you = [theirs - own for theirs, own in zip(sums[idx], sums[me], strict=False)]
    both = [
        (theirs, own)
        for theirs, own in zip(times, mine, strict=False)
        if idx != me and theirs is not None and own is not None
    ]
    usual = [theirs - own for theirs, own in both if abs(theirs - own) < UNUSUAL_LAP_MS]
    return {
        "laps_behind": (
            last - len(times) if finished else _laps_behind(times, sums[idx], sums[me], last)
        ),
        "gap_ms": to_you[last - 1] if last and len(to_you) >= last else None,
        "lap_ms": times,
        "to_you_ms": to_you,
        "usual_pace_ms": round(median(usual)) if usual else None,
        "you_faster_laps": sum(own < theirs for theirs, own in both),
        "laps_compared": len(both),
    }


def _laps_behind(
    times: list[int | None], theirs: list[int], mine: list[int], last: int
) -> int | None:
    """Whole laps behind when the player ended the last lap of a part recording.

    The number of laps recorded can't tell: a car a few seconds behind also has one less,
    when the recording ends before it crosses the line.
    """
    if not last or len(mine) < last or len(theirs) < len(times):
        return None
    done = sum(end <= mine[-1] for end in theirs)
    return last - done if done >= last else last - 1 - done


# ---------------------------------------------------------------------------- your race


def _pit_laps(laps: list[Row]) -> list[int]:
    known = [lap for lap in laps if lap["tyre_visual_compound"]]  # 0 is "not received"
    return [
        after["lap_number"] - 1
        for before, after in pairwise(known)
        if after["tyre_age_laps"] < before["tyre_age_laps"]
    ]


def _tyres(stints: list[Row], laps: list[Row]) -> list[Row]:
    """The stints. One that was still running when the recording ended ends with it."""
    return [
        {
            "from_lap": stint["start_lap"],
            "to_lap": stint["end_lap"] or laps[-1]["lap_number"],
            "tyre": stint["tyre_visual_compound_name"],
        }
        for stint in stints
    ]


def _conditions(timeline: list[Row], laps: list[Row]) -> list[Row]:
    """Weather and temperatures from each lap where they changed."""
    first = laps[0]["lap_number"] if laps else 1
    by_lap = {
        max(row["lap_number"], first): {
            name: row[name] for name in ("weather", "track_temp_c", "air_temp_c")
        }
        for row in timeline
    }
    runs: list[Row] = []
    before = None
    for lap, now in by_lap.items():
        if now != before:
            runs.append({"from_lap": lap, **now})
        before = now
    return runs


# ---------------------------------------------------------------------------- events


def _penalty_type(event: Row) -> int | None:
    """The game's type of a penalty. Only the description stores it, and not for every one."""
    found = PENALTY_TYPE.search(event["description"]) if event["code"] == "PENA" else None
    return int(found[1]) if found else None


def _with_retirements(events: list[Row]) -> list[Row]:
    """The events with one "retired" event for each car that the game says retired."""
    retired = {event["vehicle_idx"] for event in events if event["code"] == "RTMT"}
    found = []
    for event in events:
        if _penalty_type(event) == RETIRED_PENALTY:
            if event["vehicle_idx"] in retired:
                continue
            retired.add(event["vehicle_idx"])
            event = {**event, "code": "RTMT"}
        found.append(event)
    return found


def _events(events: list[Row], field: list[Row], me: int) -> list[Row]:
    names = {car["car_idx"]: car["name"] for car in field} | {me: "You"}

    def name(idx: int | None) -> str:
        return "A car" if idx is None else names.get(idx, f"Car {idx}")

    found = []
    for event in events:
        if event["code"] not in EVENT_KINDS:
            continue
        who, other = event["vehicle_idx"], event["other_vehicle_idx"]
        overtake = event["code"] == "OVTK"
        if me not in (who, other):
            about_you = None
        elif not overtake:
            about_you = "other"
        else:
            about_you = "gained" if who == me else "lost"
        whom = {me: "you", None: "a car"}.get(other) or name(other)
        found.append({
            "lap_number": max(event["lap_number"], 1),
            "kind": EVENT_KINDS[event["code"]],
            "car_idx": who,
            "other_idx": other,
            "about_you": about_you,
            "text": f"{name(who)} passed {whom}" if overtake else f"{name(who)} {_did(event)}",
        })
    return found


def _did(event: Row) -> str:
    """What the car of the event did, for every kind but an overtake."""
    value = event["value"]
    if value is None or math.isnan(value):
        value = 0
    match event["code"]:
        case "FTLP":
            return "set the fastest lap" + (f", {_lap_time(value)}" if value else "")
        case "RTMT":
            return "retired"
        case "RCWN":
            return "won the race"
    # Only this cause was checked against real races (see ingest/car.py).
    cause = " for corner cutting" if event["description"].endswith("corner cutting") else ""
    if event["description"].startswith("Warning"):
        return f"got a warning{cause}"
    return f"got a {f'{value:g} s ' if value else ''}penalty{cause}"


def _lap_time(seconds: float) -> str:
    minutes, ms = divmod(round(seconds * 1000), 60_000)
    return f"{minutes}:{ms // 1000:02}.{ms % 1000:03}"
