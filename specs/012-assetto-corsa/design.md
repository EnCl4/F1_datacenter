# Assetto Corsa: Design

> Status: approved 2026-12-31, with corrections C1 to C18 (§11) approved the same day
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
Assetto Corsa keeps its current values in three areas of shared memory. A second reader in the recorder copies them 62.5 times per second into a recording of the same kind as today. A second builder turns that recording into the same tables. The library and the pages stay one.

```mermaid
flowchart LR
  F[F1 23] -->|network| R1[Receive loop<br/>unchanged]
  A[Assetto Corsa] -->|shared memory| R2[Memory reader<br/>new]
  R1 --> W1[Writer] --> L1[(recording)]
  R2 --> W2[Writer] --> L2[(recording)]
  W1 -->|forward| LIVE[Live page and wheel]
  L1 --> S1[F1 builder] --> T[(same tables)]
  L2 --> S2[Assetto Corsa builder<br/>new] --> T
  T --> P[Library and pages]
```

What has been measured is one practice drive (requirements §5). So this version **records every type of session, and shows only practice**. The others wait in the library until one real recording of that type has been checked. No special test drives are needed: the first normal race is the test data for races.

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | Read the shared memory | The network data on port 9996; an add-on in the game | Only the memory has fuel, tyre temperature and wear. The add-on is for other cars, later | R1, R5.5 |
| D2 | The memory reader is a thread of its own in the recorder, with its own writer thread and its own recording. The receive loop for F1 23 isn't touched | One shared queue; a second program | A fault in one can't stop the other, and both games can run (R1.9). One program keeps the window and the closing as they are | R1.1, R1.9, R6.1 |
| D3 | The reading thread never writes to disk | Read and write in one loop | Measured: the test reader did both. 37 of the 51 distances between its gaps were a whole number of MB of data (1, 2 or 3), and it wrote to the disk after every MB | Q2 |
| D4 | 62.5 copies per second (every 16 ms), both changing areas together | 100 or more | 0.21 GB per hour; 100 would be 0.34. At 62.5 the test drive gives the same laps, times and restart | Q1, Q3 |
| D5 | The recording keeps its format. Before each copy, the recorder writes the 29-byte header that F1 23 uses, with its own numbers: format 1, type, version | A new file format | Finding, compressing, grouping, deleting and the question at the end all work on this header today. The parsers are chosen by the same three numbers (constitution III) | R1.5, R2 |
| D6 | The recorder gives each drive a number, as the game has none | Finding the drives when processing | The library, the question and deleting need one number per file. Every value stays in the recording, so another rule can be applied later | R2 |
| D7 | A new drive starts when the game's time left jumps up by more than 1 s, or its number of finished laps falls, or the session, car, circuit or game process changes | Only the lap counter | Measured: over the whole drive the time left rose by more than 1 s once, at the restart. In a pause it rises by at most 90 ms | R2.1, R2.2 |
| D8 | The recorder also saves the game's settings and the two small files with the names of the car and the circuit | Reading them when processing | Everything must be rebuildable from the recording alone (constitution I). A later game update could change them | R1.6, R5.3 |
| D9 | Session types that weren't measured are recorded and wait | Show them with the rules for practice | A wrong lap time in the library is worse than one that comes later. Nothing is lost | R2.8 |
| D10 | Circuit and car get a number made from their name, above 1,000,000,000 | A text key everywhere; a list with numbers | The number is used in about 100 lines as "the same circuit" and "the same car". They keep working, F1 23 can't clash with it, and it's the same on every run | R4.1, R4.2 |
| D11 | The library view joins the columns of old and new sessions by name | Processing all F1 drives again first | Tested: without it, a larger number or a new column in one session stops the query | R6.1 |
| D12 | Distance is the game's position (0 to 1) times the length the game gives | Speed added up over time | The same place always has the same metre, also after a slide | R3.2 |
| D13 | Assetto Corsa isn't forwarded to the live service | Forward it | The live page and the wheel understand only F1 23 | R6.2, R6.3 |
| D14 | Tyre wear is stored as "worn", like F1 23: 100 minus the game's value | The game's own direction | One page, one meaning | R5.5 |

