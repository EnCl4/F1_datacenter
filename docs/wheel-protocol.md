# F1DC Wheel Serial Protocol — version 1

The contract between F1 Data Center (on the PC) and the steering-wheel firmware (ESP32).
It is written so the firmware can be implemented from this page alone (FR-018).

## Link

| | |
|---|---|
| Physical | USB serial (CH340, CP210x, FTDI or native USB CDC) |
| Default speed | **115200 baud**, 8N1 (configurable; the stream needs ~3 KB/s) |
| DTR / RTS | Held **low** by the PC, so opening the port does not reset boards wired for auto-reset |
| Byte order | **Little-endian** for every multi-byte field |
| Packing | No padding anywhere |

The PC does not wait for the wheel to be ready. If the board resets, it simply starts
receiving at the next frame.

## Frame

```
offset size  field
0      1     SYNC1        0xF1
1      1     SYNC2        0xDC
2      1     VERSION      1
3      1     TYPE         see below
4      2     LENGTH       payload length in bytes (uint16)
6      2     SEQ          per-type sequence number, wraps at 65535 (uint16)
8      N     PAYLOAD
8+N    2     CRC          CRC-16/CCITT-FALSE over bytes 2 .. 8+N-1 (VERSION through PAYLOAD)
```

**CRC-16/CCITT-FALSE**: polynomial 0x1021, initial value 0xFFFF, no reflection, no final
XOR. Check value: the ASCII string `123456789` gives **0x29B1**.
The CRC is sent little-endian like every other field (low byte first). SEQ counts
separately for each TYPE, so a gap in one type's SEQ means a frame of that type was lost.

### Receiving (resynchronisation)

1. Scan for `0xF1 0xDC`.
2. Read the 6 header bytes; if `LENGTH > 512`, discard the first byte of the sync and go to 1.
3. Read `LENGTH + 2` more bytes and check the CRC. On mismatch, discard one byte and go to 1.
4. If `VERSION` is not one you support, skip the frame (its length is known).
5. If `TYPE` is unknown, skip the frame. New types may be added without a version bump.

Frames are never split by anything else, so a corrupted frame costs exactly one frame.

### "Unavailable"

A value that is not known is sent as a sentinel, **never as zero** (FR-008):

| Type | Sentinel |
|---|---|
| uint8 | `0xFF` |
| int8 | `0x7F` (127) |
| uint16 | `0xFFFF` |
| int16 | `0x7FFF` |
| uint32 | `0xFFFFFFFF` |
| int32 | `0x7FFFFFFF` |

## PC → wheel

### `0x01` FAST: sent on every game telemetry frame (up to 60/s, at least 30/s)

Payload **31 bytes**:

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | flags | bit0 session active · bit1 DRS open · bit2 DRS available · bit3 pit limiter on · bit4 in pit lane · bit5 current lap still counts · bit6 delta valid |
| 1 | u16 | data_age_ms | ms since the last game packet; above ~200 means the data is stale |
| 3 | i8 | gear | −1 reverse, 0 neutral, 1–8 |
| 4 | u16 | speed_kph | |
| 6 | u16 | rpm | |
| 8 | u8 | rev_pct | shift-light level 0–100 |
| 9 | u16 | rev_leds | the game's 15-LED bitmask, bit 0 = leftmost LED |
| 11 | u8 | position | |
| 12 | u8 | lap | current lap number |
| 13 | u8 | total_laps | 0 for timed sessions |
| 14 | u32 | lap_time_ms | current lap time |
| 18 | i32 | delta_ms | current lap time minus the reference's time at the same track position; **negative = ahead** |
| 22 | u32 | predicted_ms | reference lap time + delta_ms |
| 26 | u8 | reference | 0 none · 1 this session's best lap · 2 best comparable lap from a past session |
| 27 | u16 | lap_distance_m | position around the lap; unavailable before the line (grid, lap 1) |
| 29 | u8 | sector | 0, 1 or 2 |
| 30 | u8 | reserved | 0 |

When no session is running, FAST frames keep coming **5 times per second** with
`session active` = 0 and every value unavailable, so the wheel can show "no session"
instead of stale numbers.

### `0x02` CAR: 5 times per second during a session

Payload **52 bytes**. Wheels are always in this order: **FL, FR, RL, RR**. (The game's own
packets use RL, RR, FL, FR; the PC reorders them.)

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | flags | bit0 session active · bit1 race (gaps meaningful) |
| 1 | 4 × 8 B | wheels[4] | see below; FL at 1, FR at 9, RL at 17, RR at 25 |
| 33 | i16 | fuel_laps_x100 | fuel left in laps × 100 (the game's own estimate; may be negative) |
| 35 | u16 | fuel_kg_x10 | fuel in tank, kg × 10 |
| 37 | u8 | battery_pct | ERS store, 0–100 % of 4 MJ |
| 38 | u8 | ers_mode | 0 none · 1 medium · 2 hotlap · 3 overtake |
| 39 | u32 | gap_ahead_ms | to the car directly ahead; unavailable when leading or in the pits |
| 43 | u8 | gap_ahead_trend | 0 unknown · 1 closing · 2 stable · 3 growing |
| 44 | u32 | gap_behind_ms | to the car directly behind; unavailable when last or in the pits |
| 48 | u8 | gap_behind_trend | as above |
| 49 | u8 | tyre_compound | 0 soft · 1 medium · 2 hard · 3 intermediate · 4 wet · 0xFF unknown |
| 50 | u8 | tyre_age_laps | |
| 51 | u8 | reserved | 0 |

Each wheel entry (8 bytes):

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | surface_c | tyre surface °C |
| 1 | u8 | core_c | tyre core (carcass) °C |
| 2 | u16 | brake_c | brake °C |
| 4 | u8 | wear_pct | 0–100 |
| 5 | u8 | status | 0 cold · 1 in range · 2 hot, judged on core temperature |
| 6 | u16 | pressure_x10 | psi × 10 |

### `0x03` SESSION: when the session changes, and every 2 seconds

Payload **28 bytes**:

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | flags | bit0 session active |
| 1 | i8 | track_id | the game's circuit id; −1 unknown |
| 2 | u8 | session_type | the game's session type |
| 3 | u8 | reserved | 0 |
| 4 | char[24] | track_name | ASCII, NUL-padded, e.g. `Interlagos` |

## Wheel → PC

Types `0x80`–`0xFF` are reserved for the wheel, using the same framing. In this version the
PC **logs** them and acts on nothing (FR-021).

| Type | Payload | Meaning |
|---|---|---|
| `0x81` BUTTON | u8 button id, u8 state (1 down, 0 up) | reserved for future use (e.g. push-to-talk) |
| `0x82` LOG | ASCII text | firmware debug text, written to the PC's log |

## Worked example

A FAST frame in 3rd gear at 182 km/h, 10 870 rpm, lap 3 of 5, P2, 41.234 s into the lap,
0.312 s behind the reference (predicted 1:11.751 against a 1:11.439 reference), 2 103 m
around the lap in sector 1, current lap counting, delta valid, SEQ 7:

```text
F1 DC 01 01 1F 00 07 00 61 0C 00 03 B6 00 76 2A
46 04 00 02 03 05 12 A1 00 00 38 01 00 00 47 18
01 00 01 37 08 01 00 BF DD
```

Example FAST frame, SEQ 7: 41 bytes, as sent by the PC.

The exact bytes of this frame are produced by the encoder itself (`f1dc wheel example`)
and pinned by the test suite (`tests/contract/test_serial_protocol.py`), so the example
can never disagree with what the PC actually sends.
