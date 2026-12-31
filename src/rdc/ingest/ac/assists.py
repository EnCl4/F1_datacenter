"""The assists of a drive in words (feature 012, R4.4 and R4.5)."""

from __future__ import annotations

from rdc.wire.ac.settings import Assists, Number, is_on

#: The game's menu has more than off and on for these, and what their numbers mean isn't known
#: (design, open point 1). So the number is shown as it is in the file.
_SETTINGS = {
    "abs": "ABS",
    "traction_control": "traction control",
    "stability_control": "stability control",
}
_SWITCHES = {
    "auto_shifter": "automatic gears",
    "auto_clutch": "automatic clutch",
    "auto_blip": "automatic throttle blip",
    "auto_brake": "braking help",
    "ideal_line": "racing line",
}


def assists_summary(assists: Assists) -> str:
    """All eight, also those that are off: one that isn't named would look like "off"."""
    return ", ".join(
        [
            *(_setting(name, getattr(assists, field)) for field, name in _SETTINGS.items()),
            *(_switch(name, getattr(assists, field)) for field, name in _SWITCHES.items()),
        ]
    )


def _setting(name: str, value: Number | None) -> str:
    return f"{name} not known" if value is None else f"{name} setting {value:g}"


def _switch(name: str, value: Number | None) -> str:
    on = is_on(value)
    return _setting(name, value) if on is None else f"{name} {'on' if on else 'off'}"
