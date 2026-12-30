# New Pages: Design

> Status: approved 2026-12-27, with the amendment in section 8
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
The server works out every number and every sentence about driving. The page only draws them. So a number is the same wherever it is shown, and `pytest` can check it on real laps.

```mermaid
flowchart LR
  RAW[Raw recordings] --> ING[Ingest<br/>+ setup per lap]
  ING --> ST[(Session files)]
  ST --> Z[analysis/zones.py]
  ST --> RA[analysis/race.py]
  ST --> C[analysis/compare.py, car.py]
  ST --> L[analysis/library.py<br/>circuits, setups]
  Z --> API[HTTP API]
  RA --> API
  C --> API
  L --> API
  API --> P[Pages: Home, After the drive,<br/>Lap, Car, Race, Month]
  W[Recorder window closes] -->|starts, if needed| LIB[Library]
  LIB -->|summary ready| B[Browser opens After the drive]
```

### Measured before writing this
On the real library, 2026-12-27 (51 sessions).

| What | Result | Meaning |
|---|---|---|
| Read all 71 laps of the longest race at once, 6 columns (median of 7) | 0.041 s, slowest 0.082 s | Zone results need no preparation (requirements, risk 4) |
| Find the zones of a lap, and work through all laps | 0.02 s + 0.004 s | |
| Number of zones, by the lap used to find them | Interlagos, car type 8: 6 or 7 in six drives. Silverstone, type 8: 8 or 9. Hungaroring: 10 or 11 | One lap must define the zones for everyone (D3) |
| Position worked out from lap times against the game's own | Equal on 476 of 477 laps in all races. On the other one, you passed a car at the line and the game's stored value was a moment old | The Race page can use it (D6) |
| Setups in 54 recordings | 51 hold more than one, but only one drive had a real change: Bahrain time trial, 19 December, front wing 25 to 24, front ride height 35 to 31, rear 39 to 35 and brake bias 63 to 64, from lap 18. The game also sends another setup briefly, mostly at the start and at pit stops | The last value can be wrong (D5) |
| Most frequent setup of each complete lap, all recordings | Finds that one change and no false one. In 5 recordings, the last, unfinished lap would be wrong | Only complete laps count (D5) |
| Time from the end of recording to a session in place: 99 minutes of race, 2.2 GB | 48.3 s | A one-hour drive needs about 30 s; the limit is 60 s (risk 6) |
| Sessions whose recording is gone | 0 of 51 | Every session can get its setup (risk 5) |
| Processing the whole library again | 259 s for 47 sessions | One time, in the background |

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | All numbers and sentences about driving come from Python | Work them out in the page, as the prototype does | One place for each number, and tested on real laps. The page only subtracts two values that it shows, such as two lap times or the two speeds of a chart | R6.3, R6.4 |
| D2 | Zone results are worked out when asked for, and not stored | Store them while processing | It takes under 0.1 s. Stored results would depend on other sessions, which principle VII forbids | Q1 |
| D3 | The fastest counting lap for each circuit and car type defines the zones of all laps there | Each drive defines its own; the first drive ever | Six drives gave two different counts. A fast lap has no odd slow points. **Cost:** a new best lap can change a zone's number, but it changes for all laps at once | R6.1 |
| D4 | A comparison uses the zones of the chosen lap's car type | Refuse laps of different car types | The current app allows them, and R11.1 shows the difference | R5.11, R6.1 |
| D5 | The setup is stored for each complete lap: the one sent most often during it | The last one of the session; every change | It ignores the short wrong values, and still shows a real change between laps | R8.6, R8.7 |
| D6 | Positions, gaps and pace of a race are worked out in `analysis/race.py` | Only the game's own position | The game's position of the other cars isn't stored | R10.1 |
| D7 | The ingest version changes, so every session is processed again once | A separate step that only adds setups | It uses what `007` built: in the background, one session at a time, and safe to interrupt | R8.6 |
| D8 | The library opens the summary. When the recorder window closes, it starts the library if none is running | The recorder window waits and opens it | The library already processes new recordings. The window can close at once | R4.6 |
| D9 | The summary always opens as a new browser tab | Change a page that is already open | An open page may be hidden, and the driver wouldn't see it | R4.6 |
| D10 | The page's address holds the page, drive, lap and reference | Keep them only in memory | The summary can be opened by address, and "back" and reload work | R2.5, R4.6 |
| D11 | One SVG chart and one SVG map, written for this app | Keep uPlot and the canvas map | Selecting a part, fading, unrolling and linking them already work this way in the prototype. One library less | R5.3, R5.6, R5.10 |
| D12 | The pointer position goes straight to the charts and the map, not through React | React state | React would draw everything again at each movement | Q2, Q3 |
| D13 | The new pages are built next to the old ones and replace them in one last step | Change page by page | `dev` never has half a design | R10.1 |
| D14 | No new package. Page logic is tested with Node's own test tool | Vitest, Playwright | Node 22 is installed and runs TypeScript tests with one option | Q5 |
| D15 | No game selector. A panel is shown when its data exists | Settings per game | Nothing but F1 23 is recorded yet. The selector in the prototype was only a preview | R1.6 |
| D16 | Car types are named in one table on the server. Type 8 stays "car type 8" | Guess the name | Requirements, risk 3 | R2.1 |

