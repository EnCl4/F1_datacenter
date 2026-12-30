"""T044 -- session boundaries, menu-state discard and end classification."""

from __future__ import annotations

from dataclasses import astuple, replace
from datetime import UTC, datetime

import pytest

from f1dc.capture.rawlog import Record, iter_records
from f1dc.ingest.laps import build_laps, build_stints
from f1dc.ingest.sessionizer import Sessionizer, scan
from f1dc.store import catalog
from f1dc.wire.f1_2023.car_damage import CarDamageCodec
from f1dc.wire.f1_2023.car_status import CarStatusCodec
from f1dc.wire.f1_2023.lap_data import LapDataCodec
from f1dc.wire.f1_2023.session import SessionCodec
from f1dc.wire.header import HEADER_SIZE
from tests.conftest import REFERENCE_UID


def sessions_from(fixture_path):
    return scan(iter_records(fixture_path), datetime(2026, 9, 4, 11, 4, 12, tzinfo=UTC))


def test_one_real_session_is_found(fixture_path) -> None:
    sessions = sessions_from(fixture_path)
    assert len(sessions) == 1
    assert str(sessions[0].session_uid) == REFERENCE_UID


def test_menu_state_is_discarded_not_turned_into_a_session(fixture_path) -> None:
    """FR-007. The reference capture contains 14 Event packets with sessionUID == 0;
    without this rule they would appear in the library as a phantom session."""
    sessionizer = Sessionizer(datetime(2026, 9, 4, tzinfo=UTC))
    sessionizer.feed(iter_records(fixture_path))
    assert sessionizer.menu_records == 14
    assert all(s.session_uid != 0 for s in sessionizer.result())


def test_deliberately_undecoded_packets_are_not_reported_as_unknown(fixture_path) -> None:
    """Motion, Participants, CarTelemetry and MotionEx are declared, not unrecognised.

    Counting them under FR-017 would make every single ingest exit non-zero and cry wolf
    about a format problem that does not exist.
    """
    sessionizer = Sessionizer(datetime(2026, 9, 4, tzinfo=UTC))
    sessionizer.feed(iter_records(fixture_path))
    assert sum(sessionizer.unknown.values()) == 0, dict(sessionizer.unknown)
    assert set(sessionizer.declared_undecoded) == {13}


def test_the_race_ended_at_the_chequered_flag(fixture_path) -> None:
    session = sessions_from(fixture_path)[0]
    assert session.end_reason == "chequered"
    assert session.ended_naturally is True


def test_an_abandoned_session_is_distinguishable(fixture_path) -> None:
    """FR-014: a session with laps but no end event did not finish."""
    session = sessions_from(fixture_path)[0]
    session.classification = None
    session.events = [e for e in session.events if e not in ("CHQF", "SEND")]
    assert session.end_reason == "abandoned"
    assert session.ended_naturally is False


def test_a_session_with_nothing_in_it_reads_as_interrupted(fixture_path) -> None:
    session = sessions_from(fixture_path)[0]
    session.classification = None
    session.events = []
    session.laps = {}
    assert session.end_reason == "interrupted"


def test_session_metadata_matches_the_reference_race(fixture_path) -> None:
    data = sessions_from(fixture_path)[0].session_data
    assert data is not None
    assert data.track_name == "Interlagos"
    assert data.session_category == "race"
    assert data.total_laps == 5


def test_traction_control_and_abs_are_captured_from_car_status(fixture_path) -> None:
    """They exist only in CarStatus; a Session-only read reports 'no assists'."""
    session = sessions_from(fixture_path)[0]
    assert session.traction_control == 2
    assert session.anti_lock_brakes == 1


def test_the_stored_session_is_not_the_menu_uid(ingested) -> None:
    _total, items = catalog.list_sessions(ingested)
    assert len(items) == 1
    assert items[0]["session_uid"] == REFERENCE_UID
    assert items[0]["session_uid"] != "0"


def test_the_assists_summary_names_traction_control(ingested) -> None:
    """A summary built from the Session packet alone would say 'no assists' here."""
    _total, items = catalog.list_sessions(ingested)
    summary = items[0]["assists_summary"]
    assert "TC" in summary
    assert "ABS" in summary
    assert "manual gearbox" in summary


