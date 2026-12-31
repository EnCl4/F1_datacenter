"""The graphics area, 304 bytes: the session and the lap. Changes about 160 times per second.

The game doesn't change all fields at once. Measured at the finish line: ``last_time_ms``
is there one change (about 6 ms) before ``completed_laps`` goes up, and only then does
``last_sector_time_ms`` hold the last sector. At a restart ``completed_laps`` falls first,
and the old lap times disappear about 40 ms later.
"""

from __future__ import annotations

from rdc.wire.ac.area import Area, Float, Int, Vector, text_type

STATUS_OFF = 0
STATUS_REPLAY = 1
STATUS_LIVE = 2
STATUS_PAUSE = 3

#: The only session type that was measured. The others get their names with their first
#: checked recording (R2.8).
SESSION_PRACTICE = 0


class Graphics(Area):
    _fields_ = (
        ("packet_id", Int),
        ("status", Int),
        ("session", Int),
        ("current_time", text_type(15)),
        ("last_time", text_type(15)),
        ("best_time", text_type(15)),
        ("split", text_type(15)),
        ("completed_laps", Int),
        ("position", Int),
        ("current_time_ms", Int),
        ("last_time_ms", Int),  # 0 until a lap is finished
        ("best_time_ms", Int),
        ("session_time_left", Float),  # ms; falls below 0 in a practice without a limit
        ("distance_traveled", Float),  # m; not set back to 0 at a restart
        ("is_in_pit", Int),  # in the pit box
        ("current_sector", Int),  # from 0
        ("last_sector_time_ms", Int),
        ("number_of_laps", Int),
        ("tyre_compound", text_type(33)),
        ("replay_time_multiplier", Float),
        ("normalized_position", Float),  # 0..1 around the circuit
        ("car_coordinates", Vector),
        ("penalty_time", Float),
        ("flag", Int),
        ("ideal_line_on", Int),
        ("is_in_pit_lane", Int),
        ("surface_grip", Float),
        ("mandatory_pit_done", Int),
        ("wind_speed", Float),
        ("wind_direction", Float),
        ("time_limit_session_left", Int),  # -1 all the time
        ("is_esc_menu_visible", Int),
    )
