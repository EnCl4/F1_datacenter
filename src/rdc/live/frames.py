"""Binary serial-frame codec for the steering-wheel link (contract: serial-protocol.md, v1).

The PC and the ESP32 wheel exchange length-prefixed, CRC-protected frames over a USB
serial line. This module is the PC side of that contract and nothing else: it turns
dataclasses into bytes and bytes back into dataclasses. It never looks at the game, the
serial port or the clock, so the same bytes can be checked by the firmware team, by the
pinned example in the tests, and by the decoder below.

Two rules shape the whole file:

* Unavailable is a sentinel, never zero (FR-008). Python ``None`` means "not known"; the
  encoder writes the sentinel for the field's type and the decoder turns it back into
  ``None``. A real value can therefore never be mistaken for "no data".
* Every encoded value is clamped into its field's valid range before it is packed. A
  speed of 70 000 km/h is sent as 65534, not as 0xFFFF, which would silently read as
  "unavailable" on the wheel. Clamping is also what keeps the codec from raising on
  out-of-range game data in the middle of a race.

The decoder resynchronises on the sync word after any corruption, so a bad frame costs
exactly one frame and the stream recovers at the next valid one.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

# --- framing -----------------------------------------------------------------

SYNC = b"\xF1\xDC"
VERSION = 1
HEADER_SIZE = 8
CRC_SIZE = 2
MAX_LENGTH = 512

TYPE_FAST = 0x01
TYPE_CAR = 0x02
TYPE_SESSION = 0x03
TYPE_BUTTON = 0x81
TYPE_LOG = 0x82

WHEEL_ORDER = ("fl", "fr", "rl", "rr")

# --- sentinels ("unavailable") -------------------------------------------------

U8_NA = 0xFF
I8_NA = 0x7F
U16_NA = 0xFFFF
I16_NA = 0x7FFF
U32_NA = 0xFFFFFFFF
I32_NA = 0x7FFFFFFF


@dataclass(frozen=True, slots=True)
class _Int:
    """A field's valid range and its sentinel. The range excludes the sentinel."""

    lo: int
    hi: int
    na: int


_U8 = _Int(0, U8_NA - 1, U8_NA)
_I8 = _Int(-128, I8_NA - 1, I8_NA)
_U16 = _Int(0, U16_NA - 1, U16_NA)
_I16 = _Int(-32768, I16_NA - 1, I16_NA)
_U32 = _Int(0, U32_NA - 1, U32_NA)
_I32 = _Int(-(2**31), I32_NA - 1, I32_NA)


def _enc(value: float | None, field: _Int, scale: int = 1) -> int:
    """Scale, round and clamp a value into its field; None becomes the sentinel."""
    if value is None:
        return field.na
    return min(max(round(value * scale), field.lo), field.hi)


def _dec(raw: int, field: _Int, scale: int = 1) -> int | float | None:
    """Turn a raw field back into a value; the sentinel becomes None."""
    if raw == field.na:
        return None
    return raw if scale == 1 else raw / scale


def _enc_req(value: int, field: _Int) -> int:
    """A required (never-None) integer field, clamped but without a sentinel."""
    return min(max(int(value), field.lo), field.hi)


# --- CRC ---------------------------------------------------------------------


def crc16_ccitt_false(data: bytes) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, no final XOR."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


# --- struct layouts (all little-endian, no padding) ---------------------------

_HEADER = struct.Struct("<2sBBHH")  # SYNC, VERSION, TYPE, LENGTH, SEQ
_CRC = struct.Struct("<H")

_FAST = struct.Struct("<BHbHHBHBBBIiIBHBBBHB")  # 35 bytes
_WHEEL = struct.Struct("<BBHBBH")  # 8 bytes: inner, surface, brake, wear, status, pressure
_CAR_HEAD = struct.Struct("<B")  # flags
_CAR_TAIL = struct.Struct("<hHBBIBIBBBB")  # fuel, battery .. tyre age, game
_CAR_EXTRA = struct.Struct("<HBBBBB")  # engine temp, warnings .. unserved stop-go (appended)
#: Fuel in litres, its range in laps, grip, tyre surfaces, tyre code, air, track, what the car has.
#: Only for the games after F1 23 (spec 013, wheel-interface.md, section 4).
_CAR_MORE = struct.Struct("<HHB12s4sbbB")
_SESSION = struct.Struct("<BbBB24s")  # 28 bytes

