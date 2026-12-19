"""Regenerate the real-frame examples in docs/wheel-packets.txt.

The hand-written part of that file (link, rates, field tables, ESP32 code) is edited
directly. This tool rewrites only the measured stream statistics and section 6, the real
frames decoded byte by byte, so the examples always come from the encoder itself.

    python tools/wheel_packets_doc.py [--data-dir C:/F1Data]

Needs the reference race (Interlagos, 2026-09-04) in the data directory's raw logs and the
committed safety-car slice tests/fixtures/flags_slice.f1raw.
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

from f1dc.capture.rawlog import iter_records
from f1dc.config import Paths
from f1dc.ingest.compress import open_raw
from f1dc.live.engine import LiveEngine
from f1dc.live.frames import TYPE_CAR, TYPE_FAST, TYPE_SESSION, crc16_ccitt_false, decode_payload
from f1dc.live.reference import make_provider
from f1dc.live.replay import replay

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "wheel-packets.txt"
FLAGS_SLICE = ROOT / "tests" / "fixtures" / "flags_slice.f1raw"
REFERENCE_LOG = "2026-09-04T14-11-23_15975277775803518192.f1raw.zst"
FIRST_SAMPLE = "--- A."

FAST = [(0, "B", "flags"), (1, "H", "data_age_ms"), (3, "b", "gear"), (4, "H", "speed_kph"),
        (6, "H", "rpm"), (8, "B", "rev_pct"), (9, "H", "rev_leds"), (11, "B", "position"),
        (12, "B", "lap"), (13, "B", "total_laps"), (14, "I", "lap_time_ms"),
        (18, "i", "delta_ms"), (22, "I", "predicted_ms"), (26, "B", "reference"),
        (27, "H", "lap_distance_m"), (29, "B", "sector"), (30, "B", "fia_flag"),
        (31, "B", "safety_car"), (32, "H", "yellow_ahead_m"), (34, "B", "brake_bias_pct")]
WHEEL = [(0, "B", "inner_c"), (1, "B", "surface_c"), (2, "H", "brake_c"), (4, "B", "wear_pct"),
         (5, "B", "status"), (6, "H", "pressure_x10")]
CAR = ([(0, "B", "flags")]
       + [(1 + 8 * w + o, f, f"{n}.{name}")
          for w, n in enumerate(("FL", "FR", "RL", "RR")) for o, f, name in WHEEL]
       + [(33, "h", "fuel_laps_x100"), (35, "H", "fuel_kg_x10"), (37, "B", "battery_pct"),
          (38, "B", "ers_mode"), (39, "I", "gap_ahead_ms"), (43, "B", "gap_ahead_trend"),
          (44, "I", "gap_behind_ms"), (48, "B", "gap_behind_trend"), (49, "B", "tyre_compound"),
          (50, "B", "tyre_age_laps"), (51, "B", "reserved"), (52, "H", "engine_temp_c"),
          (54, "B", "warnings"), (55, "B", "corner_cutting_warnings"), (56, "B", "penalties_s"),
          (57, "B", "unserved_drive_through"), (58, "B", "unserved_stop_go")])
SESSION = [(0, "B", "flags"), (1, "b", "track_id"), (2, "B", "session_type"),
           (3, "B", "reserved"), (4, "24s", "track_name")]
TABLES = {TYPE_FAST: FAST, TYPE_CAR: CAR, TYPE_SESSION: SESSION}
TYPE_NAMES = {TYPE_FAST: "FAST", TYPE_CAR: "CAR", TYPE_SESSION: "SESSION"}
NA = {"B": 0xFF, "b": 0x7F, "H": 0xFFFF, "h": 0x7FFF, "I": 0xFFFFFFFF, "i": 0x7FFFFFFF}
FLAG_BITS = {TYPE_FAST: ["session active", "DRS open", "DRS available", "pit limiter",
                         "in pit lane", "lap counts", "delta valid"],
             TYPE_CAR: ["session active", "race"], TYPE_SESSION: ["session active"]}
TRENDS = {0: "unknown", 1: "closing", 2: "stable", 3: "growing"}
ENUMS = {"reference": {0: "none", 1: "this session's best lap", 2: "best comparable past lap"},
         "ers_mode": {0: "none", 1: "medium", 2: "hotlap", 3: "overtake"},
         "gap_ahead_trend": TRENDS, "gap_behind_trend": TRENDS,
         "tyre_compound": {0: "soft", 1: "medium", 2: "hard", 3: "intermediate", 4: "wet"},
         "status": {0: "cold", 1: "in range", 2: "hot"},
         "sector": {0: "sector 1", 1: "sector 2", 2: "sector 3"},
         "fia_flag": {0: "none", 1: "GREEN", 2: "BLUE", 3: "YELLOW"},
         "safety_car": {0: "none", 1: "SAFETY CAR", 2: "VIRTUAL SAFETY CAR", 3: "formation lap"}}


def mmss(ms: int) -> str:
    return f"{ms // 60000}:{ms % 60000 / 1000:06.3f}"


def meaning(name: str, fmt: str, v, typ: int) -> str:
    short = name.split(".")[-1]
    if fmt != "24s" and v == NA[fmt] and short != "reserved":
        return "UNAVAILABLE (sentinel)"
    if short == "flags":
        on = [n for b, n in enumerate(FLAG_BITS[typ]) if v >> b & 1]
        return f"0b{v:08b}: " + (", ".join(on) if on else "nothing set")
    if short in ENUMS:
        return ENUMS[short].get(v, "?")
    text = {
        "track_name": lambda: repr(v.rstrip(b"\0").decode("ascii")),
        "lap_time_ms": lambda: f"{v} ms = {mmss(v)}",
        "predicted_ms": lambda: f"{v} ms = {mmss(v)}",
        "delta_ms": lambda: (f"{v:+d} ms = {v / 1000:+.3f} s "
                             f"({'behind' if v > 0 else 'ahead of'} the reference)"),
        "gap_ahead_ms": lambda: f"{v / 1000:.3f} s",
        "gap_behind_ms": lambda: f"{v / 1000:.3f} s",
        "pressure_x10": lambda: f"{v / 10:.1f} psi",
        "fuel_laps_x100": lambda: f"{v / 100:.2f} laps of fuel left",
        "fuel_kg_x10": lambda: f"{v / 10:.1f} kg",
        "gear": lambda: {-1: "reverse", 0: "neutral"}.get(v, str(v)),
        "rev_leds": lambda: f"0b{v:015b} (LEDs lit: {bin(v).count('1')})",
        "data_age_ms": lambda: f"{v} ms since the last game packet",
        "yellow_ahead_m": lambda: ("inside a yellow zone" if v == 0
                                   else f"yellow zone starts {v} m ahead"),
        "brake_bias_pct": lambda: f"{v} % front",
        "penalties_s": lambda: f"+{v} s to be added",
    }
    if short in text:
        return text[short]()
    if short in ("surface_c", "inner_c", "brake_c", "engine_temp_c"):
        return f"{v} °C"
    return str(v)


def hexdump(b: bytes, indent: str = "    ") -> str:
    return "\n".join(indent + " ".join(f"{x:02X}" for x in b[k:k + 16])
                     for k in range(0, len(b), 16))


def split_frames(stream: bytes) -> list[tuple[int, int, bytes, int]]:
    """Split the byte stream by its own headers and check every CRC, independently of the
    project's StreamDecoder, as a cross-check of it."""
    frames, i = [], 0
    while i < len(stream):
        assert stream[i:i + 2] == b"\xF1\xDC", i
        _ver, typ, length, seq = struct.unpack_from("<BBHH", stream, i + 2)
        frame = stream[i:i + 8 + length + 2]
        crc = struct.unpack_from("<H", frame, len(frame) - 2)[0]
        assert crc16_ccitt_false(frame[2:-2]) == crc, f"CRC at {i}"
        frames.append((typ, seq, frame, i))
        i += len(frame)
    return frames


