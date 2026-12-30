# Live Page: Design

> Status: approved 2026-12-28 (7.1 with Enzo's change)
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`
> Look and wording: `prototype.html` in this folder. It holds real lap data, so it is never committed.

## 1. Overview
The recorder doesn't change. The program that feeds the wheel passes each packet on to the library, after the wheel has been served. The library keeps the picture of the race and sends it to the page 20 times per second.

```mermaid
flowchart LR
  G([F1 23]) -->|UDP 20777| R[Recorder]
  R -->|as today, 20778| W[f1dc live<br/>wheel first]
  W -->|new: 20779, never waits| H[Library<br/>live part]
  R -->|recording| F[(Recording)]
  F -->|the drive so far| H
  L[(Library data)] -->|earlier drives| H
  H -->|event stream, 20 per s| P[Live page]
  W -->|USB| Wheel([Wheel])
```

What this gives:
- If the page or the library fails, the recorder and the wheel don't notice it. They only send.
- The recorder still sends to one place, as principle II of the constitution demands.

### Measured before writing this
On copies of real recordings, 2026-12-28.

| What | Result | Used for |
|---|---|---|
| From the packet to a reader of the stream, 45 s at the real rate, two readers | middle 14 ms, 95 % within 32 ms, longest 58 ms; 16,005 of 16,005 packets arrived | D1, D2, Q1 |
| Work for the live state of all cars with 20 messages per second | 0.9 % of one core | D1, Q4 |
| Memory of the test server with the same packages | 243 MB | Q4 |
| Reading the drive so far from the recording | 1.05 s for 232 MB, so about 10 s for a race of 99 minutes | D4, R1.6 |
| Penalty for cutting corners, five races | 3 s at the 3rd, 6th, 9th and 12th cutting warning, 14 of 14 times, and never at another one | R5.7 |
| Rain forecast, the two races in which rain began | The game's forecast for +5, +10, +15 and +30 minutes switched to rain 5, 10, 15 and 30 minutes before the rain (± 0.1). Its chance of rain was only 32 to 35 % then | D9, R3.8, R5.1 |
| Engine temperature: highest of each lap, 12 races of 7 to 71 laps | The middle is 119 to 129 °C. The hottest lap was 1 to 9 °C above the middle of its race | D10, R5.3 |
| A pause of the game | It just stops sending, and its "paused" flag was 0 before every silence. Lost data looks the same | D11 |

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | The live state for the page is kept in the library's process. The wheel's process passes the packets on | In the wheel's process; a second port in the recorder | Reading the drive so far takes up to 10 s of work, which must not delay the wheel. The recorder may only send to one port | Q3, Q5, Q6 |
| D2 | The page gets a one-way event stream (server-sent events) | WebSocket | The page sends nothing. The browser reconnects by itself, and no package is needed | R1.2, Q1, Q7 |
| D3 | 20 messages per second. The page moves the map and the ring between two messages, at the speed of the screen | 60 messages | Same look with a third of the work | Q1, Q2, Q4 |
| D4 | When the page opens during a drive, live values show at once. The laps before are read from the recording, and then put in place | Keep everything from the start of the recorder | The library is often opened later than the drive starts | R1.6 |
| D5 | The recorder window gets a button "Live page". It opens the library on the page, and starts the library if needed | Open it by itself | One click, and nobody gets a page they didn't ask for | R1.1 |
| D6 | A library started with this button processes no recordings while the recorder is open | As today: once at the start | Processing would take power from the game | Q3, Q4 |
| D7 | The place after a stop, the wear and the loss are worked out in the page, from numbers the library sends | In the library | Dragging the lap must react at once, without asking the library | R4.5 to R4.7 |
| D8 | The plan is kept in the browser, one per drive | In the data folder | Nothing is written by the page, as the constitution demands. *Game control* can get it later through a route of its own | R4.13, decision 9 |
| D9 | Rain comes from the forecast's weather, not from its percentage | From a chance above 50 % | The weather was exact in both races; the percentage was misleading | R3.8, R5.1 |
| D10 | The engine is "hot" at 10 °C above the usual one. Usual is the middle of the highest temperature of each lap, in the last 5 drives with the same circuit, car type and type of session | One fixed limit | In 12 races, no lap was that far above its own race, so a normal drive gives no warning | R5.3 |
| D11 | Silence has one state for both causes: "No data for 12 s: paused, or the game stopped sending". The values stay, but greyed | Two states | They can't be told apart. This corrects R1.4 and R1.5 | R1.4, R1.5 |
| D12 | The time lost comes from this race after 3 stops of any car. Before that, the published value of real F1 (`live/stop_loss.py`, 24 circuits). Where there is none, from the driver's own stops in the newest race with the same circuit and car type. Else it isn't known, and the position is the game's own | A fixed 23 s; own stops first | A number without a source would be made up. Enzo chose the published values: on 13 real stops they forecast the place as often as the own stops (9 of 13) | R4.4, decision 7 |
| D13 | The best earlier lap must have the same car type, and its times are read by metre, not by row. **This also changes the time difference on the wheel** | Only on the page | The page and the wheel must not show different gaps. Closes point 3 of the next version in `Implementation.md` | R7.1, R7.2, risk 3 |
| D14 | The shape of the circuit comes from the newest drive there. On a new circuit it is drawn from the driver's first full lap | A list of circuits | Works for every game | R3.3 |

## 3. Structure
| File | Change | Responsibility |
|---|---|---|
| `src/f1dc/live/service.py` | changed | Passes each packet on, after the wheel (4.1) |
| `src/f1dc/live/config.py` | changed | `page_port`, 20779 |
| `src/f1dc/live/reference.py` | changed | Car type, times by metre, and what differs from the lap now (D13) |
| `src/f1dc/live/engine.py` | changed | `ReferenceLap` also carries date, drive, lap and what differs. Its times are filled by metre |
| `src/f1dc/live/board.py` | new | `Board`: every car's place, gap, laps, tyres and stops, and the driver's laps and events. No network, no clock of its own |
| `src/f1dc/live/messages.py` | new | Turns `LiveEngine` and `Board` into the messages of 4.3 |
| `src/f1dc/live/hub.py` | new | `Hub`: receives, reads the drive so far, sends to every open page |
| `src/f1dc/live/catch_up.py` | new | Reads the drive so far from the recording that is being written (5.1) |
| `src/f1dc/live/earlier.py` | new | From the library: usual engine temperature, own stop loss, shape of the circuit |
| `src/f1dc/live/stop_loss.py` | new | The published time lost in a stop, for 24 circuits (D12) |
| `src/f1dc/wire/f1_2023/session.py` | changed | `decode_forecast(buf)`: the forecast samples. Tested on bytes of a real recording (principle IV) |
| `src/f1dc/api/routes/live.py` | new | `GET /api/live` |
| `src/f1dc/api/main.py` | changed | Creates the hub, ends it with the library |
| `src/f1dc/api/processing.py` | changed | D6 |
| `src/f1dc/cli/main.py` | changed | `f1dc open --page live`. The library sets aside less memory (Q4) |
| `src/f1dc/launcher/app.py` | changed | The button "Live page" |
| `frontend/src/live/stream.ts` | new | Connects, keeps the last state, tells the parts what changed |
| `frontend/src/live/forecast.ts` | new | Formulas of 5.3. No page code, tested alone |
| `frontend/src/live/warnings.ts` | new | Rules of 5.5. No page code, tested alone |
| `frontend/src/live/plan.ts` | new | The plan (4.4) |
| `frontend/src/pages/Live.tsx` | new | Chooses the view and the state |
| `frontend/src/pages/live/Driving.tsx`, `Everything.tsx` | new | The two views |
| `frontend/src/pages/live/{Strip,Battle,Cars,Stop,Ring,Map,Tyres,Energy,Health,Weather,Laps,Happened,Warn}.tsx` | new | One part each |
| `frontend/src/address.ts`, `App.tsx`, `theme.css` | changed | Page `live`, shown last in the navigation, also when the library is empty; the two views use `view=drive` and `view=all` |

`src/f1dc/capture/` doesn't change.

## 4. Interfaces and data
### 4.1 From the wheel's process to the library
- UDP to `127.0.0.1:20779`: the bytes of each packet, unchanged.
- Sent after `scheduler.on_packet`, from a non-blocking socket. Every error is ignored. Without a listener nothing happens.
- `Hub` checks length, format and version with the wire registry. Unknown packets are skipped.

### 4.2 `GET /api/live`
- Answers `text/event-stream`, with `Cache-Control: no-store`. Only requests whose `Host` is loopback are answered.
- On connecting: `state`, then `drive`, `race`, `car`, `laps`, `log` with everything there is, then changes.
- A page that reads too slowly gets only the newest `fast`, `race` and `car`; nothing queues up. `laps` and `log` are always complete, because each one replaces the last.
- Each event has `seq`. A page that misses one of `laps` or `log` loses nothing, for the same reason.

### 4.3 Messages
Times in ms, gaps in s, distances in m, temperatures in °C, pressure in psi, shares in %. A value the game doesn't send is `null` (R6.4). Field names are the same for every game.

| Event | When | Holds |
|---|---|---|
| `state` | On change, and every 1 s | `state`: `no_recorder`, `waiting`, `live`, `silent`, `ended`; `silent_s`; `reading`: true while the drive so far is read; `problem`: `null`, `port`, `live_service`, `recorder`, `unsupported`, `incomplete` or `error`; `port`: the one that another program has |
| `drive` | New drive, or something new in it | `uid`, `kind` (`race`, `practice`, `qualifying`, `trial`), `track`, `length_m`, `laps_total`, `me`, `cars`: `[{name, number}]`, `shape`: `[[x, z], …]`, `earlier`: `{engine_c, engine_from, stop_loss_s, stop_from}` |
| `fast` | 20 per s | `t`, `lap`, `lap_ms`, `dist`, `pos`, `sector`, `s1`, `s2`, `counts`, `why_not`, `pit`, `gap` (to the reference lap), `expect_ms`, `cars`: `[[x, z, gap, pit], …]` |
| `car` | 5 per s | `tyres`: 4 × `{c, psi, wear, brake_c}`, `tyre`, `tyre_age`, `tyre_laps`, `battery`, `mode`, `used`, `gained`, `fuel_laps`, `engine_c`, `limiter`, `damage`, `faults`, `wear_parts` |
| `race` | 2 per s | `cars`: `[{pos, lap, last_ms, best_ms, pace_ms, tyre, age, stops, penalty_s, out}]`, `ahead` and `behind`: `{car, gap, change, line}`, `loss`: `{s, from, stops}`, `safety_car`, `yellow_m`, `yellow_parts`, `weather`, `forecast`: `[{min, weather, rain_pct}]`, `forecast_approx`, `air_c`, `track_c`, `window`, `game_rejoin`, `sets`: `[{key, type, wear, laps, faster_s, count}]`, `cuts`, `penalty_s`, `reference`: `{lap_ms, from, differs}` |
| `laps` | A lap ends, or time goes back | The driver's laps: `[{lap, ms, s1, s2, s3, counts, why_not, tyre, age, wear, pos, stop}]` |
| `log` | Something happened | The newest 60: `[{t, kind, a, b, value}]` |

### 4.4 The plan, in the browser
`localStorage["live-plan"] = { "uid": "…", "stops": 1, "lap": 33, "set": "16|0|28", "by": "engineer" }`
- It is valid while `uid` and the number of stops made are the same. After a stop it is empty (R4.12).
- `by` says who made the plan. Today it is always `engineer`. Later, a plan of Strategists has `strategists`, and it never replaces one of the engineer for the same stop (requirements, decision 13).
- `set` names the type, the wear and the laps left, not the index: the game's order isn't guaranteed.
- If the browser refuses to store it, the plan works until the page is reloaded, and the page says so.

### 4.5 Commands
| Command | Does |
|---|---|
| `f1dc open --page live` | As `f1dc open`, but opens `#/live` and starts with D6. If the library already runs, it only opens the page |

## 5. Behaviour
### 5.1 The hub
1. It starts with the first page that opens, and ends with the library. Until then it costs nothing.
2. It binds 20779. If another program has the port, `state` stays `no_recorder` and the page names the port.
3. A new `session_uid` starts a new drive, by itself. `uid` 0 is a menu and is ignored.
4. Silence: more than 2 s without a packet is `silent`. After the final result, or when the recorder window closes, it is `ended`, and the last values stay (R1.7).

**Reading the drive so far (D4):**
1. Buffer the live packets from the next full frame on, and show live values from them.
2. In a second thread, read the recordings of this `uid` (`<time>_<uid>.f1raw`, all parts, oldest first), up to the first buffered frame, into a new state. Of the packets sent 60 times per second, every 6th lap packet and every 30th of the others are enough.
3. The recorder writes in blocks, so the last seconds are missing at first: look again every 0.5 s, for 10 s at most.
4. Add the buffered packets and put the new state in place of the first one. If the file never catches up, use it with the gap: the laps come from the game's own lap list, so none is missing.

### 5.2 Every car
- **Gap** to a car: how long ago the car in front passed the place where the one behind is now. For this, each car's distance is kept for the last 3 laps, 20 times per second.
- **Change** of a gap: the gap now minus the gap when the driver was at the same metre one lap before. Not known if either car was in the pits in between, or if they changed places.
- **Lap times and sectors** of every car: from the game's lap list (Session History), as in the library (R7.4).
- **Pace**: mean of the last 4 laps, without laps more than 4 s slower than the best of them.
- If the game's time goes back (flashback), everything newer than the new time is dropped.

### 5.3 The stop
For a stop on lap *L*, with *n* laps to go until its end (a fraction, never below 0):

| Value | Formula |
|---|---|
| Gap to car *i* after the stop | gap now + limit(pace of the driver − pace of *i*, ± 1.5 s) × *n* + time lost. Ahead is positive |
| Position | 1 + the number of cars with a gap above 0, without cars that are out |
| "traffic" or "x s clear" | Distance to the nearest car on the road, lapped cars included; below 1.5 s is traffic |
| Time lost, measured | Lap in + lap out − 2 × the middle of the 3 normal laps before. Middle of all stops in this race, without laps behind a safety car |
| Wear on lap *L* | Worst wheel now + wear per lap × *n*. Per lap: worst wheel ÷ laps on this set, from 1.5 laps on; before that, the rate of the last set of the same type, else not known |
| New set lasts until | *L* + the game's laps left for this set |
| Two tyre types | Only in a race in which no rain tyre was used: warn if every set used so far and the chosen one have the same type |

- **Behind a safety car**, position, ring and time lost are "not known". This version doesn't measure stops behind one.
- **In the pits**, the plan stands still with the forecast from the moment of entering. The warning "planned lap passed" waits until the driver is out without new tyres.
- **After the stop**, the page compares position (10 s after leaving the pits) and time lost (end of the lap out) with that forecast.
- **The ring** has a circumference of one lap at the driver's pace. A car's angle is its gap ÷ that lap time, clockwise for ahead. Cars closer together than 18 px are drawn on three rings.

### 5.4 With penalties
The page shows "P5 with penalties" under the position, when it differs: every car's gap with its own penalty seconds added (R4.9).

### 5.5 Warnings, most important first
Each one starts and ends at different limits, so that it can't flicker.

| # | Warning | Starts | Ends |
|---|---|---|---|
| 1 | Safety car: no overtaking | It is out, real or virtual | It is in |
| 2 | Yellow flag: 420 m ahead | A yellow part within 1000 m, or here | None |
| 3 | New damage: front wing left 22 % | A part gets ≥ 5 points worse within 10 s | After 20 s |
| 4 | Penalty: 3 s | The game gives one | After 20 s |
| 5 | In the pits · Stop this lap: Soft · Planned lap passed | The plan | The plan |
| 6 | Rain in 10 min · Dry in 10 min | The first forecast with other weather than now, up to 30 min ahead. Counted down between two forecasts | It rains, or it is dry |
| 7 | Stop next lap: Soft | One lap before | On the lap |
| 8 | Fuel: 0.6 laps short | ≤ −0.1 laps | ≥ +0.1 |
| 9 | Engine hot: 138 °C, usually 127 | 10 °C above for 5 s | Less than 7 °C above |
| 10 | Tyres worn: 71 % · Tyres past their laps | Worst wheel ≥ 70 %, or no laps left by the game | New tyres |
| 11 | Smith is close: 0.8 s behind | < 1.2 s and ≥ 0.15 s closer than a lap ago | > 1.5 s |
| 12 | This lap doesn't count: track limits | The game says so | Next lap |
| 13 | Track limits: the next warning gives 3 s | Race, and two of three cutting warnings used | The third |

If the game marks its forecast as approximate, number 6 says "maybe".

### 5.6 The page
- Layout, sizes and words as in `prototype.html`. Colours from `theme.css`; orange and blue only for time lost and gained, yellow only for flags.
- `fast` doesn't go through React: the numbers and the map are written directly, as in the replay of spec 008.
- The map shows the cars 50 ms late, so that they move evenly. Numbers aren't delayed.
- Without a rival, a stop or a lap, a part says so in its own place (R6.2). In practice and qualifying the plan and the ring are left out, and the cars are in the order of their best laps (R6.3).
- The state `silent` greys all values and says how long. `no_recorder` and `waiting` fill the page with one sentence.

### 5.7 Where each part of the page is answered
| Req | Where |
|---|---|
| R2.1 | `Driving`: position, lap, warning on top; ahead, behind, gap to the reference lap and next stop in the middle; tyres right; battery, fuel, engine and cutting warnings below |
| R2.2 | At 1920 × 1080 on a 24-inch monitor: main numbers ≥ 70 px (about 14 mm high as text), what explains them ≥ 40 px, names of the fields ≥ 30 px |
| R2.3, R2.4 | A fixed grid as high as the window. A missing value is "–" in the same place |
| R3.1 | `Strip`: this lap with "counts" or "doesn't count", sectors, gap, expected lap |
| R3.2, R3.7 | `Battle`, `Cars` from `race` |
| R3.4, R3.5, R3.6 | `Tyres`, `Energy`, `Health` from `car` |
| R3.9, R3.10 | `Laps` from `laps`, `Happened` from `log` |
| R3.11 | The order of the prototype: only "Your laps" is below the first screen. The page is checked in a window of 1920 × 940, which is what a browser leaves of 1920 × 1080 |
| R4.1 | The flag on the race bar (mouse, and arrow keys), and nine boxes for the laps around it |
| R4.2, R4.3 | One button per kind of set, from `race.sets`; "lasts until" from 5.3 |
| R4.6, R4.8, R4.15 | 5.3 |
| R4.11, R5.4, R5.5 | 5.5. While driving shows the first, "Everything" up to five |
| R4.14 | A sentence in the plan |
| R5.2, R5.6 | Each warning is a sign, words and a number. No sound |
| R6.1 | `kind` of `drive` decides what is shown |
| R7.3 | `LiveEngine` already uses the library's own rule (`ingest.validity`) |
| Q8 | `theme.css`, checked with the page checks of spec 008 |

## 6. Errors and limits
| Case | Detection | Response | Req |
|---|---|---|---|
| Library not running, or it ends | Stream breaks | Page says so and tries again every 2 s | R1.5 |
| Recorder closed | Its status is stopped or older than 10 s | `no_recorder` or `ended` | R1.3 |
| `f1dc live` ends | The recorder's status is fresh, but `live-status.json`, which the live service writes every second, is missing or older than 5 s | "The live service isn't running. Close and open the recorder window" | Q5 |
| An error in the live part | Caught for each packet, logged once per kind | The next packet goes on. Recorder and wheel aren't touched | Q5 |
| Recording can't be read | Error, or no file for the `uid` | Live values and the game's lap list; "The laps before aren't complete" | R1.6 |
| No earlier drive at the circuit | Empty answer | Engine: middle of this drive after 3 laps. Time lost: D12. Shape: D14 | R4.4, R5.3 |
| Another game or format | Wire registry | `waiting`, and "This game isn't supported yet" | – |
| Several pages open | – | Each gets the same messages. The plan is shared, because the browser is the same | R4.13 |

## 7. Changes approved by Enzo, 2026-12-28
### 7.1 Constitution 1.5.0
Enzo's rule, 2026-12-28: the strategy decision comes from Strategists, and on the live page the engineer can overwrite it.

In "Development Workflow", in place of the sentence about Strategists:

> - Showing what a race recording holds (positions, gaps, events) belongs to the session
>   library. Predicting tyre life or strategy belongs to the Strategists project, which
>   decides the strategy of a race. On the live page, the engineer (whoever uses the page) MAY
>   overwrite that decision, and what the engineer chose stays until the next stop.
> - The live page MAY show what follows from the numbers of the current drive by a fixed
>   formula: the place after a stop on a chosen lap, the wear on that lap, and the fuel at the
>   end. Each one MUST say that it is a forecast and what it is based on. The live page MUST
>   NOT recommend a strategy of its own.

In "Technology Constraints":

> - The live page shows the current drive from the live service's packets and from the
>   recording that is being written, which it only reads. What is planned there is kept in the
>   browser and is never written to the data folder.

### 7.2 Corrections of the requirements
| ID | Today | New |
|---|---|---|
| R1.4 | WHILE the game is paused, the page keeps the last values and says that it is paused | WHILE no data arrives for more than 2 s, the page SHALL keep the last values greyed, and say for how long, and that the game is paused or has stopped sending |
| R1.5 | If the data stops for more than 2 s, the page says so and doesn't show old values as live | IF the recorder or the live service has ended, the page SHALL say which one, and SHALL NOT show old values as if they were live |
| R4.4 | From the stops of this race, else from earlier races | The same, and: IF there is neither, the page SHALL say that it isn't known, and show the position that the game gives |
| R4.10 | Not known behind a safety car, unless measured in this race | Not known behind a safety car |
| Glossary | Usual engine temperature: the middle of the temperatures | The middle of the highest temperature of each lap |

### 7.3 The wheel
D13 corrects the time difference on the wheel. After it, the wheel may show another gap than today, whenever the best earlier lap was driven with another car type.

## 8. Not in this version
| What | Logged |
|---|---|
| The plan from the wheel's buttons | `Implementation.md` #14 |
| Setting the tyre in the game | Strategists, *Game control* |
| Showing the plan of Strategists as the first choice | `Implementation.md` #1 |
| Live data for other programs | `Implementation.md` #1: `GET /api/live` could serve it, but it has no fixed contract yet |
| Red flags | `Implementation.md` #11 |
| What a stop costs behind a safety car | New entry in `Implementation.md` |
