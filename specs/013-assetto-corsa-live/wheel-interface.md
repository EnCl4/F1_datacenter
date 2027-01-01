# The Wheel in Two Games: Interface

> Status: approved 2027-01-01
> Between Racing Data Center (the PC) and the project F1 Steering Wheel (the firmware). Requirements: R2 in `requirements.md`
> It changes the [wheel protocol](../../docs/wheel-protocol.md), which stays at version 1. What isn't named here stays as it is

## 1. In short
- The PC writes the **number of the game** in two bytes that exist today and are always 0. F1 23 has the number 0, so its frames stay the same, byte for byte.
- The values that only Assetto Corsa has are **added at the end** of the `CAR` frame. Today's firmware ignores them.
- The wheel reads the number and shows the pages of that game. Only the firmware of the wheel (`WHL-FW`) changes. The two programs on the way, `WB-FW` and `RF-FW`, don't.

```mermaid
flowchart LR
  F1[F1 23] --> RDC
  AC[Assetto Corsa] --> RDC
  RDC[Racing Data Center<br/>game number + values] -->|USB| WB[WB-FW<br/>no change]
  WB --> RF[RF-FW<br/>no change]
  RF -->|radio| WHL[WHL-FW<br/>pages of the game]
```

## 2. Why this way
| Choice | Rejected | Why |
|---|---|---|
| The number in existing bytes | A new type of frame | `WB-FW` passes on only `FAST`, `CAR` and `SESSION` (`frame_store.cpp`). A new type would be thrown away there |
| The number in `SESSION` and in `CAR` | Only in `SESSION` | `SESSION` comes every 2 s and `CAR` 5 times per second. If one is lost by radio, the other one tells the wheel. And the values of a `CAR` frame always come with their game |
| F1 23 is 0 | 1 | Both bytes are 0 today, and today's data is always F1 23. An old PC program with a new wheel works too |
| One layout of `CAR` for all games | A layout for each game | A byte always means the same. What a game doesn't have is "not available" |

## 3. The number of the game
| Number | Game | Pages |
|---:|---|---|
| 0 | F1 23 | those of today |
| 1 | Assetto Corsa | its own |
| 2 | kept for iRacing | its own, later |
| 3 to 255 | free | IF the wheel doesn't know a number, it shows those of F1 23 |

| Frame | Byte | Today | New |
|---|---:|---|---|
| `SESSION` (0x03) | 3 | reserved, 0 | `game` |
| `CAR` (0x02) | 51 | reserved, 0 | `game` |

The number only counts while bit 0 of the flags says that a session is active.

## 4. New values at the end of `CAR`
`CAR` grows from 59 to 83 bytes, and the whole frame from 69 to 93. The limit on the way is 250. F1 23 keeps sending 59 bytes.

| Off | Type | Field | Notes | Not available |
|---:|---|---|---|---|
| 59 | u16 | `fuel_l_x10` | fuel in the tank, litres × 10 | 0xFFFF |
| 61 | u16 | `fuel_range_x100` | for how many laps the fuel lasts, × 100 | 0xFFFF |
| 63 | u8 | `grip_pct` | grip of the track, 0 to 100 % | 0xFF |
| 64 | 4 × 3 u8 | `surface_c` | surface of each tyre: inside, middle, outside, °C. Order FL, FR, RL, RR | 0xFF |
| 76 | char[4] | `tyre_code` | short name of the tyre, ASCII, filled up with 0, for example `M` | all 0 |
| 80 | i8 | `air_c` | air, °C | 0x7F |
| 81 | i8 | `track_c` | track, °C | 0x7F |
| 82 | u8 | `car_has` | bit 0: the car has DRS · bit 1: the car has a battery (ERS or KERS) | 0xFF |

**This list is what the layout can use.** The layout is drawn in the project F1 Steering Wheel. If it needs a value that isn't here, this page is changed first. A new value is always added after byte 82. IF a frame is shorter than a field needs, the wheel SHALL treat that field as not available.

## 5. What Assetto Corsa sends in the fields of today
Fields that aren't named mean the same as in F1 23.