FAST_SIZE = _FAST.size
CAR_SIZE = _CAR_HEAD.size + _WHEEL.size * 4 + _CAR_TAIL.size + _CAR_EXTRA.size
CAR_MORE_SIZE = CAR_SIZE + _CAR_MORE.size
SESSION_SIZE = _SESSION.size

assert FAST_SIZE == 35
assert CAR_SIZE == 59
assert CAR_MORE_SIZE == 83
assert SESSION_SIZE == 28

# --- payload dataclasses -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FastFrame:
    """PC -> wheel, every game telemetry tick. Payload 35 bytes."""

    session_active: bool
    drs_open: bool
    drs_available: bool
    pit_limiter: bool
    in_pit: bool
    lap_counts: bool
    delta_valid: bool
    data_age_ms: int | None
    gear: int | None
    speed_kph: int | None
    rpm: int | None
    rev_pct: int | None
    rev_leds: int | None
    position: int | None
    lap: int | None
    total_laps: int | None
    lap_time_ms: int | None
    delta_ms: int | None
    predicted_ms: int | None
    reference: int
    lap_distance_m: int | None
    sector: int | None
    #: The flag the game shows this car: 0 none, 1 green, 2 blue, 3 yellow.
    fia_flag: int | None = None
    #: 0 none, 1 safety car, 2 virtual safety car, 3 formation lap.
    safety_car: int | None = None
    #: Metres to the next yellow marshal zone ahead; 0 inside one; None if there is none.
    yellow_ahead_m: int | None = None
    #: Front brake bias, % (the game's frontBrakeBias). In FAST so the dial feels instant.
    brake_bias_pct: int | None = None


@dataclass(frozen=True, slots=True)
class WheelData:
    """One tyre/brake corner, 8 bytes inside a CAR frame."""

    inner_c: int | None  # the game's tyre inner (carcass) temperature: the one that matters
    surface_c: int | None
    brake_c: int | None
    wear_pct: int | None
    status: int | None
    pressure_psi: float | None


@dataclass(frozen=True, slots=True)
class CarFrame:
    """PC -> wheel, 5 times per second during a session. Payload 59 bytes for F1 23, and 83 for
    the games after it."""

    session_active: bool
    race: bool
    wheels: tuple[WheelData, WheelData, WheelData, WheelData]
    fuel_laps: float | None
    fuel_kg: float | None
    battery_pct: int | None
    ers_mode: int | None
    gap_ahead_ms: int | None
    gap_ahead_trend: int
    gap_behind_ms: int | None
    gap_behind_trend: int
    tyre_compound: int | None
    tyre_age_laps: int | None
    # Appended 2026-12-18 (FR-023): engine temperature and race-control counters.
    engine_temp_c: int | None = None
    warnings: int | None = None  # all warnings this session
    corner_cutting_warnings: int | None = None
    penalties_s: int | None = None  # time penalties to be added, seconds
    unserved_drive_through: int | None = None
    unserved_stop_go: int | None = None
    #: 0 F1 23, 1 Assetto Corsa. With 0, nothing below is sent.
    game: int = 0
    fuel_l: float | None = None
    fuel_range_laps: float | None = None
    grip_pct: int | None = None
    #: Inside, middle and outside of each tyre. FL, FR, RL, RR.
    surfaces_c: tuple[tuple[int | None, int | None, int | None], ...] | None = None
    #: At most 4 characters, such as "M".
    tyre_code: str | None = None
    air_c: int | None = None
    track_c: int | None = None
    #: bit 0: DRS, bit 1: a battery (ERS or KERS).
    car_has: int | None = None


