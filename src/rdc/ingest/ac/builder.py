"""Turns a drive in Assetto Corsa into the same tables as one in F1 23 (feature 012, D14, 5.4).

What the game or the car doesn't give is left empty, never 0 (R5.6). Three things are given but
not stored, because nobody knows yet what the numbers mean: DRS and ERS, as no car with them was
measured, and the wind, whose unit isn't proven.
"""

from __future__ import annotations

import re
from itertools import pairwise

import numpy as np

from rdc.ingest import INGEST_VERSIONS
from rdc.ingest.ac.assists import assists_summary
from rdc.ingest.ac.drive import AcDrive, DrivenLap, Mean
from rdc.ingest.ac.names import car_name, car_number, track_name, track_number
from rdc.ingest.ac.sessions import session_category, session_name
from rdc.ingest.car import WHEELS
from rdc.ingest.laps import stint_for_lap
from rdc.ingest.traces import merge
from rdc.ingest.validity import best_lap, evaluate_ac
from rdc.models import GAME_ASSETTO_CORSA, IngestResult, Lap, Session, Stint
from rdc.store import layout
from rdc.store.schema import (
    EVENT_SCHEMA,
    EXCURSION_SCHEMA,
    FIELD_LAPS_SCHEMA,
    FIELD_SCHEMA,
    LAP_CAR_SCHEMA,
    TIMELINE_SCHEMA,
    TYRE_SET_SCHEMA,
)
from rdc.wire.ac.settings import (
    ASSISTS_INI,
    RACE_INI,
    UI_CAR,
    UI_TRACK,
    RaceSettings,
    parse_assists,
    parse_race,
)

#: Seen in the box, in the lane, or neither: the numbers of F1 23.
PIT_NONE, PIT_LANE, PIT_BOX = 0, 1, 2

Row = dict[str, object]


def build(drive: AcDrive, recording_id: str) -> IngestResult:
    """The rows of a drive that has the static area and at least one lap."""
    uid = str(drive.session_uid)
    category = session_category(drive.first.session)
    race = _race_settings(drive)
    stints = build_stints(drive, uid)
    laps = [_lap(drive, lap, uid, stints, category) for lap in _in_order(drive)]
    session = _session(drive, uid, recording_id, laps, race)
    traces = ((lap.number, _simulated(lap.trace, drive)) for lap in _in_order(drive) if lap.trace)
    return IngestResult(
        session=session,
        stints=stints,
        laps=laps,
        traces=merge(uid, traces),
        tables={
            layout.LAP_CAR_FILE: (lap_car_rows(drive, uid), LAP_CAR_SCHEMA),
            layout.EXCURSIONS_FILE: (excursion_rows(drive, uid), EXCURSION_SCHEMA),
            layout.TIMELINE_FILE: (timeline_rows(drive, uid, race), TIMELINE_SCHEMA),
            # The game shows nothing of the other cars, and no events or tyre sets.
            layout.FIELD_FILE: ([], FIELD_SCHEMA),
            layout.FIELD_LAPS_FILE: ([], FIELD_LAPS_SCHEMA),
            layout.EVENTS_FILE: ([], EVENT_SCHEMA),
            layout.TYRE_SETS_FILE: ([], TYRE_SET_SCHEMA),
        },
    )


def rows_now(drive: AcDrive, lap: DrivenLap) -> tuple[Session, Lap]:
    """The drive and one of its laps as the library would keep them if it ended now, for the live
    engine (feature 013, D1). Without the stint, and without what the other laps decide."""
    uid = str(drive.session_uid)
    session = _session(drive, uid, "", [], _race_settings(drive))
    return session, _lap(drive, lap, uid, [], session.session_category)


def _in_order(drive: AcDrive) -> list[DrivenLap]:
    return [drive.laps[number] for number in sorted(drive.laps)]


# ---------------------------------------------------------------------------- session


def _race_settings(drive: AcDrive) -> RaceSettings | None:
    """``race.ini``, unless it speaks of another car or circuit: then it isn't of this drive."""
    race = parse_race(drive.files.get(RACE_INI, b""))
    if race is None:
        return None
    here = drive.static.text("track"), drive.static.text("car_model")
    return race if (race.track, race.car) == here else None