def describe(title: str, frame_info, note: str | None = None) -> str:
    typ, seq, frame, at = frame_info
    payload = frame[8:-2]
    assert decode_payload(typ, payload) is not None
    out = [f"--- {title} ---", f"Stream offset {at}, {len(frame)} bytes on the wire:",
           hexdump(frame), "", "  Header:",
           "    [0..1]  F1 DC          sync",
           f"    [2]     {frame[2]:02X}             version {frame[2]}",
           f"    [3]     {frame[3]:02X}             type 0x{typ:02X} ({TYPE_NAMES[typ]})",
           f"    [4..5]  {frame[4]:02X} {frame[5]:02X}          payload length {len(payload)}",
           f"    [6..7]  {frame[6]:02X} {frame[7]:02X}          seq {seq}"]
    if note:
        out.append(f"  ({note})")
    out.append("  Payload (offsets relative to the payload start = wire byte 8):")
    for off, fmt, name in TABLES[typ]:
        size = struct.calcsize("<" + fmt)
        (v,) = struct.unpack_from("<" + fmt, payload, off)
        raw = " ".join(f"{x:02X}" for x in payload[off:off + size])
        if fmt == "24s":
            raw = raw[:23] + " ..."
        out.append(f"    {off:>3}  {fmt:>3}  {name:<24} {raw:<14} {meaning(name, fmt, v, typ)}")
    crc = struct.unpack_from("<H", frame, len(frame) - 2)[0]
    out += [f"  CRC: {frame[-2]:02X} {frame[-1]:02X}  -> 0x{crc:04X} (CRC-16/CCITT-FALSE over "
            f"wire bytes 2..{len(frame) - 3}, sent low byte first)", ""]
    return "\n".join(out)


