"""The Assetto Corsa parsers on real bytes: a small file here, the whole test drive if it's there.

``ac_slice.f1raw`` is a few seconds of the drive measured in spec 012: practice at Mugello,
alone, in a Porsche Panamera. The lap times of the whole drive aren't written here, because
the repository is public: they are in ``expected.json`` next to the converted recordings.
"""

from __future__ import annotations

import json
import os
from itertools import pairwise
from pathlib import Path

import pytest
from tools.make_ac_fixture import DRIVE_NUMBERS, anonymous_race_ini, convert

from rdc.capture.rawlog import iter_records
from rdc.wire.ac import CODECS, CopyCodec, FileCodec, Graphics, Physics, StateCodec, Static
from rdc.wire.ac.graphics import SESSION_PRACTICE, STATUS_LIVE, STATUS_PAUSE
from rdc.wire.ac.settings import (
    ASSISTS_INI,
    RACE_INI,
    is_on,
    pack_file,
    parse_assists,
    parse_ini,
    parse_race,
)
from rdc.wire.header import (
    AC_COPY,
    AC_FILE,
    AC_LAYOUT_UNKNOWN,
    AC_STATE,
    HEADER_SIZE,
    decode_header,
    pack_ac_header,
)
from rdc.wire.registry import Registry

SLICE = Path(__file__).parents[1] / "fixtures" / "ac_slice.f1raw"
TEST_DATA = Path("C:/RDC-test-data/assetto-corsa")
TEST_DRIVE = TEST_DATA / "2026-12-30-practice-mugello"
EXPECTED = TEST_DATA / "recordings" / "expected.json"


def of_type(path: Path, kind: int):
    for record in iter_records(path):
        header = decode_header(record.payload)
        if header.packet_id == kind:
            yield record.timestamp, header, record.payload


@pytest.fixture(scope="module")
def copies():
    return [(at, header, CopyCodec.decode(raw)) for at, header, raw in of_type(SLICE, AC_COPY)]


@pytest.fixture(scope="module")
def files() -> dict[str, bytes]:
    return dict(FileCodec.decode(raw) for _at, _header, raw in of_type(SLICE, AC_FILE))


# --------------------------------------------------------------------------------------
# Header and dispatch
# --------------------------------------------------------------------------------------


def test_the_header_of_a_record_reads_back() -> None:
    header = decode_header(pack_ac_header(AC_COPY, 2**63, 1.5, 77))
    assert header.dispatch_key == (1, 1, 1)
    assert (header.game_year, header.game_version) == (0, "1.07")
    assert (header.session_uid, header.session_time) == (2**63, 1.5)
    assert (header.frame_identifier, header.overall_frame_identifier) == (77, 77)
    assert (header.player_car_index, header.secondary_player_car_index) == (0, 255)


def test_an_unknown_layout_is_counted_and_not_parsed() -> None:
    registry = Registry()
    for codec in CODECS:
        registry.register(codec)
    unknown = decode_header(pack_ac_header(AC_COPY, 1, 0.0, 1, layout=AC_LAYOUT_UNKNOWN))
    assert registry.get(unknown.dispatch_key) is None
    assert registry.get((1, 9, 1)) is None
    assert registry.unknown_count == 2
    assert [registry.get((1, kind, 1)) for kind in (AC_STATE, AC_COPY, AC_FILE)] == list(CODECS)


def test_an_area_of_another_size_is_refused() -> None:
    head = pack_ac_header(AC_COPY, 1, 0.0, 1)
    with pytest.raises(ValueError):
        StateCodec.decode(pack_ac_header(AC_STATE, 1, 0.0, 0) + bytes(683))
    with pytest.raises(ValueError):
        CopyCodec.decode(
            head + (588).to_bytes(2, "little") + (308).to_bytes(2, "little") + bytes(896)
        )
    with pytest.raises(ValueError):
        CopyCodec.decode(head)


# --------------------------------------------------------------------------------------
# Real bytes
# --------------------------------------------------------------------------------------