def _weather(race: RaceSettings | None) -> str | None:
    """``4_mid_clear`` -> "mid clear": the number only sorts the game's folders."""
    if race is None or race.weather is None:
        return None
    return re.sub(r"^\d+_", "", race.weather).replace("_", " ").strip() or None


def _ai_level(race: RaceSettings | None) -> int | None:
    """The file has a level also when the driver is alone. Online, the others are people."""
    if race is None or race.ai_level is None or race.online or (race.cars or 0) <= 1:
        return None
    return round(race.ai_level)


def _session(
    drive: AcDrive, uid: str, recording_id: str, laps: list[Lap], race: RaceSettings | None
) -> Session:
    static, first = drive.static, drive.first
    track, track_layout = static.text("track"), static.text("track_configuration")
    car = static.text("car_model")
    at_start = drive.conditions[0] if drive.conditions else None
    assists = parse_assists(drive.files.get(ASSISTS_INI, b""))
    best_ms, best_number = best_lap(laps)
    natural = drive.ended_naturally
    return Session(
        session_uid=uid,
        recording_id=recording_id,
        started_at=drive.captured_at.isoformat(),
        ended_at=drive.ended_at().isoformat(),
        duration_s=round(max(0.0, drive.driven_s), 3),
        track_id=track_number(track, track_layout),
        track_name=track_name(drive.files.get(UI_TRACK, b""), track, track_layout),
        track_length_m=drive.track_length_m or None,
        session_type=first.session,
        session_type_name=session_name(first.session),
        session_category=session_category(first.session),
        total_laps=first.number_of_laps or None,
        weather=None,
        weather_name=_weather(race),
        air_temp_c=round(at_start.air) if at_start else None,
        track_temp_c=round(at_start.road) if at_start else None,
        ai_difficulty=_ai_level(race),
        formula=car_number(car),
        game_mode=None,
        rule_set=None,
        network_game=None if race is None or race.online is None else bool(race.online),
        player_car_index=None,
        ended_naturally=natural,
        end_reason="session_end" if natural else "abandoned",
        started_late=drive.started_late,
        num_laps=len(laps),
        num_counting_laps=sum(1 for lap in laps if lap.counts),
        best_lap_ms=best_ms,
        best_lap_number=best_number,
        loss_pct=round(drive.loss_pct, 4),
        ingest_version=INGEST_VERSIONS[GAME_ASSETTO_CORSA],
        # The numbers of F1 23. Those of this game mean something else: see `assists_summary`.
        assist_steering=None,
        assist_braking=None,
        assist_gearbox=None,
        assist_pit=None,
        assist_pit_release=None,
        assist_ers=None,
        assist_drs=None,
        assist_racing_line=None,
        assist_racing_line_type=None,
        assist_traction_control=None,
        assist_anti_lock_brakes=None,
        assists_summary=assists_summary(assists) if assists else None,
        game=GAME_ASSETTO_CORSA,
        car_name=car_name(drive.files.get(UI_CAR, b""), car),
        track_layout=track_layout or None,
        grip=first.surface_grip,
        wind_kmh=None,
        assists_known=assists is not None,
        start_position=drive.start_position,
    )


# ---------------------------------------------------------------------------- laps


def _tyre_age(drive: AcDrive, lap: DrivenLap) -> int | None:
    """Not known without tyre wear: a change of tyres can't be seen then."""
    return lap.tyre_age if drive.static.aid_tyre_rate > 0 else None


