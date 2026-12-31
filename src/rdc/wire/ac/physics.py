"""The physics area, 592 bytes: what the car does. Changes about 320 times per second.

The offsets come from the debug file of the installed version 1.16.4. A field marked
"always 0" was 0 during the whole measured drive, so its type and meaning rest on that
file alone.
"""

from __future__ import annotations

from rdc.wire.ac.area import Area, Float, Int, Vector, Wheels


class Physics(Area):
    _fields_ = (
        ("packet_id", Int),
        ("gas", Float),  # 0..1
        ("brake", Float),  # 0..1
        ("fuel", Float),  # litres
        ("gear", Int),  # 0 reverse, 1 neutral, 2 first gear
        ("rpm", Int),
        ("steer", Float),  # -1..1, not an angle
        ("speed_kmh", Float),
        ("velocity", Vector),
        ("acc_g", Vector),
        ("wheel_slip", Wheels),
        ("wheel_load", Wheels),
        ("tyre_pressure", Wheels),
        ("wheel_angular_speed", Wheels),
        ("tyre_wear", Wheels),  # 100 is new
        ("tyre_dirt", Wheels),
        ("tyre_core_temp", Wheels),
        ("camber_rad", Wheels),
        ("suspension_travel", Wheels),
        ("drs", Float),  # always 0
        ("tc", Float),  # 0.08 all the time
        ("heading", Float),
        ("pitch", Float),
        ("roll", Float),
        ("cg_height", Float),
        ("car_damage", Float * 5),  # always 0
        ("tyres_out", Int),  # number of wheels off the track, 0..4
        ("pit_limiter", Int),
        ("abs", Float),  # 0.115 all the time
        ("kers_charge", Float),  # always 0
        ("kers_input", Float),  # always 0
        ("auto_shifter", Int),
        ("ride_height", Float * 2),
        ("turbo_boost", Float),
        ("ballast", Float),  # always 0
        ("air_density", Float),
        ("air_temp", Float),
        ("road_temp", Float),
        ("local_angular_velocity", Vector),
        ("final_ff", Float),
        ("performance_meter", Float),
        ("engine_brake", Int),  # always 0, like all up to drs_enabled
        ("ers_recovery_level", Int),
        ("ers_power_level", Int),
        ("ers_heat_charging", Int),
        ("ers_is_charging", Int),
        ("kers_current_kj", Float),
        ("drs_available", Int),
        ("drs_enabled", Int),
        ("brake_temp", Wheels),
        ("clutch", Float),  # 0..1
        ("tyre_temp_inner", Wheels),
        ("tyre_temp_middle", Wheels),
        ("tyre_temp_outer", Wheels),
        ("is_ai_controlled", Int),
        ("tyre_contact_point", Vector * 4),
        ("tyre_contact_normal", Vector * 4),
        ("tyre_contact_heading", Vector * 4),
        ("brake_bias", Float),  # 0..1, share of the front
        ("local_velocity", Vector),
        ("p2p_activations", Int),  # always 0
        ("p2p_status", Int),  # always 0
        ("current_max_rpm", Int),
    )
