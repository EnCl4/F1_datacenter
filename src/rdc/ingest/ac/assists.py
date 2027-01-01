"""The assists of a drive in words (feature 012, R4.4 and R4.5)."""

from __future__ import annotations

from rdc.wire.ac.settings import Assists, Number, is_on

#: The game's menu has three settings for these, and its own files give the numbers (design, C16).
_MODES = {"abs": "ABS", "traction_control": "traction control"}
_MODE_WORDS = {0: "off", 1: "factory", 2: "on"}
#: A percentage in the menu.
_PERCENTAGES = {"stability_control": "stability control"}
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
            *(_mode(name, getattr(assists, field)) for field, name in _MODES.items()),
            *(_percentage(name, getattr(assists, field)) for field, name in _PERCENTAGES.items()),
            *(_switch(name, getattr(assists, field)) for field, name in _SWITCHES.items()),
        ]
    )


def _mode(name: str, value: Number | None) -> str:
    word = _MODE_WORDS.get(value) if value is not None else None
    return _setting(name, value) if word is None else f"{name} {word}"


def _percentage(name: str, value: Number | None) -> str:
    return _setting(name, value) if value is None else f"{name} {value:g}%"


def _setting(name: str, value: Number | None) -> str:
    """A number whose meaning isn't known stays a number."""
    return f"{name} not known" if value is None else f"{name} setting {value:g}"


def _switch(name: str, value: Number | None) -> str:
    on = is_on(value)
    return _setting(name, value) if on is None else f"{name} {'on' if on else 'off'}"
