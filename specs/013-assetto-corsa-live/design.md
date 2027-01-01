# Assetto Corsa, Races and Live: Design

> Status: approved 2027-01-01
> Requirements: `requirements.md` · Interface with the wheel: `wheel-interface.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
The recorder passes each copy of the game's memory on to the live service, as it does with the packets of F1 23. A second engine turns the copies into wheel frames and page messages. It uses the same lap rules as the library, so both always agree.

```mermaid
flowchart LR
  AC[Assetto Corsa] -->|shared memory| R[Recorder]
  ADD[Add-on<br/>step C] -->|second shared memory| R
  F1[F1 23] -->|network| R
  R --> REC[(recording)]
  R -->|pass on, never wait| SW[Live service<br/>chooses the game]
  SW --> E1[F1 engine<br/>unchanged]
  SW --> E2[Assetto Corsa engine<br/>new]
  E1 --> W[Wheel]
  E2 --> W
  SW -->|pass on| HUB[Library: live page]
  REC -->|drive so far| HUB
  REC --> B[Builder] --> LIB[(library)]
  RULES[Lap rules: AcDrive] -.-> E2
  RULES -.-> B
  RULES -.-> HUB
```

| Step | Parts | Can be used when |
|---|---|---|
| A | Lap rules, builder, Race page | the recorded race is in the library |
| B | Pass on, engine, wheel frames, basic live page | one drive with the wheel was checked |
| B2 | Coach | the recordings were checked, then one drive |
| C | Add-on, places and gaps, all cars in the library | the trial add-on worked in a real race |

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | The live engine uses `AcDrive`, the class that the library uses for laps | Rules of its own for live | The same rules can't give different laps. Measured: 62 µs per copy on average, and a copy comes every 16,000 µs | R3.9 |
| D2 | The writer thread of the memory reader passes each record on before it saves it | The reading thread; the live service reads the memory itself | The way F1 23 works today. Measured: 9 µs in the middle, 0.3 ms at most, no error with nobody listening. Two readers of the memory would be two truths | R2.1, Q3, Q6 |
| D3 | One port for both games. The first two bytes of a record say which game it is | A second port | The header already has the format number. Nothing new to configure | R2.10 |
| D4 | The game in which the car is driven is shown. It stays until no driving came for 2 s | The newest record wins | Two games can be open. Without the 2 s, the wheel could jump between them | R2.11 |
| D5 | A tyre change is seen only in the pit box: another tyre name, or all four wear values jump to the same number in one copy | Today's rule: wear got better | Measured: wear gets better by up to 0.0017 all the time, while driving. At the real change, name and wear changed within 2 copies | R1.6 |
| D6 | The race ends with the copy in which the finished laps reach the laps of the race | The flag with number 5 | Both came in the same copy. The number of laps is understood, the flag was seen once | R1.4 |
| D7 | The corners of the coach are the zones of the Lap page, with the game's name for the place of the slowest point | The game's sections as zones | The same numbers as on the Lap page. Tried: all 11 zones of Mugello got a name | R8.3, R8.8 |
| D8 | The map is drawn from the line that the game's own drivers follow (`ai/fast_lane.ai`) | `map.png` | It has coordinates in metres, like the recording. Measured at Mugello: 1.5 m from the driven line in the middle, 6.8 m at most | R3.10 |
| D9 | Map and corner names are read from the installed game when the page needs them, and aren't saved | Saving them with each drive | Nothing in the library is made from them. The recorder stays as it is | R3.10, Q8 |
| D10 | To open the page during a drive, the whole recording is read, without leaving anything out | Thinning out, as for F1 23 | One record holds everything. Measured: 3.4 s for 15 minutes of driving, so about 14 s for an hour. Live values show meanwhile | R3.8 |
| D11 | The live page of Assetto Corsa has components of its own | Switches inside those of F1 23 | It is another page (decision 11), and F1 23 can't break | R6.2 |
| D12 | The add-on writes to a shared memory of its own, and the recorder reads it like the game's | The network | The game's Python has shared memory built in, and the module for the network isn't installed. The add-on never waits | R5.5, Q5 |
| D13 | What the add-on gives is saved in the same recording, as two new types of record | A second file | One drive stays one file: deleting, asking and sharing work on it today | R4.7 |
| D14 | The add-on is installed by the recorder window or a command, never by the recorder | The recorder does it by itself | The recorder may not write to the game's files | R5.1 |

## 3. Structure
| Step | File | Change |
|---|---|---|
| A | `src/rdc/ingest/ac/drive.py` | rules of §5.1: time left, tyre change, stop, finish, place |
| A | `src/rdc/ingest/ac/builder.py` | stints from the tyre change only; finished or not; stops |
| A | `src/rdc/ingest/ac/sessions.py` | race is a measured type, if it has a number of laps |
| A | `frontend/src/pages/Race.tsx`, `race/words.ts` | `OwnRace`: start, finish, stops, "wasn't finished" |
| A | Lap page | one sentence instead of empty charts (R7.1) |
| B | `src/rdc/capture/memory.py`, `recorder.py` | passes each record on (§5.2) |
| B | `src/rdc/live/ac/engine.py` | **new**: `AcEngine` |
| B | `src/rdc/live/ac/reference.py` | **new**: best earlier lap of this circuit, layout and car |
| B | `src/rdc/live/ac/messages.py` | **new**: messages for the page |
| B | `src/rdc/live/ac/drive.py` | **new**: `AcShown`, the state of one drive for the page, and reading the drive so far |
| B | `src/rdc/live/switch.py` | **new**: `GameSwitch` |
| B | `src/rdc/live/service.py`, `frames.py`, `protocol_doc.py`, `replay.py` | `wheel-interface.md` §7 and §5.3 below |
| B | `src/rdc/live/hub.py` | makes an `AcShown` for records of Assetto Corsa |
| B | `src/rdc/games/ac_files.py` | **new**: finds the game; reads map and corner names |
| B | `frontend/src/live/ac.ts`, `frontend/src/pages/live/ac/` | **new**: types and both views |
| B2 | `src/rdc/analysis/zones.py` | the comparison of two laps becomes a function without the library: `compare_zones` |
| B2 | `src/rdc/live/ac/coach.py` | **new** |
| C | `src/rdc/games/ac_addon/rdc_cars/rdc_cars.py` | **new**: the add-on, in the Python 3.3 of the game |
| C | `src/rdc/games/ac_addon/install.py`, `cli/main.py`, `launcher/app.py` | **new**: install, remove, state |
| C | `src/rdc/capture/memory.py`, `src/rdc/wire/ac/cars.py` | reads and saves the add-on's memory; **new** parser |
| C | `src/rdc/ingest/ac/cars.py` | **new**: places and gaps, used live and by the library |
| C | `src/rdc/ingest/ac/builder.py` | fills the tables of the other cars that F1 23 has |

## 4. Interfaces and data
### 4.1 From the recorder to the live service
The record as it is saved: the header of 29 bytes, then the content. Sent to `127.0.0.1:20778`, without waiting, once.

| Record | Size | When |
|---|---|---|
| state | 713 bytes | as it is saved: at the start of the drive, and after a change |
| copy | 929 bytes | 62.5 per second; 1 per second in a pause |
| file | 0.3 to 2 KB measured | at the start of the drive. IF it is larger than 60,000 bytes, it isn't sent |
| cars, names (step C) | §4.6 | as it is saved |

Live service and page receive with a buffer of 65,536 bytes instead of 2,048 and 4,096.

IF a receiver gets a copy of a drive whose state it doesn't have, because it was started later, it reads the first records of that recording in a second thread: up to the first copy.

### 4.2 The engine
Both engines have these methods. `LiveEngine` gets `game = 0` and `driving`, and nothing else changes.

```python
class Engine(Protocol):
    game: int                                  # 0 F1 23, 1 Assetto Corsa
    session_changed: bool
    def feed(self, payload: bytes, now: float) -> bool   # True: send a FAST frame
    def active(self, now: float) -> bool       # a drive runs, also in a pause
    def driving(self, now: float) -> bool      # the car was driven in the last 2 s
    def fast_frame(self, now: float) -> FastFrame
    def car_frame(self, now: float) -> CarFrame
    def session_frame(self, now: float) -> SessionFrame