@dataclass(frozen=True, slots=True)
class SessionFrame:
    """PC -> wheel, on session change and every 2 seconds. Payload 28 bytes."""

    session_active: bool
    track_id: int | None
    session_type: int | None
    track_name: str
    #: 0 F1 23, 1 Assetto Corsa. It counts only while the session is active.
    game: int = 0


@dataclass(frozen=True, slots=True)
class WheelMessage:
    """Wheel -> PC, type 0x80-0xFF. The PC logs these and acts on nothing in v1."""

    type: int
    payload: bytes


# --- worked example (contract, "Worked example") -------------------------------

EXAMPLE_FAST = FastFrame(
    session_active=True,
    drs_open=False,
    drs_available=False,
    pit_limiter=False,
    in_pit=False,
    lap_counts=True,
    delta_valid=True,
    data_age_ms=12,
    gear=3,
    speed_kph=182,
    rpm=10870,
    rev_pct=70,
    rev_leds=0x0004,
    position=2,
    lap=3,
    total_laps=5,
    lap_time_ms=41234,
    delta_ms=312,
    predicted_ms=71751,
    reference=1,
    lap_distance_m=2103,
    sector=1,
    fia_flag=3,
    safety_car=0,
    yellow_ahead_m=0,
    brake_bias_pct=57,
)
#: A race at Mugello in Assetto Corsa (wheel-interface.md, section 9).
EXAMPLE_SESSION = SessionFrame(
    session_active=True, track_id=None, session_type=10, track_name="Mugello", game=1
)
EXAMPLE_SEQ = 7

# --- encoding ----------------------------------------------------------------


def _encode_fast(f: FastFrame) -> bytes:
    flags = (
        int(f.session_active)
        | int(f.drs_open) << 1
        | int(f.drs_available) << 2
        | int(f.pit_limiter) << 3
        | int(f.in_pit) << 4
        | int(f.lap_counts) << 5
        | int(f.delta_valid) << 6
    )
    return _FAST.pack(
        flags,
        _enc(f.data_age_ms, _U16),
        _enc(f.gear, _I8),
        _enc(f.speed_kph, _U16),
        _enc(f.rpm, _U16),
        _enc(f.rev_pct, _U8),
        _enc(f.rev_leds, _U16),
        _enc(f.position, _U8),
        _enc(f.lap, _U8),
        _enc(f.total_laps, _U8),
        _enc(f.lap_time_ms, _U32),
        _enc(f.delta_ms, _I32),
        _enc(f.predicted_ms, _U32),
        _enc_req(f.reference, _U8),
        _enc(f.lap_distance_m, _U16),
        _enc(f.sector, _U8),
        _enc(f.fia_flag, _U8),
        _enc(f.safety_car, _U8),
        _enc(f.yellow_ahead_m, _U16),
        _enc(f.brake_bias_pct, _U8),
    )


def _encode_wheel(w: WheelData) -> bytes:
    return _WHEEL.pack(
        _enc(w.inner_c, _U8),
        _enc(w.surface_c, _U8),
        _enc(w.brake_c, _U16),
        _enc(w.wear_pct, _U8),
        _enc(w.status, _U8),
        _enc(w.pressure_psi, _U16, scale=10),
    )


def _encode_car(f: CarFrame) -> bytes:
    if len(f.wheels) != 4:
        raise ValueError(f"CAR frame needs exactly 4 wheels, got {len(f.wheels)}")
    flags = int(f.session_active) | int(f.race) << 1
    payload = b"".join(
        (
            _CAR_HEAD.pack(flags),
            *(_encode_wheel(w) for w in f.wheels),
            _CAR_TAIL.pack(
                _enc(f.fuel_laps, _I16, scale=100),
                _enc(f.fuel_kg, _U16, scale=10),
                _enc(f.battery_pct, _U8),
                _enc(f.ers_mode, _U8),
                _enc(f.gap_ahead_ms, _U32),
                _enc_req(f.gap_ahead_trend, _U8),
                _enc(f.gap_behind_ms, _U32),
                _enc_req(f.gap_behind_trend, _U8),
                _enc(f.tyre_compound, _U8),
                _enc(f.tyre_age_laps, _U8),
                _enc_game(f.game),
            ),
            _CAR_EXTRA.pack(
                _enc(f.engine_temp_c, _U16),
                _enc(f.warnings, _U8),
                _enc(f.corner_cutting_warnings, _U8),
                _enc(f.penalties_s, _U8),
                _enc(f.unserved_drive_through, _U8),
                _enc(f.unserved_stop_go, _U8),
            ),
        )
    )
    return payload + _encode_car_more(f) if f.game else payload


