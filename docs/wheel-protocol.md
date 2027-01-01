# F1DC Wheel Serial Protocol — version 1

The contract between Racing Data Center (on the PC) and the steering-wheel firmware (ESP32).
It is written so the firmware can be implemented from this page alone (FR-018).

## Link

| | |
|---|---|
| Physical | USB serial (CH340, CP210x, FTDI or native USB CDC). On the F1 Steering Wheel this is the **Wheelbase's** native CDC port (STM32, vendor `0483`): the baud is ignored, and the Wheelbase relays each frame unchanged by radio to the ESP32 in the Wheel, keeping only the newest frame per type (30–60/s). Wheel → PC frames come back the same way |
| Default speed | **115200 baud**, 8N1 (configurable; the stream needs ~3 KB/s at the game's 60 Hz setting, ~5 KB/s at 120 Hz) |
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
6. If `LENGTH` is **larger** than the payload you know for that type, decode the part you
   know and ignore the rest. New fields are only ever **appended** to a payload, never
   inserted or reordered, so firmware written today keeps working with a newer PC.
   A payload **shorter** than you know is not this layout: skip it.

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

## Games

The PC writes the number of the game into `SESSION` (byte 3) and into `CAR` (byte 51). Both
bytes were reserved and 0 until 2027-01-01, and F1 23 is 0, so its frames are the same as before.

| Number | Game | Pages |
|---:|---|---|
| 0 | F1 23 | those of today |
| 1 | Assetto Corsa | its own |
| 2 | kept for iRacing | its own, later |
| 3 to 255 | free | if the wheel doesn't know a number, it shows those of F1 23 |

The number only counts while bit 0 of the flags says that a session is active. It has no
sentinel: 255 is a number too.

When the game changes:

| Rule | For |
|---|---|
| Between two games there is at least one `FAST` and one `SESSION` frame without an active session | PC |
| A drive of game 1 or higher begins with `SESSION`, before its first active `FAST` | PC |
| After a change of the game, `SESSION` with the new number is sent in ≤ 5 s, and again every 2 s | PC |
| Values of two games are never in the same frame | PC |
| If the number in `SESSION` or `CAR` changes during a session, the wheel opens the first page of the new game, and forgets the values of the old one | wheel |
| The button `PAGE` only steps through the pages of the game that runs | wheel |

The tables below describe F1 23. What another game sends in the same fields is in
[Assetto Corsa](#assetto-corsa).

## PC → wheel

### `0x01` FAST: sent on every game telemetry frame

The rate follows the game's UDP send-rate setting: about 60/s at the recommended 60 Hz,
about 110/s at 120 Hz (measured: 109/s median on the reference race). Firmware should
parse every frame but redraw the screen at its own pace.

Payload **35 bytes**:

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
| 30 | u8 | fia_flag | the flag the game shows **this car**: 0 none · 1 green · 2 blue · 3 yellow |
| 31 | u8 | safety_car | 0 none · 1 safety car · 2 virtual safety car · 3 formation lap |
| 32 | u16 | yellow_ahead_m | metres to the start of the next yellow marshal zone ahead; **0 = inside one**; unavailable when no zone is yellow |
| 34 | u8 | brake_bias_pct | front brake bias, % (the game's `frontBrakeBias`; 57 and 63 seen in recordings). Sent at FAST rate so turning the dial shows at once |

`fia_flag` is the game's own per-car flag (CarStatus, updated at the telemetry rate): blue
when you are being lapped, yellow inside a yellow zone, green briefly when a yellow
clears. `safety_car` comes from the Session packet (2 per second). `yellow_ahead_m` is
computed from the marshal zones (also 2 per second) and can warn of a yellow before you
reach it; for an incident right where you are, it turns 0 at the same moment `fia_flag`
turns yellow. Red flags are not sent: F1 23 signals them only by an event, and no
recording so far contains one to verify against.

When no session is running, FAST frames keep coming **5 times per second** with
`session active` = 0 and every value unavailable, so the wheel can show "no session"
instead of stale numbers.

### `0x02` CAR: 5 times per second during a session

Payload **59 bytes** for F1 23, and **83 bytes** for game 1 and higher. Wheels are always in
this order: **FL, FR, RL, RR**. (The packets of F1 23 use RL, RR, FL, FR; the PC reorders them.)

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
| 51 | u8 | game | the [number of the game](#games); reserved and 0 until 2027-01-01 |
| 52 | u16 | engine_temp_c | engine temperature °C (107–131 seen in recordings) |
| 54 | u8 | warnings | all warnings received this session (the game's `totalWarnings`) |
| 55 | u8 | corner_cutting_warnings | of which for corner cutting |
| 56 | u8 | penalties_s | time penalties to be added to your race time, seconds (comes in 3 s steps after repeated warnings in your recordings) |
| 57 | u8 | unserved_drive_through | drive-through penalties still to serve |
| 58 | u8 | unserved_stop_go | stop-go penalties still to serve |

Bytes 52–58 were appended on 2026-12-18 (rule 6 above): firmware that reads only the first
52 bytes keeps working. The counters are numbers only; the reason for each penalty is not
sent.

Only for game 1 and higher, appended on 2027-01-01:

| Off | Type | Field | Notes | Unavailable |
|---:|---|---|---|---|
| 59 | u16 | fuel_l_x10 | fuel in the tank, litres × 10 | 0xFFFF |
| 61 | u16 | fuel_range_x100 | for how many laps the fuel lasts, × 100 | 0xFFFF |
| 63 | u8 | grip_pct | grip of the track, 0 to 100 % | 0xFF |
| 64 | 4 × 3 u8 | surface_c | surface of each tyre: inside, middle, outside, °C. Order FL, FR, RL, RR | 0xFF |
| 76 | char[4] | tyre_code | short name of the tyre, ASCII, filled up with 0, for example `M` | all 0 |
| 80 | i8 | air_c | air, °C | 0x7F |
| 81 | i8 | track_c | track, °C | 0x7F |
| 82 | u8 | car_has | bit0 the car has DRS · bit1 the car has a battery (ERS or KERS) | 0xFF |

A new value is always added after byte 82. If a frame is shorter than one of these fields needs,
that field is unavailable.

Each wheel entry (8 bytes):

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | inner_c | tyre **inner** (carcass) °C: the game's `m_tyresInnerTemperature`, the one that matters for grip |
| 1 | u8 | surface_c | tyre surface °C: reacts instantly to sliding, runs 20–40 °C below inner at speed |
| 2 | u16 | brake_c | brake °C |
| 4 | u8 | wear_pct | 0–100 |
| 5 | u8 | status | 0 cold · 1 in range · 2 hot, judged on the **inner** temperature |
| 6 | u16 | pressure_x10 | psi × 10 |

### `0x03` SESSION: when the session changes, and every 2 seconds

Payload **28 bytes**:

| Off | Type | Field | Notes |
|---:|---|---|---|
| 0 | u8 | flags | bit0 session active |
| 1 | i8 | track_id | the game's circuit id; −1 unknown |
| 2 | u8 | session_type | the game's session type |
| 3 | u8 | game | the [number of the game](#games); reserved and 0 until 2027-01-01 |
| 4 | char[24] | track_name | ASCII, NUL-padded, e.g. `Interlagos` |

## Assetto Corsa

What game 1 sends in the fields above. Fields that aren't named mean the same as in F1 23.

| Frame | Field | Assetto Corsa |
|---|---|---|
| `FAST` | data_age_ms | since the last copy of the game's values while driving. In a pause it grows, while `FAST` goes on 5 times per second |
| | rev_pct | 0 at 80 % and 100 at 98 % of the highest engine speed that the game names for the car. In between it rises evenly |
| | rev_leds | the same share of the 15 lights, from the left |
| | position | unavailable |
| | total_laps | laps of the race; 0 in practice |
| | fia_flag, safety_car, yellow_ahead_m | unavailable, never 0 |
| | DRS bits | 0 for a car without DRS; car_has says why |
| `CAR` | inner_c | the core of the tyre |
| | surface_c in wheels[4] | the middle one of the three |
| | brake_c | unavailable: the game doesn't simulate it |
| | status | unavailable: the right range isn't known |
| | wear_pct | 100 minus the value of the game, in which 100 is a new tyre |
| | fuel_laps_x100 | in a race: laps more or less than needed to the finish, with + and −. In practice: unavailable |
| | fuel_kg_x10 | unavailable: the game counts in litres |
| | battery, ERS mode, tyre_compound, engine_temp_c | unavailable |
| | warnings and penalties | unavailable |
| | gaps | unavailable |
| `SESSION` | track_id | unavailable: the numbers belong to F1 23 |
| | track_name | name of the circuit, up to 24 characters |
| | session_type | the numbers of F1 23: practice 1, qualifying 5, race 10, hotlap and time attack 13 |

If the use of fuel is switched off in the game, both fuel values in laps are unavailable. After
the finish of a race, the values of the lap are unavailable, and the lap is the last one.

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
around the lap in sector 1, current lap counting, delta valid, under a yellow flag (inside
the yellow zone, so `yellow_ahead_m` is 0), no safety car, brake bias 57 %, SEQ 7:

```text
F1 DC 01 01 23 00 07 00 61 0C 00 03 B6 00 76 2A
46 04 00 02 03 05 12 A1 00 00 38 01 00 00 47 18
01 00 01 37 08 01 03 00 00 00 39 1C 6A
```

Example FAST frame, SEQ 7: 45 bytes, as sent by the PC.

The exact bytes of this frame are produced by the encoder itself (`rdc wheel example`)
and pinned by the test suite (`tests/contract/test_serial_protocol.py`), so the example
can never disagree with what the PC actually sends.

A SESSION frame of a race at Mugello in Assetto Corsa (game 1), SEQ 7:

```text
F1 DC 01 03 1C 00 07 00 01 7F 0A 01 4D 75 67 65
6C 6C 6F 00 00 00 00 00 00 00 00 00 00 00 00 00
00 00 00 00 6B 91
```

Example SESSION frame, SEQ 7: 38 bytes, as sent by the PC.