def pick(frames, typ: int, pred):
    for f in frames:
        if f[0] == typ and pred(decode_payload(typ, f[2][8:-2])):
            return f
    raise LookupError(f"no {TYPE_NAMES[typ]} frame matches")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=Path(r"C:\F1Data"))
    args = parser.parse_args()
    paths = Paths(args.data_dir)
    log = paths.raw_dir / REFERENCE_LOG

    stream = bytearray()
    replay(log, stream.extend, LiveEngine(make_provider(paths)), speed=0)
    frames = split_frames(bytes(stream))
    with open_raw(log) as fh:
        stamps = [r.timestamp for r in iter_records(fh)]
    duration = stamps[-1] - stamps[0]

    sc_stream = bytearray()
    replay(FLAGS_SLICE, sc_stream.extend, speed=0)
    sc_frames = split_frames(bytes(sc_stream))

    samples = "\n".join([
        describe("A. FAST: the first frame of the session (lap 1, leaving the grid)",
                 pick(frames, TYPE_FAST, lambda f: f.session_active and f.lap == 1)),
        describe("B. FAST mid-lap: lap 3, sector 2, with a live delta",
                 pick(frames, TYPE_FAST, lambda f: f.session_active and f.lap == 3
                      and (f.lap_distance_m or 0) > 2000 and f.delta_valid)),
        describe("C. CAR: tyres, fuel, battery, gaps, engine and race-control counters",
                 pick(frames, TYPE_CAR, lambda f: f.session_active and f.gap_ahead_ms
                      and f.gap_behind_ms and f.gap_ahead_trend in (1, 3) and f.warnings)),
        describe("D. SESSION", pick(frames, TYPE_SESSION, lambda f: f.session_active)),
        describe("E. FAST with no session running (sent 5 times a second)",
                 pick(frames, TYPE_FAST, lambda f: not f.session_active)),
        describe("F. FAST under the safety car with a yellow flag",
                 pick(sc_frames, TYPE_FAST, lambda f: f.session_active and f.safety_car == 1
                      and f.fia_flag == 3 and f.speed_kph),
                 note="from a different race: 2026-10-23, lap 3; "
                      "your car is nearly stopped inside the yellow zone"),
    ])

    counts = {t: sum(1 for f in frames if f[0] == t) for t in TABLES}
    lines = DOC.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("  Bytes sent:"):
            lines[i] = (f"  Bytes sent: {len(stream):,} ({len(stream) / duration:,.0f} bytes/s "
                        f"average, link capacity ~11,520 bytes/s at 115200 baud)")
        elif line.startswith("  Frames: FAST"):
            lines[i] = (f"  Frames: FAST {counts[TYPE_FAST]:,}  CAR {counts[TYPE_CAR]:,}  "
                        f"SESSION {counts[TYPE_SESSION]:,}")
    head = "\n".join(lines[:next(i for i, x in enumerate(lines) if x.startswith(FIRST_SAMPLE))])
    DOC.write_text(head + "\n" + samples.rstrip() + "\n", encoding="utf-8")
    print(f"wrote {DOC} ({len(frames):,} frames, every CRC checked)")


if __name__ == "__main__":
    main()