def test_static_of_the_test_drive() -> None:
    [(_at, header, raw)] = of_type(SLICE, AC_STATE)
    s = StateCodec.decode(raw)
    assert not header.has_frame_counter
    assert (s.text("sm_version"), s.text("ac_version")) == ("1.7", "1.16.4")
    assert (s.text("car_model"), s.text("track")) == ("ks_porsche_panamera", "mugello")
    assert s.text("track_configuration") == ""
    assert s.text("car_skin") == "00_sapphire_blue_metallic"
    assert s.track_length == pytest.approx(5197.33, abs=0.01)
    assert (s.sector_count, s.num_cars, s.max_rpm, s.max_fuel) == (3, 1, 7000, 90.0)
    assert (s.has_drs, s.has_ers, s.has_kers) == (0, 0, 0)


def test_the_test_file_is_anonymous(copies, files) -> None:
    [(_at, _header, raw)] = of_type(SLICE, AC_STATE)
    names = raw[HEADER_SIZE + Static.player_name.offset : HEADER_SIZE + Static.sector_count.offset]
    assert not any(names)
    race = parse_ini(files[RACE_INI])
    assert race["CAR_0"]["DRIVER_NAME"] == ""
    assert race["REMOTE"]["NAME"] == race["REMOTE"]["GUID"] == ""
    assert files["ui_car.json"] == files["ui_track.json"] == b""
    for _at, _header, (_physics, g) in copies:
        assert g.completed_laps == g.last_time_ms == g.best_time_ms == 0
        assert g.normalized_position < 0.6, "too near the finish line"


def test_copies_are_plausible(copies) -> None:
    for _at, _header, (p, g) in copies:
        assert (g.status, g.session, g.position) == (STATUS_LIVE, SESSION_PRACTICE, 1)
        assert g.text("tyre_compound") == "Hypercar road (HR)"
        assert g.surface_grip == 1.0
        assert 0.0 <= g.normalized_position <= 1.0
        assert g.session_time_left < 0  # no time limit
        if p.packet_id == 0 or p.air_temp == 0:
            continue
        assert (p.air_temp, p.road_temp) == (26.0, 34.0)
        assert 0.0 <= p.gas <= 1.0 and 0.0 <= p.brake <= 1.0
        assert 0 <= p.gear <= 7
        assert 20.0 < p.fuel <= 30.0
        assert p.current_max_rpm == 7000 and 0 < p.rpm < 8000
        assert all(99.0 < wear <= 100.0 for wear in p.tyre_wear)
        assert all(20.0 < temp < 120.0 for temp in p.tyre_core_temp)
        assert list(p.brake_temp) == [26.0] * 4
        assert p.brake_bias == pytest.approx(0.64)
        # Two values from different ends of the area that must agree.
        speed = sum(v * v for v in p.local_velocity) ** 0.5 * 3.6
        assert speed == pytest.approx(p.speed_kmh, abs=1.0)


def test_the_first_copies_have_no_physics_yet(copies) -> None:
    """The game shows "live" before it writes the physics, so its zeros aren't values."""
    empty = [at for at, _header, (p, _g) in copies if p.air_temp == 0]
    assert empty[0] == 0.0
    assert 0.1 < empty[-1] < 0.3


def test_sector_time_comes_with_the_sector(copies) -> None:
    changes = [
        (before[2].graphics, after[2].graphics)
        for before, after in pairwise(copies)
        if after[2].graphics.current_sector != before[2].graphics.current_sector
    ]
    assert [after.current_sector for _before, after in changes] == [1, 2]
    done = 0
    for before, after in changes:
        done += after.last_sector_time_ms
        # The game shows the new sector one change (about 6 ms) after the line.
        assert before.current_time_ms - 10 < done <= after.current_time_ms


