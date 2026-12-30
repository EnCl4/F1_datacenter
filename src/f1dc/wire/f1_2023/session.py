"""T015 -- PacketSessionData, 644 bytes.

Carries the comparability context that constitution principle VI makes mandatory:
circuit, session type, weather, temperatures, difficulty and -- critically -- the
assist configuration. Assists change achievable lap times outright, so a progression
chart that ignores them will show a "breakthrough" that was really a settings change.

Marshal zones and weather forecast samples are decoded separately, by
``decode_marshal_zones`` for the live wheel (feature 004) and ``decode_forecast`` for the live
page (feature 010), so ``SessionData`` -- and everything ingest stores from it -- is unchanged.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from f1dc.wire.base import ScalarCodec
from f1dc.wire.f1_2023 import enums
from f1dc.wire.registry import register


@dataclass(frozen=True, slots=True)
class SessionData:
    weather: int
    track_temperature: int
    air_temperature: int
    total_laps: int
    track_length: int
    session_type: int
    track_id: int
    formula: int
    session_time_left: int
    session_duration: int
    pit_speed_limit: int
    game_paused: int
    is_spectating: int
    spectator_car_index: int
    sli_pro_native_support: int
    num_marshal_zones: int
    safety_car_status: int
    network_game: int
    num_weather_forecast_samples: int
    forecast_accuracy: int
    ai_difficulty: int
    season_link_identifier: int
    weekend_link_identifier: int
    session_link_identifier: int
    pit_stop_window_ideal_lap: int
    pit_stop_window_latest_lap: int
    pit_stop_rejoin_position: int
    steering_assist: int
    braking_assist: int
    gearbox_assist: int
    pit_assist: int
    pit_release_assist: int
    ers_assist: int
    drs_assist: int
    dynamic_racing_line: int
    dynamic_racing_line_type: int
    game_mode: int
    rule_set: int
    time_of_day: int
    session_length: int
    speed_units_lead_player: int
    temperature_units_lead_player: int
    speed_units_secondary_player: int
    temperature_units_secondary_player: int
    num_safety_car_periods: int
    num_virtual_safety_car_periods: int
    num_red_flag_periods: int

    @property
    def track_name(self) -> str:
        return enums.track_name(self.track_id)

    @property
    def session_type_name(self) -> str:
        return enums.session_type_name(self.session_type)

    @property
    def session_category(self) -> str:
        """Drives the lap-validity branch (FR-012)."""
        return enums.session_category(self.session_type)

    @property
    def weather_name(self) -> str:
        return enums.weather_name(self.weather)

    @property
    def assists(self) -> dict[str, int]:
        return {
            "steering": self.steering_assist,
            "braking": self.braking_assist,
            "gearbox": self.gearbox_assist,
            "pit": self.pit_assist,
            "pit_release": self.pit_release_assist,
            "ers": self.ers_assist,
            "drs": self.drs_assist,
            "racing_line": self.dynamic_racing_line,
            "racing_line_type": self.dynamic_racing_line_type,
        }

    @property
    def assists_summary(self) -> str:
        """Short human label for the library list."""
        on = [k for k, v in self.assists.items() if k != "racing_line_type" and v]
        # gearbox: 1 = manual, so it is only an assist when above 1
        if self.gearbox_assist <= 1 and "gearbox" in on:
            on.remove("gearbox")
        gearbox = "manual gearbox" if self.gearbox_assist <= 1 else "auto gearbox"
        return f"{'no assists' if not on else ', '.join(sorted(on))}, {gearbox}"


@register
class SessionCodec(ScalarCodec):
    packet_id = 1
    wire_size = 644
    name = "Session"

    BODY = struct.Struct(
        "<"
        "BbbBHBbBHHBBBBBB"  # weather .. numMarshalZones               (19 bytes)
        "105x"  # 21 marshal zones x 5 bytes -- not needed here
        "BBB"  # safetyCarStatus, networkGame, numWeatherForecastSamples
        "448x"  # 56 forecast samples x 8 bytes -- not needed here
        "BB"  # forecastAccuracy, aiDifficulty
        "III"  # season / weekend / session link identifiers
        "BBB"  # pit stop window ideal, latest, rejoin position
        "BBBBBBBBB"  # the nine assist settings
        "BB"  # gameMode, ruleSet
        "I"  # timeOfDay
        "BBBBBBBB"  # sessionLength .. numRedFlagPeriods
    )

    @classmethod
    def decode(cls, buf: bytes | memoryview) -> SessionData:
        return SessionData(*cls.unpack_body(buf))


#: Marshal zones follow the 19 scalar bytes after the header: up to 21 x (float zoneStart,
#: int8 zoneFlag). zoneStart is a fraction of the lap (0..1); a zone runs to the next
#: zone's start. Flags: -1 invalid/unknown, 0 none, 1 green, 2 blue, 3 yellow.
#: Checked against real recordings (2026-12-11): when the game shows the player a yellow
#: flag, the zone at the player's position is yellow 62-99% of the time; the rest is the
#: Session packet's 2 Hz update rate lagging the 60-120 Hz car flag.
MARSHAL_ZONES_OFFSET = 29 + 19
MAX_MARSHAL_ZONES = 21
_ZONE = struct.Struct("<fb")


def decode_marshal_zones(buf: bytes | memoryview) -> tuple[tuple[float, int], ...]:
    """(zone start as a fraction of the lap, flag) for each zone, in lap order."""
    count = min(buf[MARSHAL_ZONES_OFFSET - 1], MAX_MARSHAL_ZONES)
    return tuple(
        _ZONE.unpack_from(buf, MARSHAL_ZONES_OFFSET + _ZONE.size * i) for i in range(count)
    )


#: Forecast samples follow the safety car, network and sample-count bytes: up to 56 x (session
#: type, minutes from now, weather, track temperature and its change, air temperature and its
#: change, chance of rain in %). After the samples of this session come those of the weekend's
#: other sessions. Checked against two real races in which rain began (2026-12-28): the weather
#: was right to the minute 5, 10, 15 and 30 minutes ahead, its percentage was not (32 to 35 %).
FORECAST_OFFSET = MARSHAL_ZONES_OFFSET + MAX_MARSHAL_ZONES * _ZONE.size + 3
MAX_FORECAST_SAMPLES = 56
_FORECAST = struct.Struct("<BBBbbbbB")


@dataclass(frozen=True, slots=True)
class ForecastSample:
    session_type: int
    time_offset_min: int
    weather: int
    track_temperature: int
    track_temperature_change: int
    air_temperature: int
    air_temperature_change: int
    rain_percentage: int


def decode_forecast(buf: bytes | memoryview) -> tuple[ForecastSample, ...]:
    """The forecast of the session being driven, soonest first."""
    count = min(buf[FORECAST_OFFSET - 1], MAX_FORECAST_SAMPLES)
    now = SessionCodec.decode(buf).session_type
    samples = (
        ForecastSample(*_FORECAST.unpack_from(buf, FORECAST_OFFSET + _FORECAST.size * i))
        for i in range(count)
    )
    return tuple(sample for sample in samples if sample.session_type == now)
