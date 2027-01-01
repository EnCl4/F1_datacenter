"""What the live page is told of a drive in Assetto Corsa (feature 013, design 4.3).

Times in ms, those of a stop in s, distances in m, temperatures in °C, pressure in psi, fuel in
litres and laps, shares (wear, brake, brake balance, grip) in %. Four tyres are always front left,
front right, rear left, rear right. ``None`` is "not available", never a 0.

Not in design 4.3, but needed by the page: ``drive.shape_closed`` (whether the map's ends belong
together), ``fast.paused``, ``fast.sector`` and the list ``car.tyres`` around the four tyres. What
``coach`` has more is in ``rdc.live.ac.coach``.
``fast.pos`` and ``race.place`` are the same place: only a race has one.

After the finish of a race there is no lap, so its values are ``None``. Those of the car go on.
"""

from __future__ import annotations

import math
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from rdc.games.ac_files import is_closed
from rdc.ingest.ac.builder import rows_now
from rdc.ingest.ac.names import car_name
from rdc.ingest.ac.sessions import SESSION_RACE, session_category
from rdc.ingest.car import WHEELS
from rdc.live.ac.coach import Corner, names
from rdc.live.ac.engine import AcEngine
from rdc.models import GAME_ASSETTO_CORSA
from rdc.wire.ac.graphics import STATUS_PAUSE
from rdc.wire.ac.settings import UI_CAR
from rdc.wire.f1_2023.enums import PRACTICE, QUALIFYING, RACE

if TYPE_CHECKING:
    from rdc.live.ac.drive import AcShown

KINDS = {RACE: "race", PRACTICE: "practice", QUALIFYING: "qualifying"}
NO_ADDON = "missing"
"""Until step C there is none."""

Message = dict[str, Any]


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None or not math.isfinite(value) else round(value, digits)


# ---------------------------------------------------------------------------- drive


def about(shown: AcShown) -> tuple:
    """Changes whenever ``drive`` says something else."""
    graphics, drive = shown.engine.copy.graphics, shown.engine.drive
    return (
        graphics.session, graphics.number_of_laps, shown.engine.session, drive.static is not None,
        len(drive.files), shown.files is not None, shown.engine.driven_line is not None,
    )


def drive(shown: AcShown) -> Message:
    engine, static, files = shown.engine, shown.engine.drive.static, shown.files
    graphics, length = engine.copy.graphics, engine.drive.track_length_m
    shape, shape_from = None, None
    if files is not None:  # or a shape of a lap would flash up before the game's own
        if files.line is not None:
            shape = [[round(x, 1), round(z, 1)] for x, z in files.line]
            shape_from = "game"
        elif (shape := shown.lap_shape) is not None:
            shape_from = "lap"
    model = static.text("car_model") if static else ""
    return {
        "uid": str(shown.uid),
        "game": GAME_ASSETTO_CORSA,
        "kind": KINDS.get(session_category(graphics.session)),
        "track": engine.session.track_name if engine.session else None,
        "car": car_name(engine.drive.files.get(UI_CAR, b""), model) or None,
        "length_m": length or None,
        "laps_total": _laps_total(engine),
        "shape": shape,
        "shape_from": shape_from,
        "shape_closed": None if shape is None else is_closed(shape),
        "corners": None if files is None or not files.sections or not length else [
            {"name": s.name, "from_m": round(s.start * length), "to_m": round(s.end * length)}
            for s in files.sections
        ],
        "addon": NO_ADDON,
    }


def _is_race(engine: AcEngine) -> bool:
    return engine.copy.graphics.session == SESSION_RACE


def _laps_total(engine: AcEngine) -> int | None:
    laps = engine.copy.graphics.number_of_laps
    return laps if _is_race(engine) and laps > 0 else None


# ---------------------------------------------------------------------------- what is now


def fast(shown: AcShown) -> Message:
    engine, drive = shown.engine, shown.engine.drive
    graphics, car = engine.copy.graphics, engine.car_now
    # In silence the last values stay: the page greys them.
    frame = engine.fast_frame(engine.heard_at)
    lap = engine.current_lap
    counts, why_not = engine.lap_now() if lap else (None, None)
    x, _, z = graphics.car_coordinates
    return {
        "t": _time(engine),
        "lap": lap.number if lap else None,
        "lap_ms": frame.lap_time_ms,
        "dist": None if frame.lap_distance_m is None else _round(drive.distance),
        "x": _round(x) if car else None,
        "z": _round(z) if car else None,
        "delta_ms": frame.delta_ms,
        "expect_ms": frame.predicted_ms,
        "counts": counts,
        "why_not": why_not,
        "pit": 2 if graphics.is_in_pit else 1 if graphics.is_in_pit_lane else 0,
        "sector": frame.sector,
        "sectors": [lap.sectors.get(i) for i in range(max(0, drive.static.sector_count))]
        if lap else None,
        "brake": _round(100 * car.brake, 0) if car else None,
        "pos": place(engine),
        "paused": graphics.status == STATUS_PAUSE,
    }