## 3. Structure
| File | Change |
|---|---|
| `src/rdc/capture/memory.py` | **new**: finds the game, reads the memory, decides on a new drive, writes. Standard library only (`ctypes`) |
| `src/rdc/capture/recorder.py` | starts and stops the memory reader; `snapshot()` reports whichever game records. The receive loop and the writer don't change |
| `src/rdc/capture/status.py` | the session in the status gets `game`, `circuit`, `car` |
| `src/rdc/wire/ac/` | **new**: `physics.py`, `graphics.py`, `static.py`, `settings.py`; registered for format 1 |
| `src/rdc/ingest/ac/` | **new**: `builder.py` (laps, traces, tables), `assists.py`, `names.py` |
| `src/rdc/ingest/pipeline.py` | chooses the builder by the format of the first record; lets unmeasured types wait |
| `src/rdc/ingest/recorded.py` | the question at the end: reads start and end of an Assetto Corsa recording |
| `src/rdc/store/schema.py`, `catalog.py`, `notes.py` | new columns (§4.5), joined by name (D11), car names, the circuit name in a note |
| `src/rdc/analysis/compare.py`, `library.py`, `zones.py` | more context, the car name from the session |
| `src/rdc/live/hub.py` | one message: this game isn't supported yet |
| `src/rdc/launcher/app.py` | the game's name in the status line |
| `frontend/src/` | the game on each page, the choice on Home, "not available", the waiting drives |
| `tools/make_ac_fixture.py` | **new**: cuts a recording to a small, anonymous test file |

## 4. Interfaces and data
### 4.1 The memory
Opened with `OpenFileMappingW` for **reading only**. It is never created: a name that doesn't exist means that the game isn't running.

| Area | Name | Size | Fields used |
|---|---|---|---|
| physics | `acpmf_physics` | 592 bytes | pedals, fuel, gear, revs, steering, speed, g-forces, tyre wear, pressure, temperatures, brake temperature, damage, wheels off the track, air and track temperature, DRS, ERS |
| graphics | `acpmf_graphics` | 304 bytes | status, session, lap times, finished laps, place, time left, pit box and lane, sector, last sector time, tyre name, position 0 to 1, coordinates, flag, penalty, grip, wind |
| static | `acpmf_static` | 684 bytes | versions, car, circuit, layout, track length, sectors, highest revs, largest fuel load, damage and wear settings |

Sizes and offsets come from the debug file of the installed version 1.16.4 and fit the recorded drive. Numbers are little-endian; texts are UTF-16.

Assetto Corsa Competizione uses the same names. So the game counts only if the program `acs.exe` runs. Its process number and start time also tell one run of the game from the next.

### 4.2 The records
The recording's name and frame stay: `<start>_<drive>.f1raw`, and per record length, time and content. The content is:

| Part | Size | Content |
|---|---|---|
| Header | 29 bytes | the layout of `rdc.wire.header`: format `1`, year `0`, version of the shared memory (`1`, `7`), layout version `1`, type (below), drive number, seconds of driving, number of the copy (twice), `0`, `255` |
| Rest | | exactly the bytes that were read |

| Type | Written | Rest |
|---|---|---|
| 0 state | when the static area changes, and at the start of each recording | static area |
| 1 copy | every 16 ms while driving; once per second in a pause | `<HH` sizes, then physics, then graphics |
| 2 file | at the start of each drive | `<H` length of the name, the name, then the file as it is |