class GameSwitch(Engine):                      # holds one engine per game
    def __init__(self, engines: Mapping[int, Engine])    # packet format -> engine

class AcEngine(Engine):
    drive: AcDrive                             # replaced when the number of the drive changes
    reference: ReferenceLap | None
    def delta_ms(self) -> int | None
    def fuel(self) -> Fuel                     # §5.4
    def lap_now(self) -> tuple[bool, str | None]   # counts, or why not
```

`CarFrame` gets the fields of `wheel-interface.md` §4, all `None` at first, and `game: int = 0`. `SessionFrame` gets `game: int = 0`. With `game` 0, the encoder writes the 59 bytes of today.

### 4.3 Messages for the page
The same stream and the same names of messages. `drive` gets `game`: `"f1_23"` or `"assetto_corsa"`. For Assetto Corsa the content is:

| Message | Per second | Fields |
|---|---:|---|
| `drive` | on change | `uid`, `game`, `kind` (`practice`, `race`), `track`, `car`, `length_m`, `laps_total`, `shape`, `shape_from` (`game`, `lap`), `corners` [{`name`, `from_m`, `to_m`}], `addon` (`running`, `missing`, `other_version`) |
| `fast` | 20 | `t`, `lap`, `lap_ms`, `dist`, `x`, `z`, `delta_ms`, `expect_ms`, `counts`, `why_not`, `pit` (0, 1 lane, 2 box), `sectors`, `brake`, `pos`; step C: `gap_ahead`, `gap_behind` |
| `car` | 5 | per tyre: `in_c`, `mid_c`, `out_c`, `core_c`, `psi`, `wear`; `tyre`, `tyre_age`, `fuel_l`, `fuel_laps`, `fuel_spare`, `fuel_off`, `bias`, `damage`, `air_c`, `track_c`, `grip` |
| `laps` | on change | per lap: `lap`, `ms`, `sectors`, `counts`, `why_not`, `tyre`, `age`, `pos`, `stop_s` |
| `race` | 2 | `place`, `place_at` (`line`, `live`), `start_place`, `finished`, `reference` {`ms`, `from`, `differs`}; step C: `cars` |
| `coach` | on change | §4.4 |

`null` is always "not available", never 0.

### 4.4 The coach
```python
@dataclass(frozen=True)
class Corner:
    zone: int
    name: str | None          # None: the page writes "Corner 4, at 1,488 m"
    at_m: int
    from_m: int               # the zone, for the map
    to_m: int
    loss_ms: int
    brake_m: int | None       # above 0: braked later than on the reference lap
    slowest_kph: int | None   # above 0: faster
    throttle_m: int | None    # above 0: full throttle later