def test_pit_and_off_track(copies) -> None:
    box = [g.is_in_pit for _at, _header, (_p, g) in copies]
    lane = [g.is_in_pit_lane for _at, _header, (_p, g) in copies]
    assert box == sorted(box, reverse=True) and set(box) == {0, 1}
    assert lane == sorted(lane, reverse=True) and sum(lane) > sum(box)
    off = [at for at, _header, (p, _g) in copies if p.tyres_out == 4]
    assert 2.0 < off[-1] - off[0] < 3.0


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def test_assists_of_the_test_drive(files) -> None:
    a = parse_assists(files[ASSISTS_INI])
    assert (a.abs, a.traction_control, a.stability_control) == (2, 2, 50)
    assert (a.auto_shifter, a.auto_clutch, a.auto_blip) == (0, 1, 1)
    assert (a.auto_brake, a.ideal_line) == (0, 0)
    assert [is_on(v) for v in (a.auto_shifter, a.auto_clutch, a.abs, None)] == [
        False,
        True,
        None,
        None,
    ]


def test_race_settings_of_the_test_drive(files) -> None:
    r = parse_race(files[RACE_INI])
    assert (r.track, r.track_layout, r.car) == ("mugello", None, "ks_porsche_panamera")
    assert (r.cars, r.ai_level, r.penalties, r.online) == (1, 98, 0, 0)
    assert (r.air_temp, r.road_temp, r.weather) == (26, 34, "4_mid_clear")
    assert r.allowed_tyres_out == -1
    assert [(s.name, s.type, s.duration_minutes) for s in r.sessions] == [("Practice", 1, 0)]


@pytest.mark.parametrize(
    "content", [b"", b"\0\xff\xfe", b"[ASSISTS]", b"ABS=1", b"[ASSISTS]\nABS="]
)
def test_settings_that_cannot_be_read_are_not_known(content: bytes) -> None:
    assert parse_assists(content) is None
    assert parse_race(content) is None


def test_a_missing_or_strange_assist_is_none_and_never_zero() -> None:
    a = parse_assists(
        b"\xef\xbb\xbf[assists]\r\nabs = 1 ; note\r\nTRACTION_CONTROL=on\r\nrubbish\r\n"
        b"STABILITY_CONTROL=0.5\r\nAUTO_BLIP=0\r\nAUTO_BLIP=1\r\nAUTO_BRAKE=nan\r\n"
    )
    assert (a.abs, a.stability_control) == (1, 0.5)
    assert a.traction_control is a.auto_blip is a.auto_brake is a.auto_clutch is None


def test_a_saved_file_reads_back_as_it_is() -> None:
    raw = pack_ac_header(AC_FILE, 1, 0.0, 0) + pack_file("cfg/x.ini", b"\0\r\n\xff")
    assert FileCodec.decode(raw) == ("cfg/x.ini", b"\0\r\n\xff")
    with pytest.raises(ValueError):
        FileCodec.decode(raw[: HEADER_SIZE + 5])


def test_anonymous_settings_keep_everything_else() -> None:
    before = b"[RACE]\r\nMODEL=a\r\n[REMOTE]\r\nNAME=x\r\nGUID=1\r\n[CAR_1]\r\nDRIVER_NAME=y\r\nSKIN=s\r\n[WEATHER]\r\nNAME=w"
    after = b"[RACE]\r\nMODEL=a\r\n[REMOTE]\r\nNAME=\r\nGUID=\r\n[CAR_1]\r\nDRIVER_NAME=\r\nSKIN=s\r\n[WEATHER]\r\nNAME=w"
    assert anonymous_race_ini(before) == after


# --------------------------------------------------------------------------------------
# The whole test drive, only on the computer that has it
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    if not (TEST_DRIVE / "drive1.bin").exists() or not EXPECTED.exists():
        pytest.skip("the recorded test drive isn't on this computer")
    return convert(TEST_DRIVE, tmp_path_factory.mktemp("ac-recordings"))


def laps_of(path: Path) -> list[dict]:
    laps, sectors, before = [], [], None
    for _at, _header, raw in of_type(path, AC_COPY):
        now = CopyCodec.decode(raw).graphics
        if before is not None:
            finished = now.completed_laps > before.completed_laps
            if finished or now.current_sector != before.current_sector:
                sectors.append(now.last_sector_time_ms)
            if finished:
                laps.append({"time": now.last_time_ms, "sectors": sectors})
                sectors = []
        before = now
    return laps