Files saved: `cfg/race.ini`, `cfg/assists.ini` (from the game's folder in Documents), `ui_car.json`, and `ui_track.json` of the layout. A file that is missing or larger than 256 KB is saved with an empty content.

The number of the copy counts the 16 ms steps of driving, also those that were missed. `LossMeter` then reports missing copies as it does for F1 23.

### 4.3 `capture/memory.py`
```python
class MemorySource:                       # what the game shows; replaced by a fake in tests
    def attach(self) -> GameRun | None    # pid, start time, folder; None if no game
    def alive(self) -> bool
    def static(self) -> bytes
    def copy(self) -> tuple[bytes, bytes] # physics, graphics; read again once if it changed meanwhile

class DriveSplitter:                      # pure rule of D7, without I/O
    def starts_new(self, seen: Seen) -> bool

class MemoryRecorder:
    def __init__(self, raw_dir: Path, state_path: Path, source: MemorySource, period_s: float = 0.016)
    def start(self) -> None
    def stop(self) -> None                # ends both threads, closes the recording
    def snapshot(self) -> SessionStatus | None
```

The state file `recorder-ac.json` holds the last drive: number, process, car, circuit, finished laps, seconds of driving, and the time. It is written at most once per second, by the writer thread.

### 4.4 Numbers for circuits and cars
`1_000_000_000 + crc32("ac:<circuit>/<layout>") % 1_000_000_000`, and the same with `"ac:car:<car>"`. Processing stops with a clear error if two different names get the same number.

### 4.5 New columns
All are empty for F1 23.

| Table | Columns |
|---|---|
| session | `game` (`f1_23`, `assetto_corsa`), `car_name`, `track_layout`, `grip`, `wind_kmh`, `assists_known` |
| session, wider type | `track_id` and `formula` from 16 to 32 bits |
| laps | `off_track_ms`, `sectors_ms` (list), `grip` |
| traces, lap car | tyre surface inside and outside, next to the middle: `tyre_surface_in_*`, `tyre_surface_out_*` |
| recordings | none |

`INGEST_VERSION` becomes 1.6.0. F1 23 drives are processed once more in the background; only the new columns may differ (R6.1).

### 4.6 The interface of the library
| Route | Change |
|---|---|
| `/sessions`, `/laps`, `/library` and the comparison | `game`, `car_name`, and the new context |
| `/status` | `waiting`: number of drives per type that this version can't show yet |

## 5. Behaviour
### 5.1 Recording
1. **Look for the game** every 2 s: `acs.exe` runs, and the three areas exist.
2. **Wait** while the status is "off" or "replay" (R1.10).
3. **Start a drive** when the status is "live": decide the drive number, open the recording, write type 0, then the files, then copies.
4. **Copy** at fixed times (start + n × 16 ms). A late step is skipped and counted, never made up for.
5. **Pause:** one copy per second. The clock of driving stands still (R2.3).
6. **End** when D7 says so, when the status goes to "off" for 5 s, or when the process has ended.

**Recorder started again (R2.4):** the drive keeps its number if the process, car, circuit and session are the same, the finished laps aren't fewer, and the seconds of driving lie between the last saved value and that value plus the time since then plus 2 s. The seconds of driving are the change of the time left, which stands still in a pause.

**Started late (R1.4):** the first copy shows a finished lap or more than 30 s of driving.

### 5.2 Laps
| Value | Rule |
|---|---|
| Lap number | finished laps + 1 |
| Lap time | the game's last lap time in the first copy with a higher number of finished laps |
| Sector time | the game's last sector time when the sector changes; the last one with the lap time. Their sum must equal the lap time, or the lap is marked as today |
| Off the track | all copies with 4 wheels off; the lap gets their time in ms |
| Pit | any copy in the pit box or pit lane |

**Counts** (checked in this order): no lap time → incomplete · pit → pit · off the track → off track (new reason) · otherwise it counts.

The first lap of a practice starts in the pit box, so it touches the pit lane and doesn't count. For the test drive this means: **none of its three laps counts** (lap 1: pit and off track; lap 2: pit and off track; lap 1 after the restart: pit). They are all shown.

### 5.3 Per metre
`TraceBuilder` gets one sample per copy, so nothing has to be joined. Its rules for gaps and for the end of a lap stay. Sideways and forward g-force, steering and the direction of the map get the sign that F1 23 uses; this is checked on corners and braking zones of the recorded drive.

### 5.4 Fair comparisons
The context gets the game, the car model, the air temperature, the grip and the tyre wear at the start of the lap. The tyre age in laps isn't given by the game: it's counted from the last jump of the wear back to new. The AI level is only shown if there are other cars.

The assists come from `assists.ini`. If the file is empty, `assists_known` is false, and the page says "assists not known".

### 5.5 Waiting drives
Processing reads the first copy. If the type isn't in `MEASURED_SESSIONS` (now: practice), the recording is compressed as usual and counted as waiting. Home shows one line: "2 Assetto Corsa races are saved. This version can't show them yet." When a type has been checked, it's added to the list, and its old recordings appear.

The question at the end lists waiting drives as well, with their type, so an unwanted one can be deleted.

### 5.6 Pages
| Page | For Assetto Corsa |
|---|---|
| Home | a choice of the game, only if the library has both. It opens with the game of the newest drive |
| After the drive, Lap | as for F1 23 |
| Car | tyres with three surface values; fuel in litres; damage as the game's five values; brakes. No setup, no engine temperature. ERS and DRS only if the car has them |
| Race | not reached in this version, because races wait |
| Month | both games; the game's name on each drive |
| Live | "Assetto Corsa is being recorded. The live page doesn't support it yet." |

A value that stays the same during the whole drive, such as the brake temperature in the test, is shown as "not available for this car".

## 6. Errors and limits
| Case | Detection | Response | Req |
|---|---|---|---|
| The game isn't installed or not running | no process | look again every 2 s, no message | R1.3 |
| Another layout of the memory | an area is smaller than expected, or the version isn't 1.7 | record what is there with layout version 0; the window says that this version isn't known; the drive waits | R1.11 |
| The game crashes | the process has ended | close the recording; at most 1 s is still in memory, because the writer saves every second | R1.8 |
| The disk is full or fails | write error | end this recording with a message; F1 23 is a separate one | R1.8 |
| Memory changes while it's read | its counter differs before and after | read again once | R1.5 |
| The settings can't be read | file error | empty content; "assists not known" | R4.4 |
| The names can't be read | wrong JSON | read it tolerantly, else the game's short name | R5.3 |
| A gap in the copies | step numbers | shown as missing, and counted as loss | R3.7, Q2 |
| The reader fails | exception in the thread | log it, close the recording, try again after 5 s; F1 23 goes on | R1.9 |

## 7. The constitution (version 1.6.0)
Principles I, II and VI are non-negotiable, so each text below needs Enzo's approval. New or changed words are **bold**.

**I. Raw Capture Is Immutable and Authoritative**, first sentence:
> Every UDP datagram received, **and every copy taken of a game's shared memory,** MUST be appended to a raw log before any parsing, filtering, or interpretation occurs. **A copy is stored exactly as it was read. For a game that keeps its settings in files, the recording of a drive MUST also hold those files as they were when the drive started.**

**II. The Capture Path Never Blocks**, first sentence:
> The recorder MUST perform only socket reads**, reads of a game's shared memory, reads of its settings files at the start of a drive,** and byte appends -- plus, from the writer thread […]

and at the end of the paragraph:
> **A thread that reads from a game MUST NOT write to the disk. The recorder MUST NOT write to a game's memory, files or settings.**

Rationale, added:
> **Measured 2026-12-30: a test reader that also wrote to the disk missed 1.1 % of the values, with gaps of up to 0.5 s.**

**III. Parsers Are Selected by Wire Contract**, added:
> **Data that has no such header, like copies of shared memory, gets one from the recorder, with a packetFormat that no game uses.**

**VI. Never Present Incomparable Laps Side by Side**, first sentence:
> […] MUST carry its comparability context: **game,** session type, **car model or** car type, assist settings, tyre compound and age, fuel load, weather, track temperature, **track grip where the game gives it,** and AI difficulty. **Laps of different games MUST NOT be compared.**

**Technology Constraints**, last point:
> Target platforms are F1 23, packet format 2023, at a 60 Hz send rate, **and Assetto Corsa 1.16.4 through its shared memory at 62.5 copies per second,** on Windows. **A type of session is shown only after a real recording of it was checked.**

## 8. The vault
Branch `proposal/012-assetto-corsa` from `main`, approved and merged by Enzo before the first code:

| Change | Note |
|---|---|
| ➕ new | division "Assetto Corsa game", interface "AC shared memory" |
| ✏️ changed | Recorder, Wire parsers, Ingest, Data store, Analysis and API, Web app, Launcher and CLI, Raw capture files, RDC HTTP API |

## 9. How each requirement is met
| Req | Where |
|---|---|
| R1 | D1–D5, D8, 4.1–4.3, 5.1, 6 |
| R2 | D6, D7, D9, 5.1, 5.5 |
| R3 | D12, 5.2, 5.3 |
| R4 | D10, 4.4, 5.4 |
| R5 | D14, 5.6, 4.5 |
| R6 | D2, D11, D13 |
| Q1–Q3 | D3, D4 |
| Q4–Q7 | measured with a drive of 30 minutes, 4.5, `capture/` rule, `make_ac_fixture.py` |

## 10. Open points
| # | Point | Action |
|---|---|---|
| 1 | The meaning of the numbers in `assists.ini`. The file says ABS 2, traction control 2 and stability control 50, but during the test drive the memory said 0 for stability | The meaning is known (C16). In three more drives with 50% in the file, the memory said 0 for stability again. The reason isn't known, so the app uses only the file |
| 2 | Q4 (no effect on the game) can't be checked without a drive | Checked with Enzo's first normal drives; the feature isn't closed before |
| 3 | Two parts of one drive are only told apart by time. A restart while the recorder is closed for longer than the drive had lasted looks like the same drive | Accepted: rare, and the laps show it |

## 11. Corrections found while building
These replace the text above where they differ.

| # | Where | Was | Now | Why |
|---|---|---|---|---|
| C1 | §4.2, loss | `LossMeter` reports missing copies as for F1 23 | A small meter of its own in `capture/loss.py`: missing = numbers skipped, out of all numbers of the recording. `LossMeter` doesn't change | It counts only packet types 0, 2 and 6 and ignores short gaps, so it would never report a missing copy |
| C2 | §4.2, number of the copy | not said where it starts | Copies count from 1. State and file records have number 0, which means "no number" | The header code already treats 0 that way |
| C3 | §5.1, started late | a finished lap, or more than 30 s of driving | A finished lap, or a lap clock above 30 s, in the first copy that the recorder sees of the game. A drive that begins while the recorder watches is never late | The seconds of driving start at 0 in each recording, so they can't show it |
| C4 | §5.1, start and end | not said | No copies are written while the status is "off". Old values at the start don't count: after the restart, lap clock and position stay old for about 40 ms, and before the first physics (0.23 s) fuel, wear and temperatures are 0 | Measured in the test drive |
| C5 | §5.1, settings | "the game's folder in Documents" | The recorder asks Windows where Documents is | On this PC it's in OneDrive |
| C6 | §4.5, columns | the list of new columns | Also, for laps: tyre wear at the start (`tyre_wear_start_*`) and where each sector begins (`sectors_start_m`). The note of a deleted Assetto Corsa drive also keeps the name of the circuit and of the type | The wear that exists is from the end of the lap, but §5.4 compares the start. Only three sectors had a place (R3.8). The app can't find these names by number |
| C7 | §6, another layout | An area that is smaller than expected, or another version | Only the version decides | Windows shows memory in blocks of 4096 bytes, so a smaller area can't be told from the right one |
| C8 | §4.2, files | Files up to 256 KB | Files up to 64 KB | A recording can't hold a longer record. The largest file of this kind in the installed game has 4.6 KB |
| C9 | §4.3, reading thread | not said | It runs with higher priority | With all cores busy, a third of the steps came too late at normal priority, and none at the higher one. It uses less than 1 % of one core. The effect on the game's frame rate is part of Q4 |
| C10 | §4.3 and §5.1, the same drive again | The state file holds the seconds of driving. Only a recorder that is started again goes on with a drive | It holds the time left. The number also goes on if the game was "off" for more than 5 s, by the same rule | The seconds start at 0 in each recording, so they can't be compared |
| C11 | §4.5, damage | not said how damage is stored | The game's five values are stored as they are, in one column `car_damage`. The page says only "no damage" or "damaged" until their scale is known | They don't fit the eight parts of F1 23, and they were 0 during the whole test drive |
| C12 | §5.2, counts | no lap time → incomplete · pit → pit · off the track → off track | Also: a lap with more than 1 s that wasn't recorded has its time, but doesn't count, with the reason "incomplete" | In the missing part, the car could have been off the track or in the pits. The shortest time off the track in the test drive was 2 s |
| C13 | §4.5, wind | `wind_kmh` | Stays empty for now | The unit of the game's value isn't proven. The value is in the recording, so it can be added later |
| C14 | §5.6, Car | not said which car is drawn | A neutral car with covered wheels for every car of Assetto Corsa. F1 23 keeps the single-seater | The game doesn't say which shape a car has. Chosen by Enzo |
| C15 | §4.5, library | every question opens a database of its own | One database without data stays open in the program, and each question gets a connection with views of its own | Joining the columns by name made each list 45 ms slower with 51 drives, and a deleted drive took longer than 1 s to disappear (Q5). Now it takes as long as before |
| C16 | §5.4, assists | the numbers of `assists.ini`, because their meaning wasn't known | The words of the game's menu. ABS and traction control: 0 off, 1 factory, 2 on. Stability control: a percentage. Any other number stays a number | Enzo read the settings in the menu, and the files of the menu give the number of each |
| C17 | Home; design of 008, §4.3 | the outline of a circuit comes from its fastest counting lap, so a circuit where no lap counts has none | If no lap counts there, it comes from the fastest full lap. The best lap stays empty. The same for both games | On a long circuit it can take many laps until one stays on the track, and the card on Home was empty. Reported by Enzo. The Lap page already uses the fastest full lap in that case |
| C18 | Home; requirement R3.3 of 008 | all circuits at one common scale | Each map fills its own card, and the page says that sizes can't be compared. The same for both games | Next to the Nordschleife, all other circuits became tiny. Decided by Enzo |
