"""Feature 012, R4.5 -- the words say no more than the game's file does."""

from __future__ import annotations

from rdc.ingest.ac.assists import assists_summary
from rdc.wire.ac.settings import Assists


def test_every_assist_is_named() -> None:
    assists = Assists(
        abs=2,
        traction_control=0,
        stability_control=50,
        auto_shifter=0,
        auto_clutch=1,
        auto_blip=1,
        auto_brake=0,
        ideal_line=1,
    )
    assert assists_summary(assists) == (
        "ABS setting 2, traction control setting 0, stability control setting 50, "
        "automatic gears off, automatic clutch on, automatic throttle blip on, "
        "braking help off, racing line on"
    )


def test_a_number_without_a_known_meaning_stays_a_number() -> None:
    assists = Assists(None, 1, 0.5, 2, None, 0, 1, 0)
    assert assists_summary(assists) == (
        "ABS not known, traction control setting 1, stability control setting 0.5, "
        "automatic gears setting 2, automatic clutch not known, automatic throttle blip off, "
        "braking help on, racing line off"
    )