@dataclass(frozen=True)
class Coach:
    lap: int
    reference: str | None     # "lap 2 of this drive"
    differs: tuple[str, ...]  # what wasn't the same on that lap
    zones: int | None         # how many were compared
    lost: tuple[Corner, ...]  # up to 3, the largest loss first
    best: Corner | None
    why_none: str | None      # no_reference, pit, off_track, incomplete, first_lap
    pace_s: float | None      # per lap, above 0: slower
    pace_laps: int            # from so many counting laps
    tyre: str | None
    tyres: tuple[TyreAgainstBest, ...] | None
```

`zones.compare_zones(lap, reference, zones) -> list[dict]` is what `drive_zones` does today for one lap. Both use it, and both get their channels from one function, with the same 32-bit numbers.

### 4.5 New columns (step A)
Empty for F1 23, and joined by name as in 012.

| Table | Column | For |
|---|---|---|
| laps | `pit_box_ms` | time in the pit box, on the lap of the stop (R1.5) |
| session | `start_position` | place at the start (R1.3) |

The tyre before and after a stop comes from the stints. Whether the race was finished is `ended_naturally`, as today.

### 4.6 The add-on's memory (step C)
Two areas in the PC's memory, made by the add-on. Little-endian.

| Area | Content |
|---|---|
| `rdc_ac_cars` | header of 32 bytes: `RDC1`, layout (u16), cars (u16), counter (u32), process number of the game (u32), clock in s (f64), own car (u16), rest 0. Then 64 places of 32 bytes |
| one car | position on the lap (f32), finished laps (i32), last lap and best lap in ms (i32), speed (f32), x and z (f32), place by the game (u8), place at the line (u8), flags (u8: connected, box, pit lane, finished), rest (u8) |
| `rdc_ac_names` | header of 16 bytes with its own counter, then per car 32 bytes of name and 48 bytes of car model, UTF-8 |

- The add-on makes the counter odd before it writes and even afterwards. The recorder takes only even ones that are the same before and after reading.
- It writes 10 times per second. With 30 cars, that is about 36 MB per hour, to the 0.21 GB of today.
- IF the process number isn't that of the running game, the area is old and isn't used.

| New record | Content | Written |
|---|---|---|
| 3 cars | header and the cars that exist, as read | when the counter changes, while driving |
| 4 names | `rdc_ac_names`, as read | at the start of the drive, and when it changes |

## 5. Behaviour
### 5.1 Rules for a race (step A)
| Rule | How |
|---|---|
| Time driven | `first.session_time_left` is replaced by the next copy as long as it is infinite. Tried with the recorded race: all 5 lap times are right |
| Place at the start | the place in the first copy |
| Place after a lap | the place in the copy in which the number of finished laps rises, not the last one before it. At the first line, the place changed from 7 to 1 in exactly that copy |
| Stop | from the first copy in the box to the first one outside it, in a race and before the finish. Its time is the time between them |
| Tyre change | D5. The wear counts as equal if the four values are within 0.002, and as a jump if one of them changed by more than 0.01 |
| Stint | begins after a tyre change, and nowhere else. The lap with the change is the last one of the old stint, as today |
| Finish | D6. Every later copy is ignored: no lap, no stop, no time off the track |
| Not finished | the recording ends before the finish. The laps stay, `ended_naturally` is false, and the page says "You left the race on lap 4" |
| Race without a number of laps | waits, like a type that wasn't measured (R1.9) |

Tried on the recorded race: one stop of 28.7 s on lap 5, one tyre change from Medium to Soft, finish with lap 5, and 12,722 copies after it ignored. In four practices: no change and no stop.

Assetto Corsa gets its own version of processing, 1.7.0, and only its drives are processed again. F1 23 stays at 1.6.1. So `catalog.stored_ingest_versions` also has to give the game of each drive, and `pipeline.py` and `library.py` compare with the version of that game.

### 5.2 Passing on
1. `MemoryRecorder` gets a function `forward(payload)`, which is the recorder's own `_forward_datagram`. The standard is none.
2. The writer thread calls it in `_append`, before it writes. An error there is counted and ends there.
3. It has a socket of its own, because two threads use it.
4. After the recorder was closed or the game has ended, nothing is sent. The receivers see that from the silence.

### 5.3 Which game is shown
```mermaid
stateDiagram-v2
  [*] --> None
  None --> Game: a car is driven
  Game --> Game: pause, as long as no other game is driven
  Game --> Other: 2 s without driving, and the other game is driven
  Other --> Game: inactive FAST and SESSION, then the new SESSION
  Game --> None: 2 s without any record