## 3. Structure
### Server
| File | Change |
|---|---|
| `src/f1dc/analysis/zones.py` | **New.** Zones, results per lap, usual loss, best zones joined, sentences (4.1) |
| `src/f1dc/analysis/race.py` | **New.** Positions, gaps, pace against a rival, events in words (4.2) |
| `src/f1dc/analysis/library.py` | **New.** Circuits with their outline, setups of all drives (4.3, 4.4) |
| `src/f1dc/analysis/compare.py` | Two more conditions: session type and car type (4.5) |
| `src/f1dc/store/catalog.py` | Read all laps of a drive at once; car type name in every session |
| `src/f1dc/store/schema.py`, `layout.py` | `setup.parquet` (4.4) |
| `src/f1dc/ingest/sessionizer.py`, `pipeline.py`, `__init__.py` | Setup per lap; ingest version `1.3.0` |
| `src/f1dc/api/routes/pages.py` | **New.** The routes in 4 |
| `src/f1dc/api/routes/sessions.py` | `limit` up to 5000 |
| `src/f1dc/api/processing.py`, `main.py` | Open the summary (5.1) |
| `src/f1dc/cli/main.py` | `open --after-drive` (5.1) |
| `src/f1dc/launcher/app.py` | When the window closes: mark the recorder as stopped and start the library (5.1). New name in the title |

`src/f1dc/capture/` and `src/f1dc/live/` aren't touched (Q6).

### Page: `frontend/src/`
| File | Holds |
|---|---|
| `main.tsx`, `App.tsx` | Navigation, recording status, processing line, which page is shown |
| `address.ts` | Read and write the address (4.6) |
| `api.ts` | Types and calls. An answer is kept until `library_revision` changes or a drive is deleted |
| `format.ts` | Lap times, signs, dates, positions. The only place that formats a number |
| `drives.ts` | From the list of drives: filters, marks for the fastest, lines on Home, the month's best laps |
| `theme.css`, `theme.ts` | Colours of both modes, remembering the choice |
| `parts/DrivePicker.tsx`, `DeleteDrive.tsx`, `CarDrawing.tsx`, `Logo.tsx`, `Conditions.tsx` | Parts used by several pages |
| `draw/cursor.ts`, `scale.ts`, `geometry.ts`, `Chart.tsx`, `Map.tsx`, `Replay.tsx` | Drawing (5.3 to 5.5). `scale` and `geometry` hold the calculations, so they can be tested |
| `pages/Home.tsx`, `AfterDrive.tsx`, `Lap.tsx`, `Car.tsx`, `Race.tsx`, `Month.tsx` | One file per page |
| `../tests/*.test.ts` | Tests of `address`, `format`, `drives`, `scale` and `geometry` |

Until the last step, the new pages start from `frontend/new.html`, with `new.tsx`, `NewApp.tsx` and `calls.ts` in place of `main.tsx`, `App.tsx` and `api.ts`.

