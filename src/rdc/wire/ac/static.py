"""The static area, 684 bytes: the car, the circuit and the rules. Changes with the session.

It names the version of the shared memory, which decides whether the offsets of all three
areas are known.
"""

from __future__ import annotations

import ctypes

from rdc.wire.ac.area import Area, Float, Int, Wheels, text_type
from rdc.wire.base import PacketCodec
from rdc.wire.header import AC_FORMAT, AC_STATE, HEADER_SIZE
from rdc.wire.registry import register


class Static(Area):
    _fields_ = (
        ("sm_version", text_type(15)),
        ("ac_version", text_type(15)),
        ("number_of_sessions", Int),
        ("num_cars", Int),
        ("car_model", text_type(33)),
        ("track", text_type(33)),
        ("player_name", text_type(33)),
        ("player_surname", text_type(33)),
        ("player_nick", text_type(33)),
        ("sector_count", Int),
        ("max_torque", Float),
        ("max_power", Float),
        ("max_rpm", Int),
        ("max_fuel", Float),  # litres
        ("suspension_max_travel", Wheels),
        ("tyre_radius", Wheels),
        ("max_turbo_boost", Float),
        ("deprecated_1", Int),
        ("deprecated_2", Int),
        ("penalties_enabled", Int),
        ("aid_fuel_rate", Float),
        ("aid_tyre_rate", Float),
        ("aid_mechanical_damage", Float),
        ("aid_allow_tyre_blankets", Int),
        ("aid_stability", Float),
        ("aid_auto_clutch", Int),
        ("aid_auto_blip", Int),
        ("has_drs", Int),
        ("has_ers", Int),
        ("has_kers", Int),
        ("kers_max_j", Float),
        ("engine_brake_settings_count", Int),
        ("ers_power_controller_count", Int),
        ("track_length", Float),  # m
        ("track_configuration", text_type(33)),  # the layout; empty if there's only one
        ("ers_max_j", Float),
        ("is_timed_race", Int),
        ("has_extra_lap", Int),
        ("car_skin", text_type(33)),
        ("reversed_grid_positions", Int),
        ("pit_window_start", Int),
        ("pit_window_end", Int),
    )


@register
class StateCodec(PacketCodec):
    packet_format = AC_FORMAT
    packet_id = AC_STATE
    wire_size = 713
    name = "AcState"

    @classmethod
    def computed_size(cls) -> int:
        return HEADER_SIZE + ctypes.sizeof(Static)

    @classmethod
    def decode(cls, buf: bytes | memoryview) -> Static:
        return Static.parse(memoryview(buf)[HEADER_SIZE:])
