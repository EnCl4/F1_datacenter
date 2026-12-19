"""Race flags for the wheel (feature 004, FR-022): marshal zones and the yellow warning."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from f1dc.capture.rawlog import iter_records
from f1dc.live.engine import yellow_ahead_m
from f1dc.live.frames import TYPE_FAST, StreamDecoder
from f1dc.live.replay import replay
from f1dc.wire.f1_2023.session import decode_marshal_zones

FLAGS_SLICE = Path(__file__).parents[1] / "fixtures" / "flags_slice.f1raw"
ZONES = ((0.0, 0), (0.25, 0), (0.5, 3), (0.75, 0))  # one yellow zone: 50-75% of the lap


@pytest.mark.parametrize(
    ("distance", "expected"),
    [
        (0, 2500),        # start of the lap: yellow starts at 2500 m of 5000
        (2400, 100),
        (2500, 0),        # inside the yellow zone
        (3600, 0),
        (3750, 3750),     # just past it: the next one is a lap away (wraps)
        (4999, 2501),
    ],
)
def test_distance_to_the_next_yellow_zone(distance: float, expected: int) -> None:
    assert yellow_ahead_m(ZONES, distance, 5000) == expected


def test_no_yellow_zone_means_unavailable_not_zero() -> None:
    assert yellow_ahead_m(((0.0, 0), (0.5, 1)), 100, 5000) is None


def test_blue_zones_are_not_yellow() -> None:
    assert yellow_ahead_m(((0.0, 2), (0.5, 0)), 100, 5000) is None


def test_before_the_first_zone_start_counts_as_the_last_zone() -> None:
    zones = ((0.1, 0), (0.6, 3))
    assert yellow_ahead_m(zones, 100, 5000) == 0  # 0.02 of the lap is still in the 0.6 zone


@pytest.mark.parametrize(("distance", "length"), [(-50, 5000), (100, 0)])
def test_unknown_position_is_unavailable(distance: float, length: int) -> None:
    assert yellow_ahead_m(ZONES, distance, length) is None


# ------------------------------------------------------------- real bytes: SC race


def test_marshal_zones_decode_from_real_session_packets() -> None:
    sessions = [r.payload for r in iter_records(FLAGS_SLICE) if r.payload[6] == 1]
    assert sessions
    for payload in sessions:
        zones = decode_marshal_zones(payload)
        assert len(zones) == payload[48 - 1] and 1 <= len(zones) <= 21
        starts = [s for s, _ in zones]
        assert starts == sorted(starts) and 0.0 <= starts[0] and starts[-1] < 1.0
        assert {f for _, f in zones} <= {-1, 0, 1, 2, 3}
    assert any(f == 3 for p in sessions for _, f in decode_marshal_zones(p))


@pytest.fixture(scope="module")
def slice_fast():
    decoder, frames = StreamDecoder(), []
    replay(FLAGS_SLICE, lambda b: frames.extend(
        f for t, _, f in decoder.feed(b) if t == TYPE_FAST and f.session_active), speed=0)
    assert frames
    return frames


def test_safety_car_reaches_the_wheel(slice_fast) -> None:
    """2026-10-23 race: the safety car was deployed 278-287 s into the recording."""
    assert Counter(f.safety_car for f in slice_fast)[1] > 0
    assert slice_fast[0].safety_car == 0  # the slice starts before the deployment


def test_yellow_flag_reaches_the_wheel_with_its_zone(slice_fast) -> None:
    yellow = [f for f in slice_fast if f.fia_flag == 3]
    assert yellow
    # Inside the yellow zone while the game shows the yellow flag (the zones update at
    # 2 Hz, so allow a lag at the edges).
    assert sum(f.yellow_ahead_m == 0 for f in yellow) >= 0.8 * len(yellow)
    assert all(f.fia_flag in (0, 1, 2, 3) for f in slice_fast)