```

- **Driving** is, for Assetto Corsa, a copy with the status "live"; for F1 23, a packet of a session.
- `FrameScheduler`: for a game with a number from 1, `SESSION` goes out before the first active `FAST`. For F1 23 the order stays.
- **Pause:** the drive stays active, and `data_age_ms` counts from the last copy while driving. So the wheel says `DATA STALE` after 200 ms, and the page greys its values after 2 s.
- **Shown values** are in `wheel-interface.md` §5.

### 5.4 Values of the engine
| Value | How |
|---|---|
| Distance | position on the lap × length of the circuit, as in the library |
| Reference lap | the best counting lap of this drive. Until there is one, the best counting lap of an earlier drive with the same circuit, layout and car, whatever its tyres and assists. What differs is named, with the rule of the Compare page |
| Difference | lap clock − time of the reference lap at the same metre. Not available in the pits, before the line, and where the reference has a gap |
| Expected lap | reference lap time + difference |
| This lap counts | `evaluate_ac` with what was seen so far. Lap 1 of a race: "first lap" from the start |
| Fuel per lap | the middle of the last 3 full laps without the pits. Not available before the first one |
| Fuel, laps | fuel ÷ fuel per lap |
| Fuel to spare | fuel in laps − laps to the finish. Laps to the finish = laps of the race − finished laps − position on the lap; before the first line crossing, the position counts below 0 |
| Fuel use switched off | the game's setting `aid_fuel_rate` is 0. Checked with 12 drives: 9 with 0, and the fuel never fell in them |
| Tyre age | laps since the change; unknown if tyre wear is switched off |
| Sector times | from `AcDrive`, as in the library |

At the end of a lap, its trace is made in up to 27 ms (measured). The first one took 120 ms, so the service makes an empty one when it starts.

### 5.5 The page
**Opening during a drive:** the live records go to a first state. A second thread reads all recordings of this drive into a new one, up to the number of the first live copy. Then it takes the records that arrived meanwhile and replaces the first one. Same method and limits as for F1 23.

**"Everything"**, as in the pictures of 2027-01-01, in today's colours:

| Row | Left | Middle | Right |
|---|---|---|---|
| 1 | Difference, expected lap | Lap, whether it counts | Place, fuel |
| 2 | "Work on this next lap" (B2; until then: sectors of this lap) | Map with the driver; lost corners in orange (B2) | Tyres: 3 surface temperatures, pressure, wear |
| 3 | Pace (B2), air, track, grip, brake balance, damage | Your laps | Cars around you (C). Without the add-on: one sentence, and from step C on also how to get it |

The place for the next stop (decision 6) is below the cars, and stays empty of numbers: "No plan for stops in this version".

**"While driving"**: lap and place small, one warning, difference and expected lap very large, fuel, and the gaps (C). Without the add-on, difference and fuel use the free space. Sizes as in 010 §5.7.

| # | Warning, most important first | Starts | Ends |
|---|---|---|---|
| 1 | New damage | a value rises by 1 or more | after 20 s |
| 2 | Fuel: 0.6 laps short | ≤ −0.1 laps to spare | ≥ +0.1 |
| 3 | This lap doesn't count: off the track | the rule says so | next lap |
| 4 | Front left: 2.1 psi above your best laps (B2) | §5.6 | §5.6 |

**Map:** each second point of the game's line, closed if its ends are less than 60 m apart. Of 45 layouts, 38 are closed, 6 are open roads (hill climb and drag strips), and 1 has no line: there the map comes after the first full lap.

**Corner names** from `data/sections.ini`: position × length. IF two zones have the same name, they get a number: "Hatzenbach 1". IF a zone has no name, the page says its number and distance.

**The game's folder:** Steam's folder from the registry, then `libraryfolders.vdf` and `appmanifest_244210.acf`. IF it isn't found, map and names work as if the game had none.

### 5.6 The coach (step B2)
1. A lap ends, and a worker thread gets its channels and those of the reference lap. This is the lap that was the reference **during** the lap.
2. It gives no advice if there is no reference, the lap touched the pits, was off the track, has a gap, or is the first lap of a race (standing start). The page says which.
3. Zones: those of the fastest counting lap of this circuit and car, in the library or in this drive.
4. `compare_zones` gives loss and differences. The three largest losses of at least 30 ms are shown, and the zone with the largest gain.
5. For the first one, what was different is named from 3 m, 3 km/h and 3 m on. Below that it is left out (R8.2).
6. **While driving**, the line appears with the result and stays until 10 s after the line. It hides while the brake is above 20 %. IF it was visible for less than 5 s by then, it comes back after the corner, until 30 s after the line at most.

| Value | How |
|---|---|
| Pace | from 4 counting laps since the last tyre change: the middle of the slopes between all pairs of the last 10. From −0.03 to +0.03 s: "steady" |
| Tyres against the best laps | average of the last full lap against the middle of the up to 5 fastest counting laps with the same circuit, layout, car and tyre name. IF there are fewer than 3, the page says so |
| Warning | pressure ≥ 2.0 psi or middle surface ≥ 15 °C above. Ends 0.5 psi or 3 °C lower. **Provisional**: three counting laps of one drive were within 1.4 psi and about 5 °C. Checked again in the drives of step B2 (R8.11) |

Locked wheels, spinning wheels and the limit of the steering force aren't shown in this version (R8.9).

### 5.7 The add-on (step C)
**C starts with a trial.** A small add-on writes everything that §4.6 needs, and Enzo drives one race of at least 8 laps, with cars of similar speed, two overtakes and a stop. Only after that are §4.6 and this section final. IF the trial shows something else, requirements and design are changed and approved again.

| Question for the trial | Accepted if |
|---|---|
| Can the add-on make a shared memory, and the recorder read it? | every value arrives |
| Time per picture of the game, 20 cars | ≤ 1 ms |
| Position, laps, last and best lap of each car | the lap times fit the line crossings within 0.1 s |
| Does the game's own live place fit? | as calculated here, or the difference is understood |
| Pit box, pit lane, finished, a car that left | seen and understood |

| Value | How |
|---|---|
| Progress of a car | finished laps + position on the lap. Before its first line crossing, a position above 0.5 counts below 0 |
| Place | order of the progress. After the finish, a car keeps the place in which it crossed the line |
| Gap | the time since the car ahead was at the place where the one behind is now, from the last 2 laps of each car, with a straight line between two values |
| One lap or more apart | laps instead of seconds |
| In the pits, leading, last | as for F1 23 today |
| Add-on silent for 2 s | places and gaps are "not available", as in step B |

**Library:** the tables `field` and `field_laps` are filled as for F1 23. Then the Race page shows the full race. IF only the own car is in them, it shows the page of step A.

**Installing:** `rdc ac-addon install`, `remove` or `status`, and one button in the recorder window.
- It copies the folder `apps/python/rdc_cars` with a file that names its version. Nothing else is touched.
- It refuses while the game runs, or if a folder with this name isn't ours.
- Then it says: 1. Start the game. 2. Options → General → UI Modules: tick "rdc_cars". 3. Drive. The trial confirms these words.
- The recorder window says "Add-on: running", "not running" or "other version: replace it".

**Names:** `tools/make_ac_fixture.py` removes the names of other drivers, as it does today with the driver's own.

## 6. Errors and limits
| Case | What happens |
|---|---|
| Live service isn't running | Passing on fails silently. The recording goes on |
| A copy can't be read | It is left out, and said once in the log |
| Unknown version of the shared memory | It is recorded as today. Wheel and page say "not available" |
| Live service started during a drive | It reads state and files from the recording. Laps before that are missing on the wheel; the page has them all |
| New drive, or restart | A new number, so a new state. Nothing old stays |
| The map or the names can't be read | §5.5: as if the game had none |
| The add-on has an error | It catches it, writes it once into the game's log, and stops writing |

**Not in this version:** flags, penalties, races by time, and the DRS and battery values of cars that have them. They need a real recording first.

## 7. Limits of time and load
| Limit | Basis |
|---|---|
| Q1: ≥ 50 fast values per second | 62.5 copies per second, one frame for each |
| Q2: ≤ 100 ms to the page | 45 ms at most until the next `fast`, plus the way |
| Q4: ≤ 10 % of the processor | 62 µs × 62.5 = 0.4 % of one core for the lap rules, in service and page each |
| Serial line | `FAST` and `CAR` need less than half of 115,200 baud |

## 8. Text for the constitution (version 1.7.0)
Approved by Enzo on 2027-01-01, and in the constitution since then.

| Place | New text | Needed for |
|---|---|---|
| Principle I, first sentence | "Every UDP datagram received, and every copy taken of a game's shared memory **or of the shared memory of this project's own add-on**, MUST be appended to a raw log before any parsing, filtering, or interpretation occurs." | C |
| Principle I, order of passing on | "**The forward of principle II may come before the append, because it doesn't interpret anything.**" | B. It describes what F1 23 does today |
| Principle II, first sentence | "… one non-blocking forward of each datagram **and of each record of a game's shared memory** to a single loopback port for the live service." | B |
| Principle II, last sentence | "The recorder MUST NOT write to a game's memory, files or settings. **An add-on for a game MAY be installed or removed only by a separate command that the owner starts. It MUST touch only the add-on's own folder. The add-on MUST only read from the game, and MUST NOT send anything outside this PC.**" | C |

## 9. Change in the vault (map of the system)
A second proposal, written after the approval of this design and approved before any code of step B. The first part, for the Wheel, is merged.

| Note | Change |
|---|---|
| Recorder | passes the records of Assetto Corsa on; in step C, reads the add-on |
| Live wheel feed | two engines, and the choice of the game |
| Analysis app | live page for Assetto Corsa, with the coach |
| New: add-on for Assetto Corsa | runs inside the game, step C |
| New interface: shared memory of the add-on | §4.6, step C |

## 10. Changes to the requirements
Found while writing this design. Approved 2027-01-01, and made in `requirements.md`.

| Req | Today | Proposed | Why |
|---|---|---|---|
| R1.10 | "The practices that are in the library today SHALL keep their values" | "… SHALL keep their values, **except where a tyre change was shown that didn't happen**" | Version 0.3.0 has a mistake: at least three of the ten test practices show a tyre change on lap 1, because the game's wear value also gets slightly better while driving (D5). So the tyre temperatures and pressures of that lap come from its first moments only (always 80 °C and 24.6 psi), and lap 2 is shown as a new stint. Lap times and whether a lap counts are right |
| R2.13 | The drawing comes with the design | The layout is drawn in the project F1 Steering Wheel | Enzo's decision of 2027-01-01. Already changed, here and in `wheel-interface.md` |
| R8.11 | The design sets the limit | The limit in §5.6 is provisional | Too few counting laps exist |

## 11. Where each requirement is answered
| Req | Where | Req | Where |
|---|---|---|---|
| R1.1, R1.9 | §3 step A, §5.1 | R4.1 to R4.6, R4.9 | §5.7 |
| R1.2 to R1.8 | §4.5, §5.1 | R4.7 | D13, §4.6 |
| R1.10 | §10 | R4.8, R4.10 | §5.7 |
| R2.1 to R2.9 | §5.2, §5.3, `wheel-interface.md` §5 | R5.1 to R5.4, R5.6 | §5.7 |
| R2.10 to R2.14 | §5.3, `wheel-interface.md` §3, §6 | R5.5 | D12, §4.6 |
| R3.1 to R3.3 | §4.3, §5.5 | R6.1, R6.2 | §4.2, D11 |
| R3.4 to R3.6 | §5.4 | R7.1 | §3 step A |
| R3.7, R3.10 to R3.12 | §5.5 | R8.1 to R8.11 | §4.4, §5.6 |
| R3.8, R3.9 | D10, D1 | Q1 to Q8 | §7, D2, D9, §5.7 |