Removed in the last step: `SessionLibrary`, `SessionDetail`, `Compare`, `CarData`, `Field`, `Timeline`, `DeleteSessionDialog`, `charts/`, `styles.css` and the `uplot` package.

The title of the page becomes "Racing Data Center", with `logo-icon.svg` as its icon. Fonts are Bahnschrift and Segoe UI, which Windows already has (Q5).

## 4. Interfaces and data
All routes start with `/api`. Errors keep today's form. Times are whole milliseconds, distances are metres from the start line, and `null` means "not known".

### 4.1 `GET /sessions/{uid}/zones?reference=<uid>:<lap>`
Without `reference`, it is the best lap of the drive. If there is none, it is the fastest full lap with a trace.

```json
{
  "defined_by": { "session_uid": "…", "lap_number": 19 },
  "reference": { "session_uid": "…", "lap_number": 19, "lap_time_ms": 89982 },
  "full_laps": 21,
  "enough_laps": true,
  "best_zones_joined_ms": 89714,
  "best_zones_gain_ms": 268,
  "zones": [
    { "number": 4, "start_m": 2104, "slowest_m": 2292, "end_m": 2517,
      "usual_loss_ms": 320, "brake_spread_m": 9.1, "typical_lap": 14 }
  ],
  "laps": [
    { "lap_number": 14, "counts": true, "zones": [
      { "number": 4, "brake_start_m": 2198, "slowest_kph": 71, "slowest_at_m": 2290,
        "full_throttle_m": 2371, "later_kph": 168, "loss_ms": 340,
        "sentence": "You were slower under braking." } ] }
  ]
}
```
- `laps` holds every full lap with a trace. `reference_zones` holds the same values for the reference, without `loss_ms` and `sentence`.
- With fewer than 3 full laps, `enough_laps` is `false`, and `best_zones_joined_ms`, `usual_loss_ms`, `brake_spread_m` and `typical_lap` are `null` (R4.5).
- A lap with a gap in its data where a value is needed gets `null` for that value.
- If no lap can define zones for the circuit and car type, `defined_by` is `null` and `zones` is empty; the laps are still listed, with empty zones. If the drive has no full lap with a trace, `reference` is `null`.
- `typical_lap` and `best_zones_joined_ms` are `null` if no lap counts.
- `best_zones_gain_ms` is the best lap minus `best_zones_joined_ms`.

```python
def find_zones(speed_kph: np.ndarray) -> list[int]                # slowest points, in metres
def zones_for(paths, track_id: int, formula: int) -> Zones | None # D3; kept in memory
def drive_zones(paths, session_uid: str, reference: LapRef | None = None) -> dict
```

**Finding the zones** (`find_zones`). Metre `i` is a slowest point when all of these are true:
1. `64 ≤ i < n − 64`, and no value is missing from 80 m before to 80 m after it.
2. It is the lowest speed in those 160 m.
3. The highest speed in the 320 m before it is more than 25 km/h higher.
4. The previous slowest point is more than 112 m away.

A zone ends halfway to the next slowest point. The first starts at 0 and the last ends at the end of the lap.

**Values of one lap in one zone.** `m` is the slowest point of the zone:

| Value | Rule |
|---|---|
| `brake_start_m` | First metre from `max(start, m − 350)` to `m` where the brake is above 20 %. `null` if it already is at the first of them, because the real point is earlier |
| `slowest_kph`, `slowest_at_m` | Lowest speed from `m − 60` to `m + 60`, inside the zone, and its metre |
| `full_throttle_m` | First metre after `slowest_at_m`, inside the zone, where the throttle stays at 95 % or more for 16 m |
| `later_kph` | Speed at `m + 100`, or at the end of the lap |
| `loss_ms` | Time this lap took from `start` to `end`, minus the time the reference took |

**Values of a drive in one zone**

| Value | Rule |
|---|---|
| `usual_loss_ms` | Median of `loss_ms` over the full laps except the reference, without values of 1500 ms or more, either way |
| `brake_spread_m` | Standard deviation of `brake_start_m` over the full laps, without safety car laps and without laps where the car was in the pit lane (`pit_status` not 0: the lap that enters it and the lap that leaves it). A lap on which the game only suggests a stop stays in. `null` with fewer than 3 values |
| `typical_lap` | The counting lap, not the reference, whose `loss_ms` is closest to `usual_loss_ms`; the later one if equal |
| `best_zones_joined_ms` | Best lap time plus, for each zone, the lowest negative `loss_ms` of the counting laps, or 0 |

