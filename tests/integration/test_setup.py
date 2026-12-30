"""Feature 008 -- the car setup of each lap.

The game sends the setup about twice a second, and briefly a wrong one, mostly at pit stops.
Most tests build the packets of a short drive, where each lap is a list of the setups sent
during it. The committed fixture (real bytes) has such a wrong setup around its pit stop.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, astuple, dataclass, fields, replace
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from f1dc.capture.rawlog import RawLogWriter
from f1dc.config import Paths
from f1dc.ingest.pipeline import run_ingest
from f1dc.store import layout
from f1dc.store.schema import SETUP_SCHEMA
from f1dc.wire.f1_2023.car_setups import CarSetupData, CarSetupsCodec
from f1dc.wire.f1_2023.lap_data import LapData, LapDataCodec
from f1dc.wire.header import HEADER, HEADER_SIZE
from tests.conftest import REFERENCE_LAPS, REFERENCE_UID

UID = 42
PLAYER = 3
FIRST_LOG = f"2026-12-19T10-00-00_{UID}.f1raw"
SECOND_LOG = f"2026-12-19T10-05-00_{UID}.f1raw"

# Values that 32-bit floats hold exactly, so they can be compared with ==.
MINE = CarSetupData(
    front_wing=25,
    rear_wing=27,
    on_throttle=60,
    off_throttle=55,
    front_camber=-2.5,
    rear_camber=-1.25,
    front_toe=0.0625,
    rear_toe=0.125,
    front_suspension=30,
    rear_suspension=10,
    front_anti_roll_bar=8,
    rear_anti_roll_bar=3,
    front_suspension_height=35,
    rear_suspension_height=37,
    brake_pressure=100,
    brake_bias=56,
    rear_left_tyre_pressure=21.5,
    rear_right_tyre_pressure=21.75,
    front_left_tyre_pressure=23.5,
    front_right_tyre_pressure=23.75,
    ballast=6,
    fuel_load=10.0,
)
CHANGED = replace(MINE, front_wing=24)
WRONG = replace(MINE, front_wing=14, rear_wing=16, brake_bias=63, fuel_load=9.0)
RIVAL = replace(MINE, front_wing=50)
NOTHING = CarSetupData(*[0] * len(fields(CarSetupData)))


def packet(codec, session_time: float, frame: int, cars: dict[int, tuple]) -> bytes:
    body = bytearray(codec.wire_size)
    HEADER.pack_into(
        body, 0, 2023, 23, 1, 18, 1, codec.packet_id, UID, session_time, frame, frame, PLAYER, 255
    )
    for car, values in cars.items():
        codec.ITEM.pack_into(body, HEADER_SIZE + car * codec.ITEM.size, *values)
    return bytes(body)


@dataclass
class At:
    """A LapData packet in the middle of a lap: its clock, and the distance of the session."""

    clock_ms: int
    total_m: float


def lap_packet(session_time: float, frame: int, number: int, at: At) -> bytes:
    values = dict.fromkeys((f.name for f in fields(LapData)), 0)
    values.update(
        current_lap_num=number,
        last_lap_time_ms=80_000 if number > 1 else 0,
        current_lap_time_ms=at.clock_ms,
        total_distance=at.total_m,
    )
    return packet(LapDataCodec, session_time, frame, {PLAYER: tuple(values.values())})


def drive(laps: list[list[CarSetupData | At]]) -> list[tuple[float, bytes]]:
    """(time, packet) for each packet. A lap gets its time when the next one begins."""
    packets = []
    for number, sent in enumerate(laps, start=1):
        for item in [At(0, 0), *sent]:
            frame = len(packets) + 1
            time = frame * 0.5
            if isinstance(item, At):
                packets.append((time, lap_packet(time, frame, number, item)))
            else:
                cars = {0: astuple(RIVAL), PLAYER: astuple(item)}
                packets.append((time, packet(CarSetupsCodec, time, frame, cars)))
    return packets


def record(paths: Paths, name: str, packets: list[tuple[float, bytes]]) -> None:
    started = packets[0][0]
    with RawLogWriter(paths.raw_dir / name, 20777) as log:
        for time, payload in packets:
            log.write(payload, time - started)


def setup_file(paths: Paths, uid: int | str = UID) -> Path:
    return layout.session_dir(paths, str(uid)) / layout.SETUP_FILE


def setups(paths: Paths, uid: int | str = UID) -> dict[int, dict]:
    rows = pq.read_table(setup_file(paths, uid)).to_pylist()
    assert {row.pop("session_uid") for row in rows} == {str(uid)}
    by_lap = {row.pop("lap_number"): row for row in rows}
    assert len(by_lap) == len(rows), "a lap has two rows"
    return by_lap


@pytest.fixture
def store(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    paths.ensure()
    return paths


def ingest_drive(paths: Paths, laps: list[list[CarSetupData | At]]) -> None:
    record(paths, FIRST_LOG, drive(laps))
    assert run_ingest(paths, force=True, compress_logs=False) == 0


def test_every_value_of_the_players_setup_is_stored(store: Paths) -> None:
    ingest_drive(store, [[MINE], []])
    assert setups(store) == {1: asdict(MINE)}
    assert pq.read_schema(setup_file(store)).equals(SETUP_SCHEMA)


def test_the_columns_are_the_fields_of_the_packet() -> None:
    types = {"int": "int16", "float": "float"}
    assert {f.name: types[f.type] for f in fields(CarSetupData)} == {
        column.name: str(column.type) for column in list(SETUP_SCHEMA)[2:]
    }


def test_a_short_wrong_setup_at_a_pit_stop_is_ignored(store: Paths) -> None:
    ingest_drive(store, [[MINE] * 5, [MINE] * 4 + [WRONG], [WRONG] * 2 + [MINE] * 4, []])
    assert setups(store) == dict.fromkeys((1, 2, 3), asdict(MINE))


def test_a_real_change_between_two_laps_is_kept(store: Paths) -> None:
    ingest_drive(store, [[MINE] * 3, [MINE] * 3, [CHANGED] * 3, [CHANGED] * 3, []])
    assert {lap: s["front_wing"] for lap, s in setups(store).items()} == {
        1: 25,
        2: 25,
        3: 24,
        4: 24,
    }


# The numbers of a restart, a flashback and a finish are like those in real recordings.
ABANDONED = [At(50, 10_000), *[MINE] * 9, At(91_590, 15_403)]
IN_THE_GARAGE = At(0, 4_592)


def test_only_the_last_try_of_a_lap_counts(store: Paths) -> None:
    """The game keeps the lap number when the driver goes to the garage and starts again."""
    last_try = [At(16, 10_000), *[CHANGED] * 4, At(90_000, 15_400)]
    ingest_drive(store, [[*ABANDONED, IN_THE_GARAGE, CHANGED, *last_try], []])
    assert setups(store) == {1: asdict(CHANGED)}


def test_the_time_in_the_garage_before_the_new_try_does_not_count(store: Paths) -> None:
    last_try = [At(0, 10_000), At(16, 10_001), *[CHANGED] * 4, At(90_000, 15_400)]
    ingest_drive(store, [[*ABANDONED, IN_THE_GARAGE, *[MINE] * 9, CHANGED, *last_try], []])
    assert setups(store) == {1: asdict(CHANGED)}


def test_a_restart_from_the_start_line(store: Paths) -> None:
    ingest_drive(store, [[*ABANDONED, At(16, 10_001), *[CHANGED] * 4], []])
    assert setups(store) == {1: asdict(CHANGED)}


@pytest.mark.parametrize(
    "after",
    [At(40_000, 13_000), At(91_650, 15_403), At(0, 15_404)],
    ids=["flashback", "pit stop", "finish line of the last lap"],
)
def test_what_is_not_a_restart_clears_nothing(store: Paths, after: At) -> None:
    """After the finish, the game keeps the lap number and the clock starts again from 0."""
    ingest_drive(store, [[*ABANDONED, after, *[WRONG] * 3, At(95_000, 15_500), WRONG], []])
    assert setups(store) == {1: asdict(MINE)}


def test_an_unfinished_last_lap_has_no_setup(store: Paths) -> None:
    ingest_drive(store, [[MINE] * 3, [MINE] * 3, [WRONG] * 3])
    assert setups(store) == dict.fromkeys((1, 2), asdict(MINE))


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ([MINE, CHANGED], CHANGED),
        ([MINE, MINE, CHANGED, CHANGED], CHANGED),
        ([MINE, CHANGED, CHANGED, MINE], MINE),
    ],
)
def test_of_two_sent_equally_often_the_later_one_counts(
    store: Paths, sent: list[CarSetupData], expected: CarSetupData
) -> None:
    ingest_drive(store, [sent, []])
    assert setups(store) == {1: asdict(expected)}


def test_fuel_does_not_make_another_setup(store: Paths) -> None:
    """Its first value with the chosen setup is stored, not the first of the lap."""
    mine = [replace(MINE, fuel_load=fuel) for fuel in (12.0, 11.0, 10.0)]
    ingest_drive(store, [[WRONG, WRONG, *mine], []])
    assert setups(store) == {1: asdict(mine[0])}


def test_a_setup_of_only_zeros_is_ignored(store: Paths) -> None:
    ingest_drive(store, [[NOTHING] * 5 + [MINE], [NOTHING] * 5, []])
    assert setups(store) == {1: asdict(MINE)}


@pytest.mark.parametrize(
    "laps", [[[MINE] * 3], [[], []], [[NOTHING] * 3, []]], ids=["no full lap", "none", "zeros"]
)
def test_without_any_setup_there_is_no_file_and_the_old_one_goes(
    store: Paths, laps: list[list[CarSetupData]]
) -> None:
    ingest_drive(store, [[MINE], []])
    assert setup_file(store).exists()

    (store.raw_dir / FIRST_LOG).unlink()
    ingest_drive(store, laps)

    assert (setup_file(store).parent / layout.SESSION_FILE).exists()
    assert not setup_file(store).exists()


def test_a_lap_in_two_recordings_is_counted_over_both(store: Paths, tmp_path: Path) -> None:
    """Cut in lap 2: its first part alone would choose the wrong setup."""
    laps = [[MINE] * 3, [WRONG] * 2 + [MINE] * 3, [CHANGED] * 3, []]
    packets = drive(laps)
    cut = 8  # lap 1 has 4 packets, then come the start of lap 2 and its first 3 setups
    record(store, FIRST_LOG, packets[:cut])
    record(store, SECOND_LOG, packets[cut:])
    run_ingest(store, compress_logs=False)
    assert setups(store) == {1: asdict(MINE), 2: asdict(MINE), 3: asdict(CHANGED)}

    whole = Paths(tmp_path / "whole")
    whole.ensure()
    ingest_drive(whole, laps)
    assert setup_file(store).read_bytes() == setup_file(whole).read_bytes()


def test_running_twice_gives_the_same_file(store: Paths) -> None:
    ingest_drive(store, [[MINE, CHANGED], [WRONG, MINE, MINE], []])
    before = hashlib.sha256(setup_file(store).read_bytes()).hexdigest()
    run_ingest(store, force=True, compress_logs=False)
    assert hashlib.sha256(setup_file(store).read_bytes()).hexdigest() == before


def test_the_reference_race_has_one_setup(ingested: Paths) -> None:
    """Real bytes: another setup (front wing 23) is sent around the pit stop, laps 3 and 4."""
    found = setups(ingested, REFERENCE_UID)
    assert set(found) == set(REFERENCE_LAPS)
    assert {
        (s["front_wing"], s["rear_wing"], s["brake_bias"], s["fuel_load"]) for s in found.values()
    } == {(14, 16, 63, 9.0)}