def _encode_car_more(f: CarFrame) -> bytes:
    surfaces = f.surfaces_c or ((None,) * 3,) * 4
    return _CAR_MORE.pack(
        _enc(f.fuel_l, _U16, scale=10),
        _enc(f.fuel_range_laps, _U16, scale=100),
        _enc(f.grip_pct, _U8),
        bytes(_enc(value, _U8) for tyre in surfaces for value in tyre),
        (f.tyre_code or "").encode("ascii", "replace")[:4],
        _enc(f.air_c, _I8),
        _enc(f.track_c, _I8),
        _enc(f.car_has, _U8),
    )


def _enc_game(game: int) -> int:
    """Every number is one of a game: this byte has no sentinel."""
    return min(max(game, 0), 0xFF)


def _encode_session(f: SessionFrame) -> bytes:
    name = f.track_name.encode("ascii", "replace")[:24]
    return _SESSION.pack(
        int(f.session_active),
        _enc(f.track_id, _I8),
        _enc(f.session_type, _U8),
        _enc_game(f.game),
        name,
    )


def encode(frame: FastFrame | CarFrame | SessionFrame | WheelMessage, seq: int) -> bytes:
    """Build one complete frame: sync, header, payload, CRC (little-endian)."""
    if isinstance(frame, FastFrame):
        msg_type, payload = TYPE_FAST, _encode_fast(frame)
    elif isinstance(frame, CarFrame):
        msg_type, payload = TYPE_CAR, _encode_car(frame)
    elif isinstance(frame, SessionFrame):
        msg_type, payload = TYPE_SESSION, _encode_session(frame)
    elif isinstance(frame, WheelMessage):
        if not 0x80 <= frame.type <= 0xFF:
            raise ValueError(f"wheel message type must be 0x80-0xFF, got {frame.type:#x}")
        msg_type, payload = frame.type, bytes(frame.payload)
    else:
        raise TypeError(f"cannot encode {type(frame).__name__}")

    if len(payload) > MAX_LENGTH:
        raise ValueError(f"payload of {len(payload)} bytes exceeds MAX_LENGTH {MAX_LENGTH}")

    header = _HEADER.pack(SYNC, VERSION, msg_type, len(payload), seq & 0xFFFF)
    # CRC covers VERSION through the end of PAYLOAD: everything after the sync word.
    crc = crc16_ccitt_false(header[2:] + payload)
    return header + payload + _CRC.pack(crc)


# --- decoding ----------------------------------------------------------------


def _decode_fast(payload: bytes) -> FastFrame:
    (
        flags,
        data_age,
        gear,
        speed,
        rpm,
        rev_pct,
        rev_leds,
        position,
        lap,
        total_laps,
        lap_time,
        delta,
        predicted,
        reference,
        lap_distance,
        sector,
        fia_flag,
        safety_car,
        yellow_ahead,
        brake_bias,
    ) = _FAST.unpack(payload[:FAST_SIZE])
    return FastFrame(
        session_active=bool(flags & 0x01),
        drs_open=bool(flags & 0x02),
        drs_available=bool(flags & 0x04),
        pit_limiter=bool(flags & 0x08),
        in_pit=bool(flags & 0x10),
        lap_counts=bool(flags & 0x20),
        delta_valid=bool(flags & 0x40),
        data_age_ms=_dec(data_age, _U16),
        gear=_dec(gear, _I8),
        speed_kph=_dec(speed, _U16),
        rpm=_dec(rpm, _U16),
        rev_pct=_dec(rev_pct, _U8),
        rev_leds=_dec(rev_leds, _U16),
        position=_dec(position, _U8),
        lap=_dec(lap, _U8),
        total_laps=_dec(total_laps, _U8),
        lap_time_ms=_dec(lap_time, _U32),
        delta_ms=_dec(delta, _I32),
        predicted_ms=_dec(predicted, _U32),
        reference=reference,
        lap_distance_m=_dec(lap_distance, _U16),
        sector=_dec(sector, _U8),
        fia_flag=_dec(fia_flag, _U8),
        safety_car=_dec(safety_car, _U8),
        yellow_ahead_m=_dec(yellow_ahead, _U16),
        brake_bias_pct=_dec(brake_bias, _U8),
    )