The usual loss, the spread, the typical lap and the joined time always use the best lap of the drive, also when another `reference` is asked for.

**The sentence** (R6.4, R6.5). `braking` is the mean speed difference from the earlier braking point to the slowest point of the reference. `exit` is the difference in `later_kph`. `slowest` is the difference in `slowest_kph`. The first rule that fits is used:

| # | When | Sentence |
|---|---|---|
| 1 | `loss_ms` between −30 and 30, not included | "This zone was as good as on the reference lap." |
| 2 | `braking` and `exit` are both 3 km/h or more, either way | "You were slower under braking, then faster on the way out." (each with its own direction) |
| 3 | Only one of them is, and its direction agrees with `loss_ms` | "You were slower under braking." or "You were faster on the way out." |
| 4 | `slowest` is 4 km/h or more, and its direction agrees | "Your slowest speed was 6 km/h lower." |
| 5 | Otherwise | "The difference is spread over the zone, with no single clear cause." |

While the difference is below 30 ms, the page writes "equal" instead of a number. If a rule needs a value that is missing, there is no sentence.

Rule 2 is used only if at least one of the two agrees with `loss_ms`.

### 4.2 `GET /sessions/{uid}/race`
Error 409 `not_a_race` when the drive isn't a race or has no other cars.

```json
{
  "finished": true, "laps_recorded": 71, "total_laps": 71,
  "line_position": 2, "final_position": 3, "penalties_s": 6, "pit_laps": [14, 44],
  "start_rival": 1,
  "cars": [
    { "car_idx": 1, "name": "Paragnosis", "is_player": false, "place": 2,
      "best_lap_ms": 80419, "fastest_of_race": false, "stints": "…", "out_on_lap": null,
      "laps_behind": 0, "gap_ms": 900,
      "lap_ms": [84412, 82871], "position": [4, 3], "to_you_ms": [2100, 3200],
      "usual_pace_ms": -224, "you_faster_laps": 32, "laps_compared": 71 }
  ],
  "tyres": [{ "from_lap": 1, "to_lap": 14, "tyre": "Intermediate" }],
  "conditions": [{ "from_lap": 1, "weather": "light rain", "track_temp_c": 28, "air_temp_c": 23 }],
  "safety_car_laps": [4],
  "events": [{ "lap_number": 1, "kind": "overtake", "car_idx": 2, "other_idx": 19,
               "about_you": "lost", "text": "RadiantStyx passed you" }]
}
```

| Value | Rule |
|---|---|
| `position` | 1 + the number of cars with a smaller sum of lap times up to that lap. It stops at the first missing lap |
| `to_you_ms` | Sum of the other car's lap times minus yours. Minus is ahead of you |
| `laps_behind` | Laps you are ahead of it, minus if it is ahead. In a part recording: whole laps at the moment you ended your last lap |
| `gap_ms` | `to_you_ms` on your last lap, or `null` if the car didn't finish that lap |
| `finished` | The game's final result was recorded and holds your place |
| `place` | The game's final position. In a race recorded only in part: the order after your last lap |
| `out_on_lap` | The game's "retired" event for the car, or its final result "did not finish" or "retired". Corrected while building: counting missing laps called 18 lapped cars retired and missed 5 real ones |
| `usual_pace_ms` | Median of (its lap − your lap), without differences of 4 s or more. Minus means it was faster |
| `pit_laps` | Laps after which the age of your tyres went down. The in-lap mark isn't used: in one race it was set on five laps in a row |
| `start_rival` | The car placed just ahead of you, or the one behind if you are first (Enzo, 2026-12-27) |
| `kind` | `overtake`, `penalty`, `fastest`, `retired`, `winner`. Speed trap events are left out. A penalty of type 16 comes with every retirement, so it isn't shown as a penalty: it gives `retired` if the game sent no "retired" event for that car |
| `about_you` | `gained`, `lost`, `other` or `null` when you aren't involved |