def build_stints(drive: AcDrive, uid: str) -> list[Stint]:
    """A stint begins after a tyre change, and nowhere else. As for F1 23, the lap with the
    change is the last one of the old stint.

    If a race ends on that lap, no lap follows, but the tyres after the stop are still wanted
    (feature 013, R1.5). Their stint then has 0 laps and no end.
    """
    laps = [lap for lap in _in_order(drive) if lap.has_car]
    starts = laps[:1]
    for before, lap in pairwise(laps):
        if before.tyre_change or lap.new_tyres:
            starts.append(lap)

    stints = []
    for index, start in enumerate(starts):
        is_last = index == len(starts) - 1
        end = max(drive.laps) if is_last else starts[index + 1].number - 1
        stints.append(
            Stint(
                session_uid=uid,
                stint_index=index,
                start_lap=start.number,
                end_lap=end if not is_last or drive.ended_naturally else None,
                tyre_actual_compound=None,
                tyre_actual_compound_name=start.compound,
                tyre_visual_compound=None,
                tyre_visual_compound_name=start.compound,
                tyre_age_start_laps=_tyre_age(drive, start),
                num_laps=end - start.number + 1,
            )
        )
    if drive.is_race and laps and laps[-1].tyre_change:
        stints[-1].end_lap = max(drive.laps)
        stints.append(
            Stint(
                session_uid=uid,
                stint_index=len(stints),
                start_lap=max(drive.laps) + 1,
                end_lap=None,
                tyre_actual_compound=None,
                tyre_actual_compound_name=drive.compound,
                tyre_visual_compound=None,
                tyre_visual_compound_name=drive.compound,
                # The lap of the change counts, as in every other stint.
                tyre_age_start_laps=1 if drive.static.aid_tyre_rate > 0 else None,
                num_laps=0,
            )
        )
    return stints


def _lap(drive: AcDrive, lap: DrivenLap, uid: str, stints: list[Stint], category: str) -> Lap:
    count = max(0, drive.static.sector_count)
    sectors = [lap.sectors.get(index) for index in range(count)]
    # Up to the first one that isn't known, so that a place in the list always means the same.
    starts = []
    while (sector := len(starts) + 1) in lap.sector_starts:
        starts.append(lap.sector_starts[sector])
    seen = lap.clock_ms > 0 or lap.has_car
    counts, reason = evaluate_ac(
        session_category=category,
        lap_number=lap.number,
        lap_time_ms=lap.time_ms,
        recorded=lap.recorded,
        in_pit=lap.pit_box or lap.pit_lane,
        off_track_ms=lap.off_track_ms,
    )
    pit_status = PIT_BOX if lap.pit_box else PIT_LANE if lap.pit_lane else PIT_NONE
    # What the car had at the line is only known if the copies reach it.
    start = lap.wear_start if lap.has_car and lap.from_start else [None] * 4
    end = lap.wear_end if lap.has_car and _end_known(lap) else [None] * 4
    return Lap(
        session_uid=uid,
        lap_number=lap.number,
        stint_index=stint_for_lap(stints, lap.number),
        lap_time_ms=lap.time_ms,
        **{f"sector{i + 1}_ms": sectors[i] if i < count else None for i in range(3)},
        # The game's own word on a lap, which this game doesn't give.
        valid=None,
        sector1_valid=None,
        sector2_valid=None,
        sector3_valid=None,
        counts=counts,
        exclusion_reason=reason,
        is_in_lap=None,
        is_out_lap=None,
        pit_status=pit_status if seen else None,
        num_pit_stops=lap.pit_stops if seen else None,
        under_safety_car=None,
        tyre_actual_compound=None,
        tyre_actual_compound_name=lap.compound,
        tyre_visual_compound=None,
        tyre_visual_compound_name=lap.compound,
        tyre_age_laps=_tyre_age(drive, lap),
        fuel_in_tank_start=lap.fuel_start if lap.from_start else None,
        fuel_remaining_laps=None,
        **{f"tyre_wear_{w}": value for w, value in zip(WHEELS, end, strict=True)},
        car_position=lap.position,
        penalties_s=None,
        corner_cutting_warnings=None,
        sector_sum_mismatch=bool(
            lap.time_ms and count and None not in sectors and sum(sectors) != lap.time_ms
        ),
        history_mismatch=False,
        sector2_start_m=starts[0] if starts else None,
        sector3_start_m=starts[1] if len(starts) > 1 else None,
        off_track_ms=lap.off_track_ms if seen else None,
        sectors_ms=sectors if count else None,
        sectors_start_m=starts if seen else None,
        grip=lap.grip,
        **{f"tyre_wear_start_{w}": value for w, value in zip(WHEELS, start, strict=True)},
        pit_box_ms=lap.pit_box_ms,
    )


