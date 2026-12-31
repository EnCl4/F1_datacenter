"""The few offsets that the recorder reads itself are those of the parsers (spec 012, T4).

``capture/`` may not import ``rdc.wire.ac``, so its numbers are copies. This compares them.
"""

from __future__ import annotations

from rdc.capture import memory
from rdc.wire import ac
from rdc.wire.ac import settings
from rdc.wire.ac.copy import SIZES
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_PAUSE


def test_graphics_offsets() -> None:
    g = ac.Graphics
    assert memory.STATUS_AT == g.status.offset == g.session.offset - 4
    assert memory.COMPLETED_LAPS_AT == g.completed_laps.offset
    assert memory.LAP_CLOCK_AT == g.current_time_ms.offset
    assert memory.TIME_LEFT_AT == g.session_time_left.offset
    assert (memory.STATUS_LIVE, memory.STATUS_PAUSE) == (STATUS_LIVE, STATUS_PAUSE)


def test_static_offsets() -> None:
    s = ac.Static
    assert (memory.VERSION_AT, memory.VERSION_SIZE) == (s.sm_version.offset, s.sm_version.size)
    names = (s.car_model, s.track, s.track_configuration)
    assert (memory.CAR_AT, memory.CIRCUIT_AT, memory.LAYOUT_AT) == tuple(n.offset for n in names)
    assert {n.size for n in names} == {memory.NAME_SIZE}


def test_sizes_and_file_names() -> None:
    assert memory.AREA_SIZES == ac.OBSERVED_AREA_SIZES
    assert memory.COPY_SIZES.format == SIZES.format
    assert memory.NAME_LENGTH.format == settings.NAME_LENGTH.format
    ours = (memory.RACE_INI, memory.ASSISTS_INI, memory.UI_CAR, memory.UI_TRACK)
    assert ours == (settings.RACE_INI, settings.ASSISTS_INI, settings.UI_CAR, settings.UI_TRACK)