Penalty texts name a cause only for corner cutting, because the numbers of the other causes haven't been checked.

### 4.3 `GET /circuits`
```json
{ "items": [ { "track_id": 3, "track_name": "Bahrain", "length_m": 5408,
    "drives": 7, "last_at": "2026-12-23T…", "outline": [[-392, 137], [-390, 105]],
    "best": [ { "session_uid": "…", "lap_number": 19, "lap_time_ms": 89982,
                "session_type_name": "Time Trial", "car_type_name": "F1 2023" } ] } ] }
```
- `outline` is one `[x, z]` point every 32 m, whole metres, from the lap that defines the zones. `drives` counts all drives with a full lap. A circuit without any full lap isn't in the list, because it would be an empty card. The fastest counting lap at the circuit gives the outline, whatever the car type.
- `best` has one row for each session type and car type. The big number on Home is the fastest of them, with its type (R11.3).
- Outlines are kept in memory under the lap they come from.

### 4.4 Setups
**Stored:** `setup.parquet` in each session's folder. One row per lap that has a lap time: `session_uid`, `lap_number`, and the 22 fields of `CarSetupData` with their names.
- While reading a recording, count each setup, without `fuel_load`, for the current lap. When the session is built, the most frequent one is the lap's setup; if two are equal, the later one. `fuel_load` is the first value of the lap that came with it.
- If the driver starts a lap again under the same number, only the setups since the last restart count. Corrected while building: on Bahrain lap 18, the setup of an abandoned try was sent almost as often as the right one (223 against 229 times).
- A lap driven before the recording started has a time from the game but no setup, so it has no row.
- In a race, a lap that the game marks as an "in lap" counts, unless the car was really in the pit lane. The game sets this mark for up to 10 laps before a stop, or without one. 20 laps in 4 races count from now on, and no best lap changes. Enzo's decision, 27 December.
- Safety car status 3 is the formation lap. It no longer counts as a safety car in `laps.parquet`.
- A setup whose values are all 0 is ignored. Without any complete lap or setup, there is no file, and the page says that the drive has no setup.

**`GET /setups`**
```json
{ "items": [ { "session_uid": "…", "setup_id": "a", "from_lap": 1, "to_lap": 12,
               "values": { "front_wing": 25, "rear_wing": 27 } } ],
  "waiting": 3 }
```
- One item for each run of laps with the same setup. `setup_id` is the same for equal setups in the whole library, leaving out `fuel_load`.
- `waiting` counts the drives that haven't been processed again yet, so the page can say so. A drive whose recording is gone isn't counted, because it would wait forever.
- The setup of a drive is the one of its best lap, or of its last lap if it has none. If it changed during the drive, the page lists each one with its laps.

### 4.5 Changes to today's answers
| Route | Change |
|---|---|
| `/sessions`, `/sessions/{uid}` | New: `car_type_name`. `formula` is already there |
| `/sessions`, `/sessions/{uid}` | New: `num_full_laps`, the laps with a lap time. `num_laps` also counts an unfinished last lap, so the page couldn't tell which drives to hide (R3.4) |
| `/sessions/{uid}/laps` | New: `has_trace`, as in `/laps?track_id=`, so the Lap page doesn't ask for the charts of a lap that has none |
| `/sessions` | `limit` up to 5000, so the page can load the list once |
| `/compare` | `context` gets `session_type_name`, `car_type_name` and `formula`; `differs` can hold `session_type_name` and `formula` |
| `/laps?track_id=` | New: `car_type_name` |
| `/compare` | `gap` is worked out by metre, not by row. Found while building: some laps have no row for the last 1 or 2 metres, so the gap at the line was up to 85 ms wrong, on 76 of 497 laps. `gap_ms` is `null` where one lap has no value |

| `formula` | `car_type_name` |
|---|---|
| 0 | F1 2023 |
| 5 | Supercar |
| Other | Car type *n* |

The other routes stay as they are.