def _end_known(lap: DrivenLap) -> bool:
    """A lap that wasn't finished ends with the last copy."""
    return lap.to_end or lap.time_ms is None


# ---------------------------------------------------------------------------- the car


def _simulated(trace: dict[str, np.ndarray], drive: AcDrive) -> dict[str, np.ndarray]:
    """The trace without the values that never moved during the drive."""
    names = {
        "surface": "tyre_surface",
        "inner": "tyre_inner",
        "surface_in": "tyre_surface_in",
        "surface_out": "tyre_surface_out",
        "brake": "brake",
        "pressure": "pressure",
    }
    empty = {
        f"{column}_{w}" for name, column in names.items() if name not in drive.moves for w in WHEELS
    }
    return {
        name: np.full(values.shape, np.nan) if name in empty else values
        for name, values in trace.items()
    }


def lap_car_rows(drive: AcDrive, uid: str) -> list[Row]:
    """One row for each lap with a car in it. The fuel is in litres, also where a column says kg."""
    rows: list[Row] = []
    before: DrivenLap | None = None
    for lap in _in_order(drive):
        if not lap.has_car:
            continue
        row: Row = {"session_uid": uid, "lap_number": lap.number}
        for name, column in (
            ("surface", "tyre_surface"),
            ("inner", "tyre_inner"),
            ("brake", "brake"),
            ("surface_in", "tyre_surface_in"),
            ("surface_out", "tyre_surface_out"),
        ):
            for wheel, mean in zip(WHEELS, _values(drive, lap, name), strict=True):
                row[f"{column}_avg_{wheel}"] = mean.total / mean.count if mean else None
                row[f"{column}_max_{wheel}"] = mean.highest if mean else None
        for wheel, mean in zip(WHEELS, _values(drive, lap, "pressure"), strict=True):
            row[f"pressure_avg_{wheel}"] = mean.total / mean.count if mean else None
        row["tyre_change_in_lap"] = lap.tyre_change

        start = lap.fuel_start if lap.from_start else None
        end = lap.fuel_end if _end_known(lap) else None
        row["fuel_start_kg"], row["fuel_end_kg"] = start, end
        # Not their difference: the tank can be filled during the lap.
        row["fuel_used_kg"] = None if start is None or end is None else lap.fuel_used
        row["brake_bias"] = ",".join(f"{bias:g}" for bias in sorted(lap.brake_bias))
        row["settings_changed"] = len(lap.brake_bias) > 1 or (
            before is not None and lap.brake_bias != before.brake_bias
        )
        row["car_damage"] = lap.damage
        row["damage_increased"] = lap.damaged
        row["excursions"] = len(lap.off_track)
        row["excursion_m"] = sum(place.end_m - place.start_m for place in lap.off_track)
        row["position_at_line"] = lap.position
        rows.append(row)
        before = lap
    return rows


def _values(drive: AcDrive, lap: DrivenLap, name: str) -> list[Mean | None]:
    if name not in drive.moves:
        return [None] * len(WHEELS)
    return [mean if mean.count else None for mean in lap.values[name]]


def excursion_rows(drive: AcDrive, uid: str) -> list[Row]:
    """Only with all four wheels off the track: the game doesn't say on what they are."""
    return [
        {
            "session_uid": uid,
            "lap_number": lap.number,
            "start_m": place.start_m,
            "length_m": place.end_m - place.start_m,
            "wheels": ",".join(WHEELS),
            "surface": None,
            "session_time_s": place.driven_s,
        }
        for lap in _in_order(drive)
        for place in lap.off_track
    ]


def timeline_rows(drive: AcDrive, uid: str, race: RaceSettings | None) -> list[Row]:
    return [
        {
            "session_uid": uid,
            "session_time_s": round(row.driven_s, 1),
            "lap_number": row.lap_number,
            "weather": _weather(race),
            "track_temp_c": round(row.road),
            "air_temp_c": round(row.air),
        }
        for row in drive.conditions
    ]