def _decode_wheel(raw: bytes) -> WheelData:
    inner, surface, brake, wear, status, pressure = _WHEEL.unpack(raw)
    return WheelData(
        inner_c=_dec(inner, _U8),
        surface_c=_dec(surface, _U8),
        brake_c=_dec(brake, _U16),
        wear_pct=_dec(wear, _U8),
        status=_dec(status, _U8),
        pressure_psi=_dec(pressure, _U16, scale=10),
    )


def _decode_car(payload: bytes) -> CarFrame:
    flags = payload[0]
    wheels = tuple(
        _decode_wheel(payload[1 + i * _WHEEL.size : 1 + (i + 1) * _WHEEL.size]) for i in range(4)
    )
    (
        fuel_laps,
        fuel_kg,
        battery,
        ers_mode,
        gap_ahead,
        gap_ahead_trend,
        gap_behind,
        gap_behind_trend,
        compound,
        tyre_age,
        game,
    ) = _CAR_TAIL.unpack_from(payload, 1 + _WHEEL.size * 4)
    engine, warnings, cc_warnings, penalties, drive_through, stop_go = _CAR_EXTRA.unpack_from(
        payload, 1 + _WHEEL.size * 4 + _CAR_TAIL.size
    )
    return CarFrame(
        session_active=bool(flags & 0x01),
        race=bool(flags & 0x02),
        wheels=wheels,  # type: ignore[arg-type]
        fuel_laps=_dec(fuel_laps, _I16, scale=100),
        fuel_kg=_dec(fuel_kg, _U16, scale=10),
        battery_pct=_dec(battery, _U8),
        ers_mode=_dec(ers_mode, _U8),
        gap_ahead_ms=_dec(gap_ahead, _U32),
        gap_ahead_trend=gap_ahead_trend,
        gap_behind_ms=_dec(gap_behind, _U32),
        gap_behind_trend=gap_behind_trend,
        tyre_compound=_dec(compound, _U8),
        tyre_age_laps=_dec(tyre_age, _U8),
        engine_temp_c=_dec(engine, _U16),
        warnings=_dec(warnings, _U8),
        corner_cutting_warnings=_dec(cc_warnings, _U8),
        penalties_s=_dec(penalties, _U8),
        unserved_drive_through=_dec(drive_through, _U8),
        unserved_stop_go=_dec(stop_go, _U8),
        game=game,
        **_decode_car_more(payload[CAR_SIZE:CAR_MORE_SIZE]),
    )


#: The ends of the fields that were added at the end of CAR, and the same bytes without a value.
_MORE_ENDS = (0, 2, 4, 5, *range(6, 18), 21, 22, 23, 24)
_MORE_NA = _CAR_MORE.pack(U16_NA, U16_NA, U8_NA, b"\xff" * 12, b"", I8_NA, I8_NA, U8_NA)