### 4.6 Addresses
| Page | Address |
|---|---|
| Home | `#/` |
| After the drive | `#/drive/<uid>` |
| Lap | `#/lap/<uid>/<lap>?view=map&against=best&zone=4&from=2100&to=2600` |
| Car | `#/car/<uid>/<lap>?view=tyres` |
| Race | `#/race/<uid>?rival=1&show=positions` |
| Month | `#/month/2026-12` |

- `view` of Lap: `map`, `zones` or `replay`. `against`: `best`, `none` or `<uid>:<lap>`. Everything after `?` can be left out.
- Changing page, drive or lap adds a step to the browser's history. Changing anything after `?` replaces the current one.
- An address of a drive that doesn't exist shows the newest drive with a full lap.
- The navigation always leads to the chosen drive.

## 5. Behaviour

### 5.1 The summary after a drive
```mermaid
sequenceDiagram
  participant W as Recorder window
  participant L as Library
  participant B as Browser
  W->>W: closed: stop the recorder, write "stopped"
  W->>L: f1dc open --after-drive <time>
  alt no library is running
    L->>L: start without a page, process
  else one is running
    Note over L: the new one ends, the running one saw "stopped"
  end
  L->>L: new session in place
  L->>L: recorder still stopped? a counting lap?
  L->>B: open #/drive/<uid>
```
**Recorder window**
1. On closing, it stops the recorder as today, and then calls `clear_status`. Today a stopped recorder only counts as stopped after 10 s.
2. If the last status had `sessions_recorded` above 0, it starts `python.exe -m f1dc.cli.main open --after-drive <since>`, with the first `since` it saw in the recorder status. The library's console starts minimised and never takes the focus. It can be closed there, as today.
3. If that can't start, the window closes anyway. The drive is processed at the next opening of the library.

**Library**
- `f1dc open --after-drive <time>` works like `open`, but opens no page at first. If a library is already running, it ends with code 0 and does nothing.
- A running library already asks for the recorder status every 5 s. While the recorder is open, it remembers the earliest `since`, because the window restarts a recorder that failed.
- When a run of the processing ends, it looks at the sessions made from recordings that started at `since` or later. The time is in the recording's file name.
- It opens the summary of the newest one with a counting lap, once, and only if the recorder is still stopped (R4.7).
- If there is none, nothing opens (R4.8). A library started with `--after-drive` that has shown no page then ends by itself.
- It doesn't wait for the compression: the session is ready before that.

### 5.2 Choosing and deleting a drive
- The page loads `/sessions?limit=5000` once, and again when `library_revision` changes or a drive is deleted. Filters, marks for the fastest drives (R2.7) and the month's best laps (R9.2) are worked out from this list.
- A key for "comparable" is used everywhere: circuit, session type and car type. The lines on Home also need the same assists (R3.4).
- "Earlier" and "Later" go through all drives with a full lap, whatever the filters are.
- Deleting uses today's route and its checks, which already give the reasons in R12.5 and R12.6. The window shows the server's text. For "busy" it is: "New recordings are being processed. Try again when they are done."
- After deleting: load the list, the circuits and the setups again. If it was the chosen drive, choose the newest one that is left.

### 5.3 Chart: `draw/Chart.tsx`
```ts
<Chart title unit height lines={[{ values, colour, name, width }]} x={metres}
       range={[from, to]} onSelect={(from, to) => void} fill? invert? ticks? />
```
- Lines are drawn with at most 2 points per pixel: the lowest and highest value of each pixel column. Missing values leave a gap.
- **Pointing** calls `cursor.set(metre)`. Every chart, the map and the replay listen to `cursor` and move only their own mark (R5.3, D12).
- **Dragging** selects. Under 64 m, nothing happens. A selection sets `from` and `to` in the address.
- "Show the whole lap", a double-click or `Esc` goes back (R5.9).
- **Keyboard:** left and right move the mark by 10 m, with Shift by 100 m. Enter starts and ends a selection.
- Every chart has a name and the value at the mark in text.