| Frame | Field | Assetto Corsa |
|---|---|---|
| `FAST` | `data_age_ms` | since the last copy while driving. In a pause it grows, and the wheel says `DATA STALE` after 200 ms, as today |
| | `rev_pct` | 0 at 80 % and 100 at 98 % of the highest engine speed that the game names for the car. In between it rises evenly |
| | `rev_leds` | the same share of the 15 lights, from the left |
| | `position` | not available until the add-on gives it (decision 7) |
| | `total_laps` | laps of the race; 0 in practice |
| | `fia_flag`, `safety_car`, `yellow_ahead_m` | not available. Never 0 for `yellow_ahead_m`: today's firmware would show a yellow flag |
| | DRS bits | 0 for a car without DRS; `car_has` says why |
| `CAR` | tyre temperature inside | the core of the tyre |
| | tyre temperature on the surface | the middle one of the three |
| | `brake_c` | not available: the game doesn't simulate it |
| | tyre `status` | not available: the right range isn't known. The wheel then shows the number on grey |
| | `wear_pct` | 100 minus the value of the game, in which 100 is a new tyre |
| | `fuel_laps_x100` | in a race: laps more or less than needed to the finish, as the wheel shows it today with + and −. In practice: not available |
| | `fuel_kg_x10` | not available, because the game counts in litres |
| | battery, ERS mode, `tyre_compound`, engine temperature | not available |
| | warnings and penalties | not available until they were seen in a real recording |
| | gaps | not available until the add-on gives them |
| `SESSION` | `track_id` | not available: the numbers belong to F1 23 |
| | `track_name` | name of the circuit, up to 24 characters |
| | `session_type` | the numbers of F1 23, because today's firmware chooses its page from them: practice 1, qualifying 5, race 10, hotlap and time attack 13 |

IF the use of fuel is switched off in the game, both fuel values in laps are not available.

## 6. Changing the game
```mermaid
sequenceDiagram
  participant PC as Racing Data Center
  participant W as Wheel
  PC->>W: FAST and SESSION, no active session
  Note over W: waiting screen
  PC->>W: SESSION, active, game 1
  Note over W: remembers the game
  PC->>W: FAST, active
  Note over W: opens the page of Assetto Corsa
  PC->>W: CAR, game 1, 83 bytes
```

| Rule | For |
|---|---|
| Between two games there is at least one `FAST` and one `SESSION` frame without an active session | PC |
| A drive of game 1 or higher begins with `SESSION`, before its first active `FAST` | PC |
| After a change of the game, `SESSION` with the new number is sent in ≤ 5 s, and again every 2 s | PC |
| Values of two games are never in the same frame | PC |
| IF the number in `SESSION` or `CAR` changes during a session, the wheel opens the first page of the new game, and forgets the values of the old one | wheel |
| The button `PAGE` only steps through the pages of the game that runs | wheel |

## 7. What changes in each program
| Program | File | Change |
|---|---|---|
| Racing Data Center | `live/frames.py` | the number of the game in both frames, and the new values at the end of `CAR` |
| | `live/service.py` | the order of section 6 |
| | `specs/004-live-wheel-feed/contracts/serial-protocol.md`, `docs/wheel-protocol.md` | sections 3 to 6 of this page, with an example of a `SESSION` frame for Assetto Corsa |
| `WB-FW`, `RF-FW` | none | they pass on frames up to 250 bytes unchanged |
| `WHL-FW` | `telemetry.h`, `telemetry.cpp` | read `game` from byte 3 of `SESSION` and byte 51 of `CAR`, and bytes 59 to 82 if they are there |
| | `screen_logic.h` | `PageChooser` gets the game: it opens the page again when the game changes, and steps through the pages of that game |
| | `pages.h`, `items.cpp` | the pages and the new values of Assetto Corsa |
| | `dash.cpp` | the waiting screen still says "F1 DATA CENTER" |

The layout and the part for `WHL-FW` are a feature of the project F1 Steering Wheel, with its own spec and approval. They aren't built from this repo. The full protocol is in `C:\Projects\Racing_data_center\docs\wheel-protocol.md`; read it together with this page.

## 8. All combinations
| PC program | Wheel firmware | F1 23 | Assetto Corsa |
|---|---|---|---|
| today | today | as today | nothing |
| new | today | as today, the same bytes | the F1 pages, with `--` where the game has no value |
| today | new | as today, because the number is 0 | nothing |
| new | new | the F1 pages | its own pages |

## 9. How it is checked
| Check | Pass when |
|---|---|
| A recorded F1 23 race is sent with the old and the new program | the same bytes |
| The protocol page and the program | the example in the page is made by the program itself, as today |
| A recorded drive of Assetto Corsa is read with the decoding code of today's `WHL-FW`, on the PC | every frame is accepted, and no flag or safety car appears |
| From F1 23 to Assetto Corsa and back, with recordings | the right number in ≤ 5 s, and no frame with values of both |
| The real wheel with today's firmware | the F1 pages with `--`, and no wrong alert. Enzo confirms it |

Example, as it will be sent: `SESSION`, active, race at Mugello in Assetto Corsa, SEQ 7:

```text
F1 DC 01 03 1C 00 07 00 01 7F 0A 01 4D 75 67 65
6C 6C 6F 00 00 00 00 00 00 00 00 00 00 00 00 00
00 00 00 00 6B 91
```
