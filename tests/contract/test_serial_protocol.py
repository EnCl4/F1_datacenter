"""Feature 004 -- the wheel serial codec against specs/004-live-wheel-feed/contracts/serial-protocol.md.

The pinned example bytes are the contract's worked example. If they change, either the
encoder broke or the contract changed; both need a human decision, so the test fails.
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from rdc.live.frames import (
    CAR_MORE_SIZE,
    CAR_SIZE,
    EXAMPLE_FAST,
    EXAMPLE_SEQ,
    EXAMPLE_SESSION,
    FAST_SIZE,
    SESSION_SIZE,
    TYPE_BUTTON,
    TYPE_CAR,
    TYPE_FAST,
    TYPE_LOG,
    TYPE_SESSION,
    CarFrame,
    FastFrame,
    SessionFrame,
    StreamDecoder,
    WheelData,
    WheelMessage,
    crc16_ccitt_false,
    decode_payload,
    encode,
)

EXAMPLE_BYTES = bytes.fromhex(
    "F1 DC 01 01 23 00 07 00 61 0C 00 03 B6 00 76 2A "
    "46 04 00 02 03 05 12 A1 00 00 38 01 00 00 47 18 "
    "01 00 01 37 08 01 03 00 00 00 39 1C 6A"
)

NO_SESSION_FAST = FastFrame(
    session_active=False,
    drs_open=False,
    drs_available=False,
    pit_limiter=False,
    in_pit=False,
    lap_counts=False,
    delta_valid=False,
    data_age_ms=None,
    gear=None,
    speed_kph=None,
    rpm=None,
    rev_pct=None,
    rev_leds=None,
    position=None,
    lap=None,
    total_laps=None,
    lap_time_ms=None,
    delta_ms=None,
    predicted_ms=None,
    reference=0,
    lap_distance_m=None,
    sector=None,
)

WHEEL_FULL = WheelData(
    inner_c=102, surface_c=95, brake_c=640, wear_pct=38, status=1, pressure_psi=27.5
)
WHEEL_NONE = WheelData(
    inner_c=None, surface_c=None, brake_c=None, wear_pct=None, status=None, pressure_psi=None
)

CAR_FULL = CarFrame(
    session_active=True,
    race=True,
    wheels=(WHEEL_FULL, WHEEL_FULL, WHEEL_NONE, WHEEL_FULL),
    fuel_laps=12.37,
    fuel_kg=41.2,
    battery_pct=64,
    ers_mode=3,
    gap_ahead_ms=1450,
    gap_ahead_trend=1,
    gap_behind_ms=None,
    gap_behind_trend=0,
    tyre_compound=2,
    tyre_age_laps=9,
    engine_temp_c=124,
    warnings=6,
    corner_cutting_warnings=5,
    penalties_s=3,
    unserved_drive_through=1,
    unserved_stop_go=0,
)

SESSION_FULL = SessionFrame(
    session_active=True, track_id=16, session_type=10, track_name="Interlagos"
)


def _payload(frame_bytes: bytes) -> bytes:
    return frame_bytes[8:-2]


def _reframe(frame_bytes: bytes, *, version: int | None = None, msg_type: int | None = None) -> bytes:
    """Rewrite VERSION or TYPE and recompute the CRC, so the frame is well formed."""
    raw = bytearray(frame_bytes)
    if version is not None:
        raw[2] = version
    if msg_type is not None:
        raw[3] = msg_type
    body = bytes(raw[2:-2])
    raw[-2:] = crc16_ccitt_false(body).to_bytes(2, "little")
    return bytes(raw)


def _decode_all(data: bytes) -> list[tuple[int, int, object]]:
    return StreamDecoder().feed(data)


# --- sizes, CRC, framing ------------------------------------------------------


def test_payload_sizes() -> None:
    assert FAST_SIZE == 35
    assert CAR_SIZE == 59
    assert SESSION_SIZE == 28


def test_full_frame_size_is_header_payload_crc() -> None:
    assert len(encode(EXAMPLE_FAST, 0)) == 8 + 35 + 2
    assert len(encode(CAR_FULL, 0)) == 8 + 59 + 2
    assert len(encode(SESSION_FULL, 0)) == 8 + 28 + 2
    assert len(encode(WheelMessage(type=TYPE_LOG, payload=b"hi"), 0)) == 8 + 2 + 2


def test_crc_check_value() -> None:
    assert crc16_ccitt_false(b"123456789") == 0x29B1


def test_example_frame_matches_pinned_bytes() -> None:
    assert encode(EXAMPLE_FAST, EXAMPLE_SEQ) == EXAMPLE_BYTES


def test_example_flags_are_0x61() -> None:
    assert _payload(encode(EXAMPLE_FAST, EXAMPLE_SEQ))[0] == 0x61


@pytest.mark.parametrize(
    ("field", "bit"),
    [
        ("session_active", 0),
        ("drs_open", 1),
        ("drs_available", 2),
        ("pit_limiter", 3),
        ("in_pit", 4),
        ("lap_counts", 5),
        ("delta_valid", 6),
    ],
)
def test_fast_flag_bits_match_contract(field: str, bit: int) -> None:
    frame = replace(NO_SESSION_FAST, **{field: True})
    assert _payload(encode(frame, 0))[0] == 1 << bit


def test_fast_flag_fields_sit_at_the_end() -> None:
    payload = _payload(encode(EXAMPLE_FAST, 0))
    assert payload[30] == 3 and payload[31] == 0 and payload[32:34] == b"\x00\x00"
    payload = _payload(encode(NO_SESSION_FAST, 0))
    assert payload[30] == 0xFF and payload[31] == 0xFF and payload[32:34] == b"\xff\xff"


def test_appended_car_fields_sit_after_the_original_52_bytes() -> None:
    """FR-023: fields appended 2026-12-18 must not move anything firmware already reads."""
    payload = _payload(encode(CAR_FULL, 0))
    assert payload[51] == 0  # the old reserved byte stays where it was
    assert payload[52:54] == (124).to_bytes(2, "little")
    assert list(payload[54:59]) == [6, 5, 3, 1, 0]
    none = _payload(encode(replace(CAR_FULL, engine_temp_c=None, warnings=None), 0))
    assert none[52:54] == b"\xff\xff" and none[54] == 0xFF


def test_brake_bias_is_the_last_fast_byte() -> None:
    assert _payload(encode(EXAMPLE_FAST, 0))[34] == 57
    assert _payload(encode(NO_SESSION_FAST, 0))[34] == 0xFF


def test_longer_payloads_from_a_newer_pc_are_still_decoded() -> None:
    """Fields are only ever appended: an older receiver ignores the extra bytes."""
    from rdc.live.frames import decode_payload

    payload = _payload(encode(EXAMPLE_FAST, 0)) + b"\x99\x98"
    assert decode_payload(TYPE_FAST, payload) == EXAMPLE_FAST
    assert decode_payload(TYPE_FAST, payload[:20]) is None


def test_car_game_byte_is_zero_for_f1_23() -> None:
    assert _payload(encode(CAR_FULL, 0))[51] == 0


def test_session_game_byte_is_zero_for_f1_23() -> None:
    assert _payload(encode(SESSION_FULL, 0))[3] == 0


def test_seq_is_little_endian_and_wraps() -> None:
    assert encode(EXAMPLE_FAST, 0x1234)[6:8] == b"\x34\x12"
    assert encode(EXAMPLE_FAST, 65536 + 5)[6:8] == b"\x05\x00"


# --- round trips ---------------------------------------------------------------


def test_fast_round_trip_all_fields_set() -> None:
    frame = replace(EXAMPLE_FAST, drs_open=True, drs_available=True, pit_limiter=True,
                    in_pit=True, reference=2, gear=-1, delta_ms=-2500)
    msg_type, seq, decoded = _decode_all(encode(frame, 42))[0]
    assert (msg_type, seq) == (TYPE_FAST, 42)
    assert decoded == frame


def test_fast_round_trip_example() -> None:
    msg_type, seq, decoded = _decode_all(EXAMPLE_BYTES)[0]
    assert (msg_type, seq) == (TYPE_FAST, EXAMPLE_SEQ)
    assert decoded == EXAMPLE_FAST


def test_fast_round_trip_no_session() -> None:
    (msg_type, _, decoded), = _decode_all(encode(NO_SESSION_FAST, 1))
    assert msg_type == TYPE_FAST
    assert decoded == NO_SESSION_FAST


def test_car_round_trip() -> None:
    msg_type, seq, decoded = _decode_all(encode(CAR_FULL, 9))[0]
    assert (msg_type, seq) == (TYPE_CAR, 9)
    assert isinstance(decoded, CarFrame)
    assert decoded.wheels == CAR_FULL.wheels
    assert decoded.gap_behind_ms is None
    assert decoded.fuel_laps == pytest.approx(12.37)
    assert decoded.fuel_kg == pytest.approx(41.2)
    assert decoded.wheels[0].pressure_psi == pytest.approx(27.5)
    assert (decoded.engine_temp_c, decoded.warnings, decoded.corner_cutting_warnings,
            decoded.penalties_s, decoded.unserved_drive_through, decoded.unserved_stop_go) == (
        124, 6, 5, 3, 1, 0)


def test_session_round_trip() -> None:
    msg_type, _, decoded = _decode_all(encode(SESSION_FULL, 3))[0]
    assert msg_type == TYPE_SESSION
    assert decoded == SESSION_FULL


def test_session_unknown_track_is_minus_one_not_none() -> None:
    frame = replace(SESSION_FULL, track_id=-1, session_type=None, track_name="")
    decoded = _decode_all(encode(frame, 0))[0][2]
    assert decoded.track_id == -1
    assert decoded.session_type is None
    assert decoded.track_name == ""


def test_session_name_is_truncated_and_ascii_safe() -> None:
    frame = replace(SESSION_FULL, track_name="Autódromo José Carlos Pace 2026 Grand Prix")
    decoded = _decode_all(encode(frame, 0))[0][2]
    assert decoded.track_name == "Aut?dromo Jos? Carlos Pa"  # 24 bytes, non-ASCII -> '?'


def test_wheel_message_round_trip() -> None:
    for msg_type, payload in ((TYPE_BUTTON, b"\x03\x01"), (TYPE_LOG, b"firmware says hi")):
        frame = WheelMessage(type=msg_type, payload=payload)
        got_type, _, decoded = _decode_all(encode(frame, 5))[0]
        assert got_type == msg_type
        assert decoded == frame


def test_wheel_message_type_out_of_range_is_rejected() -> None:
    with pytest.raises(ValueError):
        encode(WheelMessage(type=0x42, payload=b""), 0)


def test_unknown_pc_type_decodes_to_none() -> None:
    assert decode_payload(0x05, b"") is None


def test_wrong_payload_size_decodes_to_none() -> None:
    assert decode_payload(TYPE_FAST, b"\x00" * 30) is None


# --- sentinels and clamping -----------------------------------------------------


def test_fast_none_writes_sentinels_at_each_offset() -> None:
    payload = _payload(encode(NO_SESSION_FAST, 0))
    assert payload[1:3] == b"\xFF\xFF"  # data_age u16
    assert payload[3] == 0x7F  # gear i8
    assert payload[4:6] == b"\xFF\xFF"  # speed
    assert payload[6:8] == b"\xFF\xFF"  # rpm
    assert payload[8] == 0xFF  # rev_pct
    assert payload[9:11] == b"\xFF\xFF"  # rev_leds
    assert payload[11] == 0xFF  # position
    assert payload[12] == 0xFF  # lap
    assert payload[13] == 0xFF  # total_laps
    assert payload[14:18] == b"\xFF\xFF\xFF\xFF"  # lap_time
    assert payload[18:22] == b"\xFF\xFF\xFF\x7F"  # delta i32
    assert payload[22:26] == b"\xFF\xFF\xFF\xFF"  # predicted
    assert payload[27:29] == b"\xFF\xFF"  # lap_distance
    assert payload[29] == 0xFF  # sector


def test_car_none_writes_sentinels() -> None:
    payload = _payload(encode(replace(CAR_FULL, fuel_laps=None, fuel_kg=None,
                                      battery_pct=None, ers_mode=None, gap_ahead_ms=None,
                                      tyre_compound=None, tyre_age_laps=None,
                                      wheels=(WHEEL_NONE,) * 4), 0))
    assert payload[1] == 0xFF and payload[2] == 0xFF  # surface, core of FL
    assert payload[3:5] == b"\xFF\xFF"  # brake
    assert payload[33:35] == b"\xFF\x7F"  # fuel_laps i16
    assert payload[35:37] == b"\xFF\xFF"  # fuel_kg
    assert payload[37] == 0xFF  # battery
    assert payload[38] == 0xFF  # ers
    assert payload[39:43] == b"\xFF\xFF\xFF\xFF"  # gap ahead
    assert payload[49] == 0xFF  # compound
    assert payload[50] == 0xFF  # tyre age


def test_car_all_none_decodes_to_none() -> None:
    frame = replace(CAR_FULL, fuel_laps=None, fuel_kg=None, battery_pct=None, ers_mode=None,
                    gap_ahead_ms=None, gap_behind_ms=None, tyre_compound=None,
                    tyre_age_laps=None, wheels=(WHEEL_NONE,) * 4)
    decoded = _decode_all(encode(frame, 0))[0][2]
    assert decoded == frame


def test_session_none_writes_sentinels() -> None:
    payload = _payload(encode(replace(SESSION_FULL, track_id=None, session_type=None), 0))
    assert payload[1] == 0x7F
    assert payload[2] == 0xFF


def test_speed_clamps_below_sentinel() -> None:
    frame = replace(EXAMPLE_FAST, speed_kph=70000)
    decoded = _decode_all(encode(frame, 0))[0][2]
    assert decoded.speed_kph == 65534
    assert _payload(encode(frame, 0))[4:6] == b"\xFE\xFF"


def test_negative_unsigned_clamps_to_zero() -> None:
    decoded = _decode_all(encode(replace(EXAMPLE_FAST, rpm=-5, lap=-1), 0))[0][2]
    assert decoded.rpm == 0
    assert decoded.lap == 0


def test_i8_gear_clamps_into_range() -> None:
    assert _decode_all(encode(replace(EXAMPLE_FAST, gear=200), 0))[0][2].gear == 126
    assert _decode_all(encode(replace(EXAMPLE_FAST, gear=-500), 0))[0][2].gear == -128


def test_i32_delta_clamps_below_sentinel() -> None:
    decoded = _decode_all(encode(replace(EXAMPLE_FAST, delta_ms=2**40), 0))[0][2]
    assert decoded.delta_ms == 2**31 - 2
    decoded = _decode_all(encode(replace(EXAMPLE_FAST, delta_ms=-(2**40)), 0))[0][2]
    assert decoded.delta_ms == -(2**31)


def test_u8_uses_no_sentinel_value_even_at_max() -> None:
    decoded = _decode_all(encode(replace(EXAMPLE_FAST, rev_pct=255), 0))[0][2]
    assert decoded.rev_pct == 0xFE


def test_negative_fuel_laps_round_trip() -> None:
    for laps in (-1.5, -0.37, 0.0):
        frame = replace(CAR_FULL, fuel_laps=laps)
        decoded = _decode_all(encode(frame, 0))[0][2]
        assert decoded.fuel_laps == pytest.approx(laps, abs=0.005)


def test_fuel_laps_clamps_below_sentinel() -> None:
    decoded = _decode_all(encode(replace(CAR_FULL, fuel_laps=1e9), 0))[0][2]
    assert decoded.fuel_laps == pytest.approx(327.66)


def test_pressure_scales_and_clamps() -> None:
    wheel = replace(WHEEL_FULL, pressure_psi=1e6)
    decoded = _decode_all(encode(replace(CAR_FULL, wheels=(wheel,) * 4), 0))[0][2]
    assert decoded.wheels[0].pressure_psi == pytest.approx(6553.4)


def test_wheel_status_and_wear_clamp() -> None:
    wheel = replace(WHEEL_FULL, wear_pct=300, status=255)
    decoded = _decode_all(encode(replace(CAR_FULL, wheels=(wheel,) * 4), 0))[0][2]
    assert decoded.wheels[0].wear_pct == 0xFE
    assert decoded.wheels[0].status == 0xFE


def test_wheel_order_is_fl_fr_rl_rr_on_the_wire() -> None:
    cold = replace(WHEEL_FULL, inner_c=10)
    hot = replace(WHEEL_FULL, inner_c=200)
    frame = replace(CAR_FULL, wheels=(cold, hot, cold, hot))
    payload = _payload(encode(frame, 0))
    assert payload[1] == 10 and payload[9] == 200 and payload[17] == 10 and payload[25] == 200


# --- StreamDecoder ---------------------------------------------------------------


def test_decodes_frames_split_one_byte_at_a_time() -> None:
    stream = encode(EXAMPLE_FAST, 7) + encode(CAR_FULL, 8) + encode(SESSION_FULL, 9)
    decoder = StreamDecoder()
    out: list[tuple[int, int, object]] = []
    for i in range(len(stream)):
        out.extend(decoder.feed(stream[i : i + 1]))
    assert [(t, s) for t, s, _ in out] == [(TYPE_FAST, 7), (TYPE_CAR, 8), (TYPE_SESSION, 9)]
    assert out[0][2] == EXAMPLE_FAST
    assert decoder.frames_ok == 3


def test_decodes_frame_split_at_every_boundary() -> None:
    for cut in range(1, len(EXAMPLE_BYTES)):
        decoder = StreamDecoder()
        out = decoder.feed(EXAMPLE_BYTES[:cut]) + decoder.feed(EXAMPLE_BYTES[cut:])
        assert [s for _, s, _ in out] == [EXAMPLE_SEQ], cut


def test_recovers_after_random_garbage() -> None:
    rng = random.Random(0x0F1DC)
    for _ in range(20):
        garbage = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 300)))
        stream = garbage + encode(EXAMPLE_FAST, 7) + encode(SESSION_FULL, 8)
        out = _decode_all(stream)
        assert [(t, s) for t, s, _ in out][-2:] == [(TYPE_FAST, 7), (TYPE_SESSION, 8)]


def test_recovers_after_fake_sync_with_huge_length() -> None:
    stream = b"\x00\xF1\xDC\x01\x01\xFF\xFF\x00\x00" + encode(EXAMPLE_FAST, 7)
    decoder = StreamDecoder()
    out = decoder.feed(stream)
    assert [s for _, s, _ in out] == [7]
    assert decoder.bytes_discarded >= 1


def test_bad_crc_drops_one_frame_and_decodes_next() -> None:
    corrupted = bytearray(encode(EXAMPLE_FAST, 1))
    corrupted[12] ^= 0x04  # one flipped payload bit
    decoder = StreamDecoder()
    out = decoder.feed(bytes(corrupted) + encode(EXAMPLE_FAST, 2))
    assert [s for _, s, _ in out] == [2]
    assert decoder.frames_bad_crc == 1
    assert decoder.frames_ok == 1


def test_wrong_version_is_skipped_and_next_decodes() -> None:
    bad_version = _reframe(encode(EXAMPLE_FAST, 1), version=9)
    decoder = StreamDecoder()
    out = decoder.feed(bad_version + encode(SESSION_FULL, 2))
    assert [(t, s) for t, s, _ in out] == [(TYPE_SESSION, 2)]
    assert decoder.frames_skipped == 1
    assert decoder.frames_bad_crc == 0


def test_unknown_type_is_skipped_and_next_decodes() -> None:
    unknown = _reframe(encode(EXAMPLE_FAST, 1), msg_type=0x05)
    decoder = StreamDecoder()
    out = decoder.feed(unknown + encode(EXAMPLE_FAST, 2))
    assert [s for _, s, _ in out] == [2]
    assert decoder.frames_skipped == 1


def test_length_over_max_is_rejected_without_stalling() -> None:
    oversized = b"\xF1\xDC\x01\x01" + (513).to_bytes(2, "little") + b"\x00\x00" + b"\x00" * 600
    decoder = StreamDecoder()
    out = decoder.feed(oversized + encode(EXAMPLE_FAST, 4))
    assert [s for _, s, _ in out] == [4]
    assert decoder.bytes_discarded >= 1


def test_partial_frame_waits_for_more_bytes() -> None:
    decoder = StreamDecoder()
    assert decoder.feed(EXAMPLE_BYTES[:20]) == []
    assert [s for _, s, _ in decoder.feed(EXAMPLE_BYTES[20:])] == [EXAMPLE_SEQ]


def test_wheel_to_pc_frame_is_decoded_as_wheel_message() -> None:
    frame = WheelMessage(type=TYPE_BUTTON, payload=b"\x01\x01")
    out = _decode_all(encode(frame, 1))
    assert out == [(TYPE_BUTTON, 1, frame)]


def test_wheel_protocol_doc_contains_example_bytes() -> None:
    from pathlib import Path

    from rdc.live.protocol_doc import example_hex

    doc = Path(__file__).resolve().parents[2] / "docs" / "wheel-protocol.md"
    assert doc.is_file()
    assert example_hex() in doc.read_text(encoding="utf-8")


def test_the_protocol_page_is_what_the_contract_says() -> None:
    """``rdc wheel example --write-doc`` was run after the last change."""
    from pathlib import Path

    from rdc.live.protocol_doc import render

    doc = Path(__file__).resolve().parents[2] / "docs" / "wheel-protocol.md"
    assert doc.read_text(encoding="utf-8") == render()


# --- the games after F1 23 (spec 013, wheel-interface.md, sections 3 and 4) -------

AC_CAR = replace(
    CAR_FULL, game=1, fuel_laps=-0.62, fuel_kg=None, fuel_l=41.3, fuel_range_laps=12.37,
    grip_pct=96, surfaces_c=((71, 91, 61), (72, 93, None), (73, 93, 63), (74, 95, 64)),
    tyre_code="M", air_c=-4, track_c=34, car_has=3,
)  # fmt: skip
NOTHING_MORE = dict.fromkeys(
    ("fuel_l", "fuel_range_laps", "grip_pct", "surfaces_c", "tyre_code", "air_c", "track_c",
     "car_has")
)  # fmt: skip


def test_the_example_of_assetto_corsa() -> None:
    """The last lines of wheel-interface.md."""
    assert encode(EXAMPLE_SESSION, EXAMPLE_SEQ) == bytes.fromhex(
        "F1 DC 01 03 1C 00 07 00 01 7F 0A 01 4D 75 67 65"
        "6C 6C 6F 00 00 00 00 00 00 00 00 00 00 00 00 00"
        "00 00 00 00 6B 91"
    )


def test_the_new_values_of_car_are_at_their_places() -> None:
    payload = _payload(encode(AC_CAR, 0))
    assert len(payload) == CAR_MORE_SIZE == 83 and len(encode(AC_CAR, 0)) == 93
    assert payload[51] == 1
    assert payload[59:61] == (413).to_bytes(2, "little")
    assert payload[61:63] == (1237).to_bytes(2, "little")
    assert payload[63] == 96
    assert list(payload[64:76]) == [71, 91, 61, 72, 93, 0xFF, 73, 93, 63, 74, 95, 64]
    assert payload[76:80] == b"M\0\0\0"
    assert (payload[80], payload[81], payload[82]) == (256 - 4, 34, 3)
    # Everything that F1 23 has stays where it is.
    assert payload[:51] + payload[52:59] == (
        _payload(encode(replace(AC_CAR, game=0), 0))[:51]
        + _payload(encode(replace(AC_CAR, game=0), 0))[52:]
    )


def test_f1_23_gets_none_of_the_new_bytes() -> None:
    assert encode(replace(AC_CAR, game=0), 3) == encode(
        replace(AC_CAR, game=0, **NOTHING_MORE), 3
    )
    assert len(_payload(encode(replace(AC_CAR, game=0), 3))) == 59


@pytest.mark.parametrize("game", [1, 2, 200, 255])
@pytest.mark.parametrize("more", [{}, NOTHING_MORE])
def test_the_new_values_are_read_again(game: int, more: dict) -> None:
    """R2.13 and R2.14."""
    frame = replace(AC_CAR, game=game, **more)
    decoded = _decode_all(encode(frame, 9))[0][2]
    assert replace(decoded, fuel_laps=None) == replace(frame, fuel_laps=None)
    session = replace(SESSION_FULL, game=game)
    assert _decode_all(encode(session, 9))[0][2] == session


def test_a_new_value_that_isnt_known_is_never_zero() -> None:
    payload = _payload(encode(replace(AC_CAR, **NOTHING_MORE), 0))
    assert payload[59:] == b"\xff" * 17 + b"\0" * 4 + b"\x7f\x7f\xff"


def test_a_new_value_is_available_if_all_its_bytes_are_there() -> None:
    """Section 4: if a frame is shorter than a field needs, that field is not available."""
    payload, full = _payload(encode(AC_CAR, 0)), _decode_all(encode(AC_CAR, 0))[0][2]
    ends = {"fuel_l": 61, "fuel_range_laps": 63, "grip_pct": 64, "tyre_code": 80, "air_c": 81,
            "track_c": 82, "car_has": 83}  # fmt: skip
    for size in range(CAR_SIZE, CAR_MORE_SIZE + 4):
        got = decode_payload(TYPE_CAR, (payload + b"\x01\x02\x03")[:size])
        for name, end in ends.items():
            assert getattr(got, name) == (getattr(full, name) if size >= end else None), size
        values = [v for tyre in got.surfaces_c or ((None,) * 3,) * 4 for v in tyre]
        wanted = [v for tyre in AC_CAR.surfaces_c for v in tyre]
        assert values == [v if size >= 65 + i else None for i, v in enumerate(wanted)], size
        assert (got.game, got.tyre_age_laps) == (1, 9)
    assert decode_payload(TYPE_CAR, payload[: CAR_SIZE - 1]) is None


def test_new_values_out_of_range_stay_below_the_sentinel() -> None:
    frame = replace(AC_CAR, fuel_l=1e9, fuel_range_laps=1e9, grip_pct=300, air_c=127, track_c=-999,
                    tyre_code="ABCDE", surfaces_c=((400, -3, 0),) * 4)  # fmt: skip
    got = _decode_all(encode(frame, 0))[0][2]
    assert (got.fuel_l, got.fuel_range_laps, got.grip_pct) == (6553.4, 655.34, 254)
    assert (got.air_c, got.track_c, got.tyre_code) == (126, -128, "ABCD")
    assert got.surfaces_c == ((254, 0, 0),) * 4