def _decode_car_more(raw: bytes) -> dict[str, object]:
    """A field that isn't there as a whole isn't available."""
    there = max(end for end in _MORE_ENDS if end <= len(raw))
    fuel, fuel_range, grip, surfaces, code, air, track, has = _CAR_MORE.unpack(
        raw[:there] + _MORE_NA[there:]
    )
    values = [_dec(value, _U8) for value in surfaces]
    return {
        "fuel_l": _dec(fuel, _U16, scale=10),
        "fuel_range_laps": _dec(fuel_range, _U16, scale=100),
        "grip_pct": _dec(grip, _U8),
        "surfaces_c": None
        if set(values) == {None}
        else tuple(tuple(values[i : i + 3]) for i in range(0, 12, 3)),
        "tyre_code": code.rstrip(b"\0").decode("ascii", "replace") or None,
        "air_c": _dec(air, _I8),
        "track_c": _dec(track, _I8),
        "car_has": _dec(has, _U8),
    }


def _decode_session(payload: bytes) -> SessionFrame:
    flags, track_id, session_type, game, name = _SESSION.unpack(payload)
    return SessionFrame(
        session_active=bool(flags & 0x01),
        track_id=_dec(track_id, _I8),
        session_type=_dec(session_type, _U8),
        track_name=name.split(b"\x00", 1)[0].decode("ascii", "replace"),
        game=game,
    )


def decode_payload(
    msg_type: int, payload: bytes
) -> FastFrame | CarFrame | SessionFrame | WheelMessage | None:
    """Decode one payload by type. None means the frame is skipped, not an error.

    New fields are only ever appended, so a payload LONGER than this version knows is
    decoded and its extra bytes ignored. A shorter one is None: it is not this layout.
    """
    if msg_type == TYPE_FAST:
        return _decode_fast(payload) if len(payload) >= FAST_SIZE else None
    if msg_type == TYPE_CAR:
        return _decode_car(payload) if len(payload) >= CAR_SIZE else None
    if msg_type == TYPE_SESSION:
        return _decode_session(payload[:SESSION_SIZE]) if len(payload) >= SESSION_SIZE else None
    if 0x80 <= msg_type <= 0xFF:
        return WheelMessage(type=msg_type, payload=bytes(payload))
    return None


# --- stream decoder ------------------------------------------------------------


class StreamDecoder:
    """Turns a byte stream into frames, resynchronising after any corruption.

    Implements the contract's receiving algorithm exactly. Partial frames are kept
    between ``feed`` calls, so the caller may split the stream at any byte boundary.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        self.frames_ok = 0
        self.frames_bad_crc = 0
        self.frames_skipped = 0
        self.bytes_discarded = 0

    def feed(self, data: bytes) -> list[tuple[int, int, object]]:
        """Consume bytes; return (type, seq, decoded) for each complete valid frame."""
        self._buf.extend(data)
        out: list[tuple[int, int, object]] = []
        buf = self._buf

        while True:
            start = buf.find(SYNC)
            if start == -1:
                # Keep a trailing 0xF1: it may be the first half of a sync word.
                keep = 1 if buf[-1:] == SYNC[:1] else 0
                self.bytes_discarded += len(buf) - keep
                del buf[: len(buf) - keep]
                break
            if start:
                self.bytes_discarded += start
                del buf[:start]

            if len(buf) < HEADER_SIZE:
                break
            length = int.from_bytes(buf[4:6], "little")
            if length > MAX_LENGTH:
                self._discard_one()
                continue

            total = HEADER_SIZE + length + CRC_SIZE
            if len(buf) < total:
                break

            body = bytes(buf[2 : total - CRC_SIZE])
            expected = int.from_bytes(buf[total - CRC_SIZE : total], "little")
            if crc16_ccitt_false(body) != expected:
                self.frames_bad_crc += 1
                self._discard_one()
                continue

            version, msg_type = buf[2], buf[3]
            seq = int.from_bytes(buf[6:8], "little")
            payload = bytes(buf[HEADER_SIZE : HEADER_SIZE + length])
            del buf[:total]

            if version != VERSION:
                self.frames_skipped += 1
                continue
            decoded = decode_payload(msg_type, payload)
            if decoded is None:
                self.frames_skipped += 1
                continue
            self.frames_ok += 1
            out.append((msg_type, seq, decoded))

        return out

    def _discard_one(self) -> None:
        del self._buf[:1]
        self.bytes_discarded += 1