def _time(engine: AcEngine) -> float | None:
    """Seconds of driving. ``AcDrive`` stops at the finish of a race, and the game goes on."""
    drive, left = engine.drive, engine.copy.graphics.session_time_left
    if drive.first is None:
        return None
    return _round(drive.driven_s + _finite((drive.time_left_ms - left) / 1000), 2)


def _finite(value: float) -> float:
    return value if math.isfinite(value) else 0.0


def place(engine: AcEngine) -> int | None:
    """The one of the game, which changes at the line (decision 7). After the finish it's the one
    of the finish, as in the library."""
    if not _is_race(engine):
        return None
    drive = engine.drive
    if drive.finished and (last := drive.laps.get(drive.laps_done)) is not None:
        return last.position
    return engine.copy.graphics.position or None


def car(shown: AcShown) -> Message:
    engine = shown.engine
    graphics, values, fuel = engine.copy.graphics, engine.car_now, engine.fuel()
    lap = engine.current_lap
    return {
        "tyres": None if values is None else [
            {
                "in_c": _round(values.tyre_temp_inner[i]),
                "mid_c": _round(values.tyre_temp_middle[i]),
                "out_c": _round(values.tyre_temp_outer[i]),
                "core_c": _round(values.tyre_core_temp[i]),
                "psi": _round(values.tyre_pressure[i]),
                "wear": _round(100 - values.tyre_wear[i]),
            }
            for i in range(len(WHEELS))
        ],
        "tyre": graphics.text("tyre_compound").strip() or None,
        "tyre_age": engine.drive.tyre_age if lap else None,
        "fuel_l": _round(fuel.litres, 2),
        "fuel_laps": _round(fuel.laps, 2),
        "fuel_spare": _round(fuel.spare, 2),
        "fuel_off": fuel.off,
        "bias": _round(100 * values.brake_bias) if values else None,
        # The game doesn't name them, and neither does the library (feature 012, C11).
        "damage": [_round(value, 2) for value in values.car_damage] if values else None,
        "air_c": _round(values.air_temp) if values else None,
        "track_c": _round(values.road_temp) if values else None,
        "grip": _round(100 * graphics.surface_grip),
    }


def race(shown: AcShown) -> Message:
    engine, ref = shown.engine, shown.engine.reference
    return {
        "place": place(engine),
        "place_at": "line" if _is_race(engine) else None,
        "start_place": engine.drive.start_position,
        "finished": engine.drive.finished,
        "reference": None if ref is None else {
            "ms": ref.lap_time_ms, "from": ref.label or None, "sectors": ref.sectors_ms,
            "differs": list(ref.differs),
        },
    }


# ---------------------------------------------------------------------------- laps


def laps_state(shown: AcShown) -> tuple:
    """Changes whenever ``laps`` says something else. A stop that began on a lap can end on the
    next one."""
    drive = shown.engine.drive
    done = drive.laps_done
    last = (drive.laps.get(number) for number in (done - 1, done))
    return done, len(drive.laps), drive.finished, *(lap and lap.pit_box_ms for lap in last)


def laps(shown: AcShown) -> list[Message]:
    """The finished ones, oldest first, as the library will have them. Also one that was left
    because its end wasn't recorded."""
    drive = shown.engine.drive
    if drive.static is None:
        return []
    found = []
    for number in sorted(drive.laps):
        if (lap := drive.laps[number]) is drive.current:
            continue
        _, row = rows_now(drive, lap)
        found.append({
            "lap": row.lap_number,
            "ms": row.lap_time_ms,
            "sectors": row.sectors_ms,
            "counts": row.counts,
            "why_not": row.exclusion_reason,
            "tyre": row.tyre_visual_compound_name,
            "age": row.tyre_age_laps,
            "pos": row.car_position if drive.is_race else None,
            "stop_s": None if row.pit_box_ms is None else _round(row.pit_box_ms / 1000),
        })
    return found


# ---------------------------------------------------------------------------- the coach


def coach_state(shown: AcShown) -> tuple:
    """Changes whenever ``coach`` says something else. The names come with the game's files."""
    return shown.coach.changes, shown.files is not None


def coach(shown: AcShown) -> Message | None:
    """About the last full lap. None as long as there is none."""
    said, files = shown.coach.said, shown.files
    if said is None:
        return None
    sections, length = files.sections if files else (), shown.engine.drive.track_length_m
    named = names(said.zones, sections, length)

    def corner(of: Corner) -> Message:
        return asdict(of) | {"name": named.get(of.zone)}

    return asdict(said) | {
        "zones": None if said.why_none else len(said.zones),
        "lost": [corner(of) for of in said.lost],
        "best": said.best and corner(said.best),
    }