### 5.4 Map: `draw/Map.tsx`
- `x` goes right and `z` goes down, both at the same scale. That is north up and not mirrored (R1.7).
- While comparing: thick orange where time is lost, thin blue where it is gained, grey where it is equal. "Lost" is a running difference that grows by more than 0.175 ms per metre over 192 m. The app looks at it every 8 m, because at every metre the noise of a real lap gives many tiny parts. Parts shorter than 64 m take the colour before them.
- Alone: thick for brake above 5 %, thin for throttle at 95 % or more.
- **Selection:** the map moves to the selected part in 0.6 s, and the rest fades to 35 %.
- **Unrolling:** the direction at each metre is scaled from 1 to 0 in 0.6 s, so the circuit becomes a straight line. Its left and right ends match the charts below (R5.10).
- With animations reduced in Windows, both change at once (Q4).

### 5.5 Replay: `draw/Replay.tsx`
- Time runs with `requestAnimationFrame`; the place of each car comes from `time_ms` in its trace. Between two metres it is a straight line.
- Your car is solid and the reference is an outline, so they can be told apart when they overlap. If one is outside the view, an arrow at the edge shows where it is (R7.2).
- Space plays and pauses. Left and right go to the previous and next zone. The speeds are 0.25, 0.5, 1 and 2.
- The first 3 s are measured; if fewer than 50 pictures per second are drawn, the trails behind the cars are left out.
- **"Watch it"** in a zone plays the zone from 350 m before its slowest place to 270 m after it, the same part as its close-up. It starts with repeating on, and doesn't start by itself.

### 5.6 Pages
The look, texts and order follow `prototype.html`. It stays on Enzo's PC and isn't committed, because it holds real lap data. What this section adds isn't in the prototype.

| Page | Calls | Added to the prototype |
|---|---|---|
| Home | `/circuits`, `/zones` of the newest drive | Type and car type with each best lap |
| After the drive | `/sessions/{uid}`, `/laps`, `/stints`, `/zones` | Marks (started late, ended early, data lost, kept, several parts), weather, assists, AI difficulty. "All laps" opens a table with sectors, tyre, age, wear, position and the reason for not counting |
| Lap | `/compare` or `/trace`, `/zones`, `/excursions` | "Conditions": what differs, or that they were the same (R11). "Compare with…" chooses a lap of another drive. "More charts" opens steering, gear, engine speed, forces, tyre and brake temperature and the gap ahead. Places off the track are marked on the map |
| Car | `/car`, `/laps`, `/zones`, `/trace` when a tyre is chosen, `/setups` | "All values" opens a table with settings, condition, warnings, penalties and energy per lap |
| Race | `/race`, `/tyre-sets` | None |
| Month | None of its own | A list to choose from when a circuit has several drives that day |

- Every page shows the recording status at the top right. The full warning is shown while nothing is being recorded, with today's text.
- The Live page isn't in the navigation until it has its own spec.
- A chart whose values never change is replaced by a sentence, such as "The game kept every tyre at 100 °C in this drive" (R8.4).

### 5.7 Colours
The colours are those of the prototype, as variables in `theme.css`. Only the light grey of the reference is darker, because `#5f6e69` has a contrast of 4.41 and R1.3 asks for 4.5. It is now 4.68, the lowest in this table.

| Use | Light | Dark |
|---|---|---|
| Background, panel | `#e6eae8`, `#f7f9f8` | `#161b1d`, `#20272a` |
| Text, quiet text | `#17211f`, `#53615d` | `#edf2f0`, `#9daba7` |
| You, reference | `#b3126f`, `#5b6a65` | `#ff6fb5`, `#a9b7b2` |
| Time lost, time gained | `#a84300`, `#0b62a8` | `#ff9a3d`, `#62b5f5` |

The mode is set before the first drawing, so the page never flashes in the other one.