@pytest.mark.parametrize(
    ("status", "expected"), [(0, False), (1, True), (2, True), (3, False)],
    ids=["none", "full", "virtual", "formation lap"],
)
def test_the_formation_lap_is_not_a_safety_car(by_packet_id, status: int, expected: bool) -> None:
    session_packet = bytearray(by_packet_id[1][0].payload)
    session_packet[29 + 19 + 105] = status  # after the header, 19 scalars and 21 marshal zones
    assert SessionCodec.decode(session_packet).safety_car_status == status

    sessionizer = Sessionizer(datetime(2026, 9, 4, tzinfo=UTC))
    sessionizer._feed_one(Record(timestamp=0.0, payload=bytes(session_packet)))
    sessionizer._feed_one(by_packet_id[2][0])

    laps = sessionizer.result()[0].laps
    assert [lap.under_safety_car for lap in laps.values()] == [expected]


def test_end_of_session_packets_do_not_set_the_session_clock() -> None:
    """One-Shot Qualifying's closing packets report sessionTime = FLT_MAX with zeroed frame
    counters. Read as a clock, they made three real sessions last 3.4e38 seconds."""
    from f1dc.wire.header import HEADER, HEADER_SIZE

    def packet(pid, size, session_time, frame, overall):
        head = HEADER.pack(2023, 23, 1, 21, 1, pid, 42, session_time, frame, overall, 0, 255)
        return Record(timestamp=0.0, payload=head + bytes(size - HEADER_SIZE))

    sessionizer = Sessionizer(datetime(2026, 10, 25, tzinfo=UTC))
    for t in (1.0, 50.0, 120.0):
        sessionizer._feed_one(packet(1, 644, t, int(t * 60), int(t * 60) + 9))
    sessionizer._feed_one(packet(11, 1460, 3.4028234663852886e38, 0, 0))  # closing packet

    session = sessionizer.result()[0]
    assert session.duration_s == 119.0


# ---------------------------------------------------------------- a lap started again


class Feed:
    """Feeds a sessionizer with real packets in which values of the player's car are replaced."""

    def __init__(self, by_packet_id, player_index: int) -> None:
        self.packets = {pid: by_packet_id[pid][0].payload for pid in (1, 2, 7, 10)}
        self.player = player_index
        self.sessionizer = Sessionizer(datetime(2026, 12, 19, tzinfo=UTC))

    def _send(self, payload: bytes) -> None:
        self.sessionizer._feed_one(Record(timestamp=0.0, payload=payload))

    def _car(self, codec, **values) -> None:
        payload = bytearray(self.packets[codec.packet_id])
        car = replace(codec.decode_car(payload, self.player), **values)
        codec.ITEM.pack_into(payload, HEADER_SIZE + self.player * codec.ITEM.size, *astuple(car))
        self._send(bytes(payload))

    def safety_car(self, status: int) -> None:
        payload = bytearray(self.packets[1])
        payload[29 + 19 + 105] = status
        self._send(bytes(payload))

    def lap(self, clock_ms: int, total: float, *, number: int = 2, **values) -> None:
        self._car(LapDataCodec, **{
            "current_lap_num": number, "current_lap_time_ms": clock_ms, "total_distance": total,
            "last_lap_time_ms": 90_900, "pit_status": 0, "driver_status": 1,
            "current_lap_invalid": 0, **values,
        })

    def status(self, *, compound: int, age: int, fuel: float) -> None:
        self._car(CarStatusCodec, actual_tyre_compound=compound, visual_tyre_compound=compound,
                  tyres_age_laps=age, fuel_in_tank=fuel, fuel_remaining_laps=fuel)

    def wear(self, value: float) -> None:
        self._car(CarDamageCodec, **{f"tyre_wear_{w}": value for w in ("rl", "rr", "fl", "fr")})

    def abandoned_try(self) -> None:
        """Everything that can go wrong in one lap, then the garage."""
        self.safety_car(1)
        self.lap(1_000, 10_050)
        self.status(compound=16, age=9, fuel=20.0)
        self.wear(30.0)
        self.lap(60_000, 13_000, current_lap_invalid=1, driver_status=2, pit_status=1,
                 num_pit_stops=1, penalties=5, corner_cutting_warnings=2,
                 sector1_time_ms_part=30_000, sector2_time_ms_part=40_000)
        self.lap(91_590, 15_403, driver_status=3)
        self.safety_car(0)
        self.lap(0, 4_592, driver_status=0, pit_status=1)

    def context(self, number: int = 2):
        return self.sessionizer.result()[0].laps[number]