def test_the_whole_drive_gives_the_times_of_the_game(converted) -> None:
    expected = json.loads(EXPECTED.read_text("utf-8"))["drives"]
    found = [{"laps": laps_of(path)} for path in converted.paths]
    assert found == expected
    assert [len(drive["laps"]) for drive in found] == [2, 1]
    for drive in found:
        for lap in drive["laps"]:
            assert sum(lap["sectors"]) == lap["time"]

    [result] = json.loads((TEST_DRIVE / "race_out.json").read_text("utf-8"))["sessions"]
    [last] = result["laps"]
    assert found[1]["laps"] == [{"time": last["time"], "sectors": last["sectors"]}]


def test_the_whole_drive_has_the_records_of_the_design(converted) -> None:
    missing = 0
    for path, drive in zip(converted.paths, DRIVE_NUMBERS, strict=True):
        assert path.name.endswith(f"_{drive}.f1raw")
        kinds = [decode_header(r.payload).packet_id for r in iter_records(path)]
        assert kinds[:5] == [AC_STATE, *[AC_FILE] * 4]
        assert set(kinds[5:]) == {AC_COPY}

        rows = [(at, h, CopyCodec.decode(raw).graphics) for at, h, raw in of_type(path, AC_COPY)]
        assert {h.session_uid for _at, h, _g in rows} == {drive}
        assert (rows[0][1].frame_identifier, rows[0][1].session_time) == (1, 0.0)
        paused = [row for row in rows if row[2].status == STATUS_PAUSE]
        assert paused
        for (at, h, g), (next_at, next_h, next_g) in pairwise(rows):
            steps = next_h.frame_identifier - h.frame_identifier
            if g.status == next_g.status == STATUS_PAUSE:
                assert (steps, next_h.session_time) == (0, h.session_time)
                assert next_at - at == pytest.approx(1.0, abs=0.02)
            elif g.status == next_g.status == STATUS_LIVE:
                assert next_at - at == pytest.approx(steps * 0.016, abs=1e-6)
                # Equal if only the physics changed in between.
                assert next_h.session_time >= h.session_time
                missing += steps - 1
    assert missing == converted.missed


# --------------------------------------------------------------------------------------
# The offsets of the debug file
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("area", "offsets"),
    [
        (Physics, {"fuel": 12, "acc_g": 44, "tyre_wear": 120, "tyre_core_temp": 152, "heading": 208, "car_damage": 224, "tyres_out": 244, "ride_height": 268, "air_temp": 288, "engine_brake": 316, "drs_enabled": 344, "brake_temp": 348, "tyre_temp_inner": 368, "tyre_contact_point": 420, "brake_bias": 564, "current_max_rpm": 588}),
        (Graphics, {"current_time": 12, "completed_laps": 132, "last_time_ms": 144, "session_time_left": 152, "is_in_pit": 160, "last_sector_time_ms": 168, "tyre_compound": 176, "replay_time_multiplier": 244, "normalized_position": 248, "flag": 268, "is_in_pit_lane": 276, "surface_grip": 280, "is_esc_menu_visible": 300}),
        (Static, {"ac_version": 30, "car_model": 68, "track": 134, "player_nick": 332, "sector_count": 400, "max_fuel": 416, "aid_stability": 484, "has_drs": 496, "track_length": 520, "track_configuration": 524, "ers_max_j": 592, "car_skin": 604, "pit_window_end": 680}),
    ],
)  # fmt: skip
def test_offsets(area, offsets) -> None:
    assert {name: getattr(area, name).offset for name in offsets} == offsets


@pytest.mark.skipif(os.name != "nt", reason="needs Windows shared memory")
def test_a_reader_sees_the_recording_through_the_stand_in_game() -> None:
    """The stand-in is only useful if it shows the same bytes as the game did."""
    from tests.ac_game import AcGame, play_recording
    from tests.unit.test_ac_game import read_area

    with AcGame(f"rdc_test_play_{os.getpid()}") as game:
        play_recording(game, SLICE, speed=1000)
        *_, (_at, _header, raw) = of_type(SLICE, AC_COPY)
        seen = read_area(f"{game.prefix}_physics", 592) + read_area(f"{game.prefix}_graphics", 304)
        assert seen == raw[HEADER_SIZE + 4 :]