### 5.8 Where each requirement is handled
| Req | Where |
|---|---|
| R1.1, R1.2, R1.3, R1.4 | `App.tsx`, `Logo.tsx`, `theme.ts` (Windows' mode until the driver chooses, then `localStorage`), 5.4, 5.7 |
| R1.5, R1.8 | Every page: columns go below each other under 1100 px; only buttons, links and form fields react to clicks, and charts have keys (5.3) |
| R2.1 to R2.4, R2.6 | `DrivePicker.tsx`, 5.2. Dates are two date fields, from and to; the prototype doesn't have them |
| R3.1 to R3.3, R3.5 | `Home.tsx`, 4.1 (`usual_loss_ms`, `typical_lap`), 4.3 |
| R4.1 to R4.4 | `AfterDrive.tsx`, 4.1. Laps that don't count are hollow |
| R5.1, R5.2, R5.7 | `Lap.tsx`: total from `/compare`, zones from 4.1, the selected part from the running gap at its two ends |
| R5.4, R5.5 | `against=none` in the address; "My best lap" chooses the best lap |
| R5.8 | `from` and `to` stay in the address when the lap changes |
| R6.2 | The table of a zone, with the values of 4.1 |
| R7.1, R7.3, R7.4 | `Replay.tsx`, 5.5 |
| R8.1 to R8.3, R8.5 | `Car.tsx`, `CarDrawing.tsx`. Battery only if `ers_start_mj` has values |
| R8.8 | The setup view shows no lap times next to a difference, and has no sentence about time |
| R9.1, R9.3 | `Month.tsx` |
| R11.2 | `differs` is empty: "The conditions were the same" |
| R12.1 to R12.4 | `DeleteDrive.tsx`, 5.2 |
| Q7 | Nothing new is loaded before the browser opens. The start is measured again with `tools/check_fast_start.py` |

## 6. Errors and limits
| Case | Detection | Response | Req |
|---|---|---|---|
| A drive has no counting lap | `best_lap_number` is `null` | The fastest full lap is the reference, and the page says so | R4.5 |
| No lap at the circuit can define zones | `zones_for` returns `None` | Lap shows charts and map without zones, with one sentence | R1.6 |
| A lap has no trace | 409 `trace_unavailable`, as today | The server's text instead of the charts; the lap can't be chosen for the replay | R1.6 |
| The setup isn't stored yet | `waiting` above 0 | "Setups are still being read: 12 drives left" | R8.6 |
| A race without other cars, or not a race | 409 `not_a_race` | One sentence and a button to the newest race | R1.6 |
| The library doesn't answer | The call fails | "The library isn't running. Open it from the desktop." What is on the page stays | Q5 |
| The recorder starts again before the summary is ready | `read_status` just before opening | No summary opens | R4.7 |
| The recorder window is ended by force | Nothing runs | No summary. The next opening of the library processes the drive | R4.6 |
| Deleting is refused | The server's error | Its text in the window; nothing changes | R12.5, R12.6 |
| Damaged zone results for one lap | Missing values | `null` for that value, shown as "–" | R1.6 |

**One-time cost:** the first opening after this change processes all 51 sessions again, for about 5 minutes, in the background. The library works meanwhile, but deleting is refused as "busy", a drive's setup appears only when its turn has come, and a new drive may wait for its turn, so the 60 s of R4.6 don't hold then. The recordings aren't changed.

## 7. Before code
| Step | Who |
|---|---|
| Amendment of the constitution (section 8) | Enzo approves the text together with this design |
| Vault branch `proposal/008-new-pages`: `F1DC HTTP API`, `Parquet and DuckDB`, `Process control`, `Recorder status`, `Analysis and API`, `Web app`, `Ingest`, `Data store` and `Launcher and CLI` change | Claude wrote it on 2026-12-27; Enzo approves |

## 8. Amendment of the constitution, version 1.3.0
Two rules change, as Enzo decided on 2026-12-27 (requirements, decisions 13 and 14). Principle VI is marked non-negotiable, so it needs his explicit approval.

**Principle VI, first sentence**

> Any lap time displayed alongside another MUST carry its comparability context: session type, **car type,** assist settings, tyre compound and age, fuel load, weather, track temperature, and AI difficulty.

Added to its rationale:

> Measured 2026-12-27: the library holds laps of three car types. At Interlagos, the best race laps are 71.4 s with the 2023 F1 cars and 73.6 s with car type 8, so without the car type a change of car would look like progress.

**Development Workflow, first point**

> Feature order is fixed: session library and progression tracking first, **the car setup second, race and strategy analysis third**. Each builds additively on the same derived store.

Added:

> Showing what a race recording holds (positions, gaps, events) belongs to the session library. Predicting tyre life or strategy belongs to the Strategists project.