@pytest.fixture
def feed(by_packet_id, player_index) -> Feed:
    return Feed(by_packet_id, player_index)


def test_an_invalid_abandoned_try_does_not_make_the_last_one_invalid(feed: Feed) -> None:
    feed.abandoned_try()
    feed.lap(16, 10_001)
    feed.lap(90_000, 15_390)
    feed.lap(10, 15_410, number=3)

    lap = build_laps(feed.sessionizer.result()[0], "1", [])[0]
    assert (lap.lap_number, lap.lap_time_ms, lap.valid) == (2, 90_900, True)
    assert (lap.pit_status, lap.is_in_lap, lap.is_out_lap) == (0, False, False)
    assert lap.under_safety_car is False
    assert (lap.sector1_ms, lap.sector2_ms) == (None, None)


def test_the_last_try_can_be_invalid_itself(feed: Feed) -> None:
    feed.abandoned_try()
    feed.lap(16, 10_001)
    feed.safety_car(2)
    feed.lap(50_000, 13_000, current_lap_invalid=1, pit_status=2)
    lap = feed.context()
    assert (lap.invalid, lap.pit_status, lap.under_safety_car) == (True, 2, True)


def test_tyres_and_fuel_are_those_at_the_start_of_the_last_try(feed: Feed) -> None:
    feed.abandoned_try()
    feed.status(compound=17, age=5, fuel=15.0)  # in the garage
    feed.lap(16, 10_001)
    feed.status(compound=18, age=0, fuel=10.0)
    feed.wear(1.0)
    feed.lap(50_000, 13_000)
    feed.status(compound=18, age=1, fuel=9.0)
    lap = feed.context()
    assert (lap.tyre_actual, lap.tyre_visual, lap.tyre_age, lap.tyre_age_end) == (18, 18, 0, 1)
    assert (lap.fuel_in_tank, lap.fuel_remaining_laps) == (10.0, 10.0)
    assert {lap.wear_rl, lap.wear_rr, lap.wear_fl, lap.wear_fr} == {1.0}


def test_a_restart_loses_nothing_that_is_not_sent_again(feed: Feed) -> None:
    """The counts of the session stay, and so does what the game sent last."""
    feed.abandoned_try()
    feed.lap(16, 10_001)
    lap = feed.context()
    assert (lap.num_pit_stops, lap.penalties_s, lap.corner_cutting_warnings) == (1, 5, 2)
    assert (lap.tyre_actual, lap.tyre_age, lap.fuel_in_tank, lap.wear_fl) == (16, 9, 20.0, 30.0)
    assert [s.start_lap for s in build_stints("1", feed.sessionizer.result()[0])] == [2]


def test_a_flashback_keeps_what_the_lap_gathered(feed: Feed) -> None:
    feed.lap(60_000, 13_000, current_lap_invalid=1)
    feed.lap(40_000, 12_000)
    assert feed.context().invalid is True


def test_the_start_does_not_depend_on_how_long_the_recorder_was_open(fixture_path) -> None:
    """Packet timestamps count from the recorder's start, the file name from the file's.
    Adding both put drives up to four hours late."""
    records = list(iter_records(fixture_path))
    opened = datetime(2026, 9, 4, 11, 4, 12, tzinfo=UTC)
    late = [replace(r, timestamp=r.timestamp + 4 * 3600) for r in records]

    session, after_hours = scan(records, opened)[0], scan(late, opened)[0]

    length = records[-1].timestamp - records[0].timestamp
    for found in (session, after_hours):
        assert 0 <= (found.started_at() - opened).total_seconds() < 1
        # The log may go on for a few seconds in the menus.
        assert found.duration_s <= (found.ended_at() - opened).total_seconds() <= length


def test_a_late_status_does_not_make_the_next_lap_an_out_lap(feed: Feed) -> None:
    """In real races, the lap after the out lap began with one packet of the old status."""
    feed.lap(50_000, 13_000, driver_status=3)
    feed.lap(0, 15_401, number=3, lap_distance=0.6, driver_status=3)
    feed.lap(16, 15_402, number=3, lap_distance=1.7, driver_status=4)
    assert feed.context(2).saw_out_lap
    assert not feed.context(3).saw_out_lap


def test_an_out_lap_from_the_garage_is_still_one(feed: Feed) -> None:
    """There the lap time can stand at 0 while the car already drives."""
    feed.lap(0, 200, lap_distance=200.0, driver_status=3)
    assert feed.context(2).saw_out_lap
