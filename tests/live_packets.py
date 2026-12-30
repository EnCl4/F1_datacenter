"""Made-up packets for the tests of the live page, packed with the layouts of the codecs.

The codecs themselves are tested on real bytes; here the race is made up, so that the right
answers are known.
"""

from __future__ import annotations

from collections.abc import Iterator

from f1dc.wire.f1_2023.car_damage import CarDamageCodec
from f1dc.wire.f1_2023.car_status import CarStatusCodec
from f1dc.wire.f1_2023.car_telemetry import CarTelemetryCodec
from f1dc.wire.f1_2023.event import EventCodec
from f1dc.wire.f1_2023.lap_data import LapDataCodec
from f1dc.wire.f1_2023.motion import MotionCodec
from f1dc.wire.f1_2023.participants import ParticipantsCodec
from f1dc.wire.f1_2023.session import FORECAST_OFFSET, MARSHAL_ZONES_OFFSET, SessionCodec
from f1dc.wire.f1_2023.session_history import SessionHistoryCodec
from f1dc.wire.f1_2023.tyre_sets import TyreSetsCodec
from f1dc.wire.header import HEADER, MAX_CARS

UID = 7
LENGTH = 5000
RACE, TRIAL, QUALIFYING, PRACTICE = 10, 13, 5, 1


def header(pid: int, t: float, *, uid: int = UID, me: int = 0, format_: int = 2023) -> bytes:
    frame = max(1, round(t * 60))
    return HEADER.pack(format_, 23, 1, 18, 1, pid, uid, t, frame, frame, me, 255)


def _cars(codec, items: dict[int, tuple], empty: tuple) -> bytes:
    return b"".join(codec.ITEM.pack(*items.get(i, empty)) for i in range(codec.ITEM_COUNT))


def lap_data(t: float, cars: dict[int, dict], **head) -> bytes:
    def item(car: dict) -> tuple:
        lap, metre = car["lap"], car["metre"]
        s1, s2 = car.get("s1", 0), car.get("s2", 0)
        return (
            car.get("last_ms", 0), car.get("clock_ms", 0),
            s1 % 60000, s1 // 60000, s2 % 60000, s2 // 60000, 0, 0,
            metre, car.get("total", (lap - 1) * LENGTH + metre), 0.0,
            car.get("pos", 1), lap, car.get("pit", 0), car.get("stops", 0),
            car.get("sector", 0), car.get("invalid", 0), car.get("penalty_s", 0),
            car.get("cuts", 0), car.get("cuts", 0), 0, 0, 1,
            car.get("driver", 4), car.get("result", 2), 0, 0, 0, 0,
        )

    empty = (0,) * 8 + (0.0,) * 3 + (0,) * 18
    return (header(2, t, **head) + _cars(LapDataCodec, {i: item(c) for i, c in cars.items()}, empty)
            + b"\xff\xff")


def session(t: float, *, type_: int = RACE, safety_car: int = 0, weather: int = 0,
            zones: list[tuple[float, int]] = (), forecast: list[tuple] = (), approx: int = 0,
            window: tuple[int, int, int] = (0, 0, 0), laps: int = 50, track: int = 3,
            **head) -> bytes:
    import struct

    body = SessionCodec.BODY.pack(
        weather, 30, 20, laps, LENGTH, type_, track, 0, 0, 0, 80, 0, 0, 255, 1, len(zones),
        safety_car, 0, len(forecast), approx, 90, 1, 1, 1, *window,
        *(0,) * 9, 0, 0, 0, *(0,) * 8)
    out = bytearray(header(1, t, **head) + body)
    for i, zone in enumerate(zones):
        struct.pack_into("<fb", out, MARSHAL_ZONES_OFFSET + 5 * i, *zone)
    for i, (kind, minutes, then, rain) in enumerate(forecast):
        struct.pack_into("<BBBbbbbB", out, FORECAST_OFFSET + 8 * i,
                         kind, minutes, then, 30, 2, 20, 2, rain)
    return bytes(out)


