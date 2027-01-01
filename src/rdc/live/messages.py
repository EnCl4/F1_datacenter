"""What the live page is told, from ``LiveEngine`` and ``Board`` (feature 010, design 4.3).

Times in ms, gaps in s, distances in m, temperatures in °C, pressure in psi, shares in %.
A value that the game doesn't send, or that isn't known yet, is None: never a 0 (R6.4).

Not in design 4.3, but needed by the page: ``fast.why_not`` (why the lap doesn't count),
``car.tyre_laps`` (what the game still gives the fitted tyres), ``car.faults``, and
``race.forecast_approx`` (the game says that its forecast is only approximate).
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any

from rdc.ingest.car import DAMAGE_PARTS, WHEELS
from rdc.live.board import Board
from rdc.live.engine import ERS_CAPACITY_J, REF_NONE, YELLOW, LiveEngine, yellow_ahead_m
from rdc.models import GAME_F1_23
from rdc.wire.f1_2023.enums import PRACTICE, QUALIFYING, RACE, TIME_TRIAL

KINDS = {RACE: "race", PRACTICE: "practice", QUALIFYING: "qualifying", TIME_TRIAL: "trial"}
#: Stops of any car before the time lost comes from this race (D12).
MIN_STOPS = 3
LOG_ENTRIES = 60
WEAR_PARTS = ("ice", "mguh", "mguk", "es", "ce", "tc")
FAULTS = {
    "drs": "drs_fault", "ers": "ers_fault",
    "engine_blown": "engine_blown", "engine_seized": "engine_seized",
}
#: Soft, medium, hard, then rain tyres; the numbers of the other car types come last.
TYRE_ORDER = {16: 0, 17: 1, 18: 2, 7: 3, 8: 4}

Message = dict[str, Any]


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


def drive(engine: LiveEngine, board: Board, earlier: Any = None) -> Message:
    """``earlier`` is what ``rdc.live.earlier`` found, or None."""
    s = board.session
    return {
        "uid": None if board.session_uid is None else str(board.session_uid),
        "game": GAME_F1_23,
        "kind": KINDS.get(s.session_category) if s else None,
        "track": s.track_name if s else None,
        "length_m": (s.track_length or None) if s else None,
        "laps_total": (s.total_laps or None) if s and board.is_race else None,
        "me": board.me if board.count else None,
        "cars": [
            dict(zip(("name", "number"), board.names.get(i, (None, None)), strict=True))
            for i in range(board.count)
        ],
        "shape": getattr(earlier, "shape", None) or board.shape,
        "earlier": {
            name: getattr(earlier, name, None)
            for name in ("engine_c", "engine_from", "stop_loss_s", "stop_from")
        },
    }


def fast(engine: LiveEngine, board: Board, now: float) -> Message:
    lap = engine.lap
    # In silence the last values stay: the page greys them.
    then = now if engine.last_packet_at is None else min(now, engine.last_packet_at)
    frame = engine.fast_frame(then)
    counts, why_not = board.lap_now()
    timed = None if board.is_over else lap
    return {
        "t": _round(board.t, 2),
        "lap": lap.current_lap_num or None if lap else None,
        "lap_ms": timed.current_lap_time_ms if timed else None,
        "dist": round(lap.lap_distance, 1) if lap and lap.lap_distance >= 0 else None,
        "pos": lap.car_position or None if lap else None,
        "sector": timed.sector if timed else None,
        "s1": timed.sector1_ms or None if timed else None,
        "s2": timed.sector2_ms or None if timed else None,
        "counts": counts,
        "why_not": why_not,
        "pit": lap.pit_status if lap else None,
        "gap": frame.delta_ms / 1000 if timed and frame.delta_ms is not None else None,
        "expect_ms": frame.predicted_ms if timed else None,
        "cars": [_place(board, i) for i in range(board.count)],
    }


def _place(board: Board, i: int) -> list | None:
    """x, z, gap to the driver (ahead is positive) and pit status."""
    car, place = board.cars[i], board.place(i)
    if not car.seen or place is None:
        return None
    return [round(place[0], 1), round(place[1], 1), _round(board.gap(i), 2), car.pit]


def car(engine: LiveEngine, board: Board) -> Message:
    t, st, d = engine.telemetry, engine.status, engine.damage
    fitted = board.sets.fitted_set if board.sets else None

    def share(joules: float) -> float:
        return round(100 * joules / ERS_CAPACITY_J, 1)

    return {
        "tyres": [
            {
                "c": getattr(t, f"tyre_inner_temp_{w}") if t else None,
                "psi": round(getattr(t, f"tyre_pressure_{w}"), 1) if t else None,
                "wear": round(getattr(d, f"tyre_wear_{w}"), 1) if d else None,
                "brake_c": getattr(t, f"brake_temp_{w}") if t else None,
            }
            for w in WHEELS
        ],
        "tyre": st.visual_tyre_compound or None if st else None,
        "tyre_age": st.tyres_age_laps if st else None,
        "tyre_laps": fitted.life_span if fitted and fitted.visual_tyre_compound else None,
        "battery": share(st.ers_store_energy) if st else None,
        "mode": st.ers_deploy_mode if st else None,
        "used": share(st.ers_deployed_this_lap) if st else None,
        "gained": share(st.ers_harvested_this_lap_mguk + st.ers_harvested_this_lap_mguh)
        if st else None,
        "fuel_laps": round(st.fuel_remaining_laps, 2) if st else None,
        "engine_c": t.engine_temperature if t else None,
        "limiter": bool(st.pit_limiter_status) if st else None,
        # The game also sends a damage of the tyres, but that is their wear once more.
        "damage": {
            **{part: getattr(d, "gear_box_damage" if part == "gearbox" else f"{part}_damage")
               for part in DAMAGE_PARTS},
            "brakes": max(getattr(d, f"brake_damage_{w}") for w in WHEELS),
        } if d else None,
        "faults": [name for name, field in FAULTS.items() if getattr(d, field)] if d else None,
        "wear_parts": {p: getattr(d, f"engine_{p}_wear") for p in WEAR_PARTS} if d else None,
    }


def race(engine: LiveEngine, board: Board, now: float, earlier: Any = None) -> Message:
    """With ``earlier``, the time lost in a stop falls back to the last race here (D12)."""
    s, me = board.session, board.cars[board.me]
    length = s.track_length if s else 0
    window = (s.pit_stop_window_ideal_lap, s.pit_stop_window_latest_lap) if s else (0, 0)
    return {
        "cars": [_car(board, i) for i in range(board.count)],
        "ahead": _rival(board, -1),
        "behind": _rival(board, 1),
        "loss": _loss(board, earlier),
        "safety_car": s.safety_car_status if s else None,
        "yellow_m": yellow_ahead_m(board.zones, me.metre, length) if me.seen else None,
        "yellow_parts": _yellow_parts(board.zones, length),
        "weather": s.weather if s else None,
        "forecast": [
            {"min": f.time_offset_min, "weather": f.weather, "rain_pct": f.rain_percentage}
            for f in board.forecast
        ] if s else None,
        "forecast_approx": s.forecast_accuracy != 0 if s else None,
        "air_c": s.air_temperature if s else None,
        "track_c": s.track_temperature if s else None,
        "window": list(window) if board.is_race and all(window) else None,
        "game_rejoin": s.pit_stop_rejoin_position or None if s and board.is_race else None,
        "sets": _sets(board),
        "cuts": engine.lap.corner_cutting_warnings if engine.lap else None,
        "penalty_s": engine.lap.penalties if engine.lap else None,
        "reference": _reference(engine),
    }


def _car(board: Board, i: int) -> Message | None:
    c = board.cars[i]
    if not c.seen:
        return None
    return {
        "pos": c.pos or None, "lap": c.lap or None,
        "last_ms": c.times.get(c.lap if c.lap in c.times else c.lap - 1),
        # A race doesn't make laps invalid, and the library takes all of them there.
        "best_ms": c.best_ms(only_valid=not board.is_race),
        "pace_ms": c.pace_ms(),
        "tyre": c.tyre, "age": c.age, "stops": c.stops, "penalty_s": c.penalty_s, "out": c.out,
    }


def _rival(board: Board, places: int) -> Message | None:
    i = board.next_to_me(places)
    if i is None:
        return None
    gap = board.gap(i)
    # Place and distance can disagree for a moment while two cars pass each other.
    wrong_side = gap is not None and gap * places > 0
    return {
        "car": i,
        "gap": None if gap is None or wrong_side else round(abs(gap), 2),
        "change": None if wrong_side else _round(board.change(i), 2),
        "line": [_round(value, 2) for value in board.line(i)],
    }


def _loss(board: Board, earlier: Any) -> Message:
    losses = [ms for _, _, ms in board.stop_losses_ms()]
    if len(losses) >= MIN_STOPS:
        return {"s": round(median(losses) / 1000, 1), "from": f"{len(losses)} stops in this race",
                "stops": len(losses)}
    known = getattr(earlier, "stop_loss_s", None) if board.is_race else None
    return {"s": known, "from": None if known is None else getattr(earlier, "stop_from", None),
            "stops": len(losses)}


def _yellow_parts(zones: tuple[tuple[float, int], ...], length: int) -> list[list[int]] | None:
    """From and to, in metres of the lap. Neighbours are one part; none crosses the line."""
    if not zones or not length:
        return None
    ends = [start for start, _ in zones[1:]] + [1.0]
    parts = [(start, end) for (start, flag), end in zip(zones, ends, strict=True) if flag == YELLOW]
    if zones[-1][1] == YELLOW and zones[0][0] > 0:
        parts.insert(0, (0.0, zones[0][0]))  # the last zone goes on after the line
    joined: list[list[float]] = []
    for start, end in parts:
        if joined and joined[-1][1] == start:
            joined[-1][1] = end
        else:
            joined.append([start, end])
    return [[round(start * length), round(end * length)] for start, end in joined]


def _sets(board: Board) -> list[Message] | None:
    """The sets that can still be fitted. Equal ones are one entry with a count."""
    if not board.is_race or board.sets is None:
        return None
    alike = defaultdict(list)
    for s in board.sets.sets:
        if s.is_available and not s.is_fitted and s.visual_tyre_compound:
            alike[s.visual_tyre_compound, s.wear, s.life_span].append(s)
    order = sorted(alike, key=lambda k: (TYRE_ORDER.get(k[0], len(TYRE_ORDER)), k))
    return [
        {
            "key": f"{type_}|{wear}|{laps}", "type": type_, "wear": wear, "laps": laps,
            # The game's number is the time that is added to a lap.
            "faster_s": round(-alike[type_, wear, laps][0].lap_delta_time_ms / 1000, 2),
            "count": len(alike[type_, wear, laps]),
        }
        for type_, wear, laps in order
    ]


def _reference(engine: LiveEngine) -> Message | None:
    ref = engine.reference
    if ref is None or ref.kind == REF_NONE:
        return None
    return {"lap_ms": ref.lap_time_ms, "from": ref.label or None,
            "differs": list(getattr(ref, "differs", None) or ())}


def laps(board: Board) -> list[Message]:
    """The driver's finished laps, oldest first."""
    stops = {visit.lap for visit in board.cars[board.me].visits if visit.new_tyre}
    found = []
    for lap in board.laps():
        # A lap from before the first packet is only in the game's list, which doesn't say
        # whether it had a stop. So it may be known that it doesn't count, not that it does.
        seen = board.was_seen(lap.lap_number)
        judged = seen or not lap.counts
        wear = [getattr(lap, f"tyre_wear_{w}") for w in WHEELS]
        found.append({
            "lap": lap.lap_number, "ms": lap.lap_time_ms,
            "s1": lap.sector1_ms, "s2": lap.sector2_ms, "s3": lap.sector3_ms,
            "counts": lap.counts if judged else None,
            "why_not": lap.exclusion_reason,
            "tyre": lap.tyre_visual_compound or None,
            "age": lap.tyre_age_laps if lap.tyre_visual_compound else None,
            "wear": None if None in wear else [round(w, 1) for w in wear],
            "pos": lap.car_position or None,
            "stop": lap.lap_number in stops if seen else None,
        })
    return found


def log(board: Board) -> list[Message]:
    """The newest things that happened, newest first."""
    return [
        {"t": round(e.t, 1), "kind": e.kind, "a": e.a, "b": e.b, "value": e.value}
        for e in reversed(board.events[-LOG_ENTRIES:])
    ]