def status(t: float, tyres: dict[int, tuple[int, int]], *, battery: float = 0.0,
           used: float = 0.0, gained: tuple[float, float] = (0.0, 0.0), fuel: float = 0.0,
           limiter: int = 0, mode: int = 0, **head) -> bytes:
    """``tyres``: car -> type and age."""
    def item(type_: int, age: int) -> tuple:
        return (0, 0, 0, 55, limiter, 50.0, 110.0, fuel, 13000, 3000, 9, 0, 0,
                type_, type_, age, 0, 0.0, 0.0, battery, mode, *gained, used, 0)

    items = {i: item(*tyre) for i, tyre in tyres.items()}
    return header(7, t, **head) + _cars(CarStatusCodec, items, item(0, 0))


def telemetry(t: float, car: int = 0, *, inner=(1, 2, 3, 4), pressure=(1.0, 2.0, 3.0, 4.0),
              brakes=(10, 20, 30, 40), engine: int = 110, **head) -> bytes:
    """Wheels in the order of the game: rear left, rear right, front left, front right."""
    item = (200, 1.0, 0.0, 0.0, 0, 5, 11000, 0, 50, 0, *brakes, 90, 90, 90, 90, *inner, engine,
            *pressure, 0, 0, 0, 0)
    empty = (0, 0.0, 0.0, 0.0, *(0,) * 19, *(0.0,) * 4, *(0,) * 4)
    return (header(6, t, **head) + _cars(CarTelemetryCodec, {car: item}, empty)
            + CarTelemetryCodec.TRAILER.pack(255, 255, 0))


def damage(t: float, car: int = 0, *, wear=(1.0, 2.0, 3.0, 4.0), brakes=(0, 0, 0, 0),
           parts: tuple = (0,) * 18, **head) -> bytes:
    item = (*wear, 9, 9, 9, 9, *brakes, *parts)
    empty = (*(0.0,) * 4, *(0,) * 26)
    return header(10, t, **head) + _cars(CarDamageCodec, {car: item}, empty)


def history(t: float, car: int, laps: list[tuple], **head) -> bytes:
    """``laps``: time and sectors in ms and, when not valid, False."""
    def item(lap: tuple) -> bytes:
        ms, s1, s2, s3, valid = (*lap, True)[:5]
        sectors = (part for s in (s1, s2, s3) for part in (s % 60000, s // 60000))
        return SessionHistoryCodec.LAP_ITEM.pack(ms, *sectors, 15 if valid else 0)

    body = b"".join(map(item, laps)).ljust(SessionHistoryCodec.LAP_ITEM.size * 100, b"\0")
    return (header(11, t, **head) + SessionHistoryCodec.HEAD.pack(car, len(laps), 0, 0, 0, 0, 0)
            + body + b"\0" * 24)


def participants(t: float, names: dict[int, tuple[str, int]], active: int, **head) -> bytes:
    items = {i: (1, 0, 0, 0, 0, number, 0, name.encode(), 0, 0, 0)
             for i, (name, number) in names.items()}
    empty = (0,) * 7 + (b"",) + (0,) * 3
    return header(4, t, **head) + bytes([active]) + _cars(ParticipantsCodec, items, empty)


def tyre_sets(t: float, car: int, sets: list[tuple], fitted: int = 0, **head) -> bytes:
    """``sets``: type, wear, available, laps left, ms slower than the fitted set."""
    items = {i: (s[0], s[0], s[1], s[2], 0, s[3], s[3], s[4], int(i == fitted))
             for i, s in enumerate(sets)}
    return (header(12, t, **head) + bytes([car]) + _cars(TyreSetsCodec, items, (0,) * 9)
            + bytes([fitted]))


def event(t: float, code: str, detail: bytes = b"", **head) -> bytes:
    return header(3, t, **head) + EventCodec.BODY.pack(code.encode(), detail)


def penalty(t: float, type_: int, car: int, seconds: int = 255, **head) -> bytes:
    return event(t, "PENA", bytes([type_, 27, car, 255, seconds, 1, 0]), **head)


def motion(t: float, places: dict[int, tuple[float, float]], **head) -> bytes:
    items = {i: (x, 0.0, z, *(0.0,) * 3, *(0,) * 6, *(0.0,) * 6) for i, (x, z) in places.items()}
    empty = (*(0.0,) * 6, *(0,) * 6, *(0.0,) * 6)
    return header(0, t, **head) + _cars(MotionCodec, items, empty)


def times(start: float, end: float, step: float = 0.05) -> Iterator[float]:
    for i in range(round((end - start) / step) + 1):
        yield start + i * step


assert MAX_CARS == 22
