# New Pages: Requirements

> Status: approved 2026-12-27
> Branch: `008-new-pages` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
The library stores a lot, but its pages show data without giving an answer. The driver has to search tables and overlapping lines to learn where time was lost. The circuit map appears in only one place and is drawn mirrored, and the car setup isn't shown at all.

The new pages start with the answer (what happened, where the time went, what to look at next) and keep every detail one step away. They look the same in every page, work in dark and light mode, and don't depend on one game.

`prototype.html` shows the intended look and behaviour with real drives. Where it and this document differ, this document wins. `notes.md` holds the findings behind the decisions.

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| Home, After the drive, Lap, Car and Month pages | Live page: its own spec, because it needs live data in the browser (`Implementation.md` #1; decision 10) |
| A Race page for what the current app shows about the race (decision 12) | Strategist's log: waits until Strategists writes one (`notes.md`) |
| Name and logo in what the app shows | Renaming the repository, the command and the vault (`Implementation.md` #16) |
| Map drawn the right way round | Recording Assetto Corsa or iRacing: later specs, data only at first |
| Storing the car setup with each session | Predicting tyre life or strategy: Strategists |
| Deleting a drive | A record button in the recorder window (`Implementation.md` #17) |
| | Goals (answered "maybe"), own notes and comparing games (answered "no") |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | The design direction of `prototype.html` is approved, in dark and light mode | 2026-12-27 |
| 2 | The design must also suit Assetto Corsa and iRacing | 2026-12-27 |
| 3 | The map is drawn north up and is visible next to the charts | 2026-12-27 |
| 4 | Wanted: perfect lap, zones ranked by time lost, braking consistency, summary after a drive, setup history, month view | 2026-12-27 |
| 5 | The summary opens by itself after a drive | 2026-12-27 |
| 6 | The driver chooses which drive to see | 2026-12-27 |
| 7 | The best lap can be seen alone, and the comparison with it can be switched on and off | 2026-12-27 |
| 8 | Selecting part of the lap in a chart also narrows the circuit to that part | 2026-12-27 |
| 9 | The app is called Racing Data Center, with the logo in this folder; only what the app shows changes | 2026-12-27 |
| 10 | The Live page gets its own spec, right after this one | 2026-12-27 |
| 11 | The summary opens only when the recording is stopped | 2026-12-27 |
| 12 | A Race page shows the other cars, events, weather changes and tyre sets | 2026-12-27 |
| 13 | The car setup comes before race analysis; the constitution is changed for it | 2026-12-27 |
| 14 | The car type counts when laps are compared; the constitution is changed for it | 2026-12-27 |
| 15 | A drive can be deleted from the new pages | 2026-12-27 |

## 4. Glossary
| Term | Meaning |
|---|---|
| Drive | One session in the library: a race, a qualifying or a time trial |
| Full lap | A lap with a lap time |
| Counting lap | A lap that passes the existing clean-lap rule of the app |
| Best lap | The fastest counting lap of the chosen drive |
| Reference | The lap that another lap is compared with. The best lap, unless another is chosen |
| Braking zone, zone | The stretch around one slowest point, where the speed fell by more than 25 km/h in the 320 m before it. One zone can hold several turns, so its number isn't the official turn number |
| Usual loss | The middle value (median) of the time lost in a zone by the full laps of a drive, against its best lap. Differences of 1.5 s or more are left out |
| Best zones joined | The best lap time, minus the time gained in each zone where another counting lap was faster |
| Stopping the recording | Closing the recorder window, until the recorder has a button for it |
| Car type | The `formula` number the game sends. The library has 0 (the 2023 F1 cars, 14 drives), 8 (one F1 car shared by the whole field, 32) and 5 (supercars, 1) |

## 5. Requirements

### R1. One look, for any game
**User story:** As the driver, I want every page to look and work the same way, so that I find things without learning each page.

| ID | Acceptance criterion |
|---|---|
| R1.1 | Every page SHALL show the name Racing Data Center, the logo and the same navigation |
| R1.2 | WHEN the app is opened for the first time, it SHALL use the dark or light mode of Windows; WHEN the driver changes it, the app SHALL remember the choice |
| R1.3 | Text SHALL have a contrast of at least 4.5:1 against its background in both modes |
| R1.4 | Time lost and time gained SHALL differ by sign or thickness as well as by colour |
| R1.5 | WHILE the window is 900 px wide or more, no page SHALL scroll sideways or cut off text |
| R1.6 | IF a drive has no data for a panel, the app SHALL hide the panel or say in one sentence why it is empty, and SHALL NOT draw an empty chart |
| R1.7 | Every map SHALL be drawn north up and not mirrored |
| R1.8 | Everything that can be clicked SHALL also work with the keyboard |

### R2. Choose a drive
**User story:** As the driver, I want to choose the race I want to see, so that I can look back at any of them.

| ID | Acceptance criterion |
|---|---|
| R2.1 | After the drive, Lap, Car and Race SHALL show the circuit, type, date and car type of the chosen drive |
| R2.2 | WHEN the driver opens the list of drives, it SHALL show for each one: date, circuit, type, car type, number of laps and best lap, newest first |
| R2.3 | The list SHALL be filterable by circuit, type and dates |
| R2.4 | Drives without a full lap SHALL be hidden until the driver asks for them |
| R2.5 | WHEN the driver moves to another page, the chosen drive SHALL stay chosen |
| R2.6 | The driver SHALL be able to go to the earlier and later drive with one click |
| R2.7 | The fastest drive SHALL be marked for each combination of circuit, type and car type |

### R3. Home
**User story:** As the driver, I want to see all my circuits and my last drive, so that I know where I stand and what to open.

| ID | Acceptance criterion |
|---|---|
| R3.1 | Home SHALL show the newest drive with a counting lap, its best lap and the zone with the largest usual loss |
| R3.2 | WHEN the driver opens that zone, the app SHALL show the counting lap whose loss there is closest to the usual loss |
| R3.3 | Home SHALL show every circuit with a full lap, each map filling its own card (until 012: all at one common scale; 012 design, C18), with its best lap, number of drives and last date |
| R3.4 | WHEN a circuit is opened, Home SHALL show the best lap of each drive over time, and SHALL join with a line only drives with the same type, assists and car type |
| R3.5 | WHEN a circuit is opened, its drives SHALL be openable from there |

### R4. After the drive
**User story:** As the driver, I want a summary when I finish, so that I know what to work on next.

| ID | Acceptance criterion |
|---|---|
| R4.1 | The page SHALL show the best lap, the best zones joined, the number of counting laps and the length of the drive |
| R4.2 | Best zones joined SHALL be labelled as an estimate |
| R4.3 | The page SHALL show every full lap, and SHALL tell counting laps from the others without using colour alone |
| R4.4 | The page SHALL rank the zones by usual loss, and SHALL show how much the braking point varies in each (standard deviation, in metres), over the full laps without safety car laps and real pit laps |
| R4.5 | IF a drive has fewer than 3 full laps, the page SHALL say that there are too few laps instead of showing the usual loss, the braking variation and the best zones joined |
| R4.6 | WHEN the recording is stopped, the app SHALL open the summary of the newest drive with a counting lap from that recording, in ≤ 60 s for a drive of one hour |
| R4.7 | WHILE a recording is running, the app SHALL NOT open a summary, change the page by itself or take the focus away from the game |
| R4.8 | IF no drive in the recording has a counting lap, the app SHALL NOT open a summary |

### R5. Lap: the whole lap
**User story:** As the driver, I want to see where a lap lost time, so that I know which part to improve.

| ID | Acceptance criterion |
|---|---|
| R5.1 | WHILE comparing, the page SHALL show the total difference and the zone with the largest loss as text |
| R5.2 | WHILE comparing, the map SHALL show where the lap loses and gains time, and the charts SHALL show the running difference, speed, throttle and brake of both laps by distance |
| R5.3 | WHEN the driver points at a chart, the same place SHALL be marked on the map and in every other chart, and the reverse |
| R5.4 | WHEN the driver chooses "My best lap", the page SHALL show the best lap alone |
| R5.5 | WHEN the comparison is switched off, the page SHALL show only the chosen lap: no reference line, no time difference, and a map that shows braking and full throttle |
| R5.6 | WHEN the driver selects at least 64 m in a chart, all charts and the map SHALL narrow to that part, the rest of the circuit SHALL fade, and the zone list SHALL keep only the zones in it |
| R5.7 | WHILE a part is selected, the page SHALL show the time lost or gained in it; with the comparison off, the time it took |
| R5.8 | WHEN another lap of the same drive is chosen, the selected part SHALL stay selected |
| R5.9 | The driver SHALL be able to return to the whole lap with one action |
| R5.10 | WHEN the driver unrolls the lap, the map SHALL become a straight line whose distances match the charts below it |
| R5.11 | The reference SHALL be changeable to any lap with a recorded trace at the same circuit, from any drive, as in the current app |

### R6. Lap: braking zones
**User story:** As the driver, I want to see one zone closely, so that I know what I did differently.

| ID | Acceptance criterion |
|---|---|
| R6.1 | Two laps at the same circuit with the same car type SHALL have the same zones with the same numbers |
| R6.2 | The page SHALL show for a zone: where braking starts, the slowest speed, where full throttle starts and the speed 100 m later, for the lap and, WHILE comparing, for the reference and the difference |
| R6.3 | Every number SHALL be the same wherever the app shows it |
| R6.4 | The sentence about a zone SHALL describe only measured differences, and SHALL NOT contradict the time lost or gained |
| R6.5 | IF the difference in a zone is below 0.03 s, the page SHALL call it equal |

### R7. Lap: replay
**User story:** As the driver, I want to watch my lap against my best, so that I can see the difference happen.

| ID | Acceptance criterion |
|---|---|
| R7.1 | The replay SHALL play at 0.25, 0.5, 1 and 2 times real speed |
| R7.2 | WHILE comparing, both cars SHALL stay visible at any gap, and the gap SHALL be shown in seconds and metres with "ahead" or "behind" |
| R7.3 | WHILE one lap is shown alone, the replay SHALL show only that car and its lap time |
| R7.4 | The driver SHALL be able to follow the car, go to the previous or next zone and repeat one zone |

### R8. Car
**User story:** As the driver, I want to see how the car behaved and which setup it had, so that I can read my lap times against it.

| ID | Acceptance criterion |
|---|---|
| R8.1 | The page SHALL show for a chosen lap the core temperature, surface temperature, brake peak, pressure and wear of each tyre, placed on a drawing of the car |
| R8.2 | The page SHALL show the chosen value lap by lap for the four tyres, above the lap times on the same lap axis |
| R8.3 | WHEN a tyre is chosen, the page SHALL show its temperature or pressure around the circuit for the chosen lap |
| R8.4 | IF a value never changes during a drive, the page SHALL say so instead of drawing a chart |
| R8.5 | The page SHALL show the fuel used and, if the game sends it, the battery charge for each lap |
| R8.6 | The app SHALL store the setup of every drive whose recording holds one, including drives already in the library whose recording still exists |
| R8.7 | The page SHALL show the setup of the drive, in which other drives it was used, and what differs from another chosen setup |
| R8.8 | The page SHALL NOT say that a setup change caused a lap time |

### R9. Month
**User story:** As the driver, I want to look back at a month, so that I see how much I drove and what improved.

| ID | Acceptance criterion |
|---|---|
| R9.1 | The page SHALL show one month as a calendar with the circuits and laps of each day, and the total time, drives, laps and circuits |
| R9.2 | The page SHALL mark the days with a new best lap, compared only with earlier drives with the same circuit, type and car type |
| R9.3 | WHEN a drive in the calendar is clicked, the app SHALL open its summary; IF a circuit has several drives that day, the driver SHALL be able to choose one |

### R10. Nothing is lost
**User story:** As the driver, I want everything the current app shows to stay available, so that a new design doesn't cost me information.

| ID | Acceptance criterion |
|---|---|
| R10.1 | Every item in this table SHALL be reachable in the new pages |

| Today | New place |
|---|---|
| Recording status, with the warning when nothing is being recorded | Every page |
| Weather, assists and difficulty with each best lap | List of drives, After the drive |
| Marks for a drive that started late, ended early, lost more than 1 % of its data or is kept permanently | List of drives, After the drive |
| Laps with sectors, tyre, age, wear, position and reason for not counting; stints; notice of a session recorded in several parts | After the drive |
| Delete a session, with the circuit name typed as confirmation | List of drives, After the drive |
| Compare with a lap of another drive; conditions that differ; places where a wheel left the track | Lap |
| Traces: steering, gear, engine speed, forces, tyre surface and brake temperature, gap to the car ahead | Lap |
| Settings, condition, warnings and penalties per lap; energy used and recovered | Car |
| Lap times of the other cars, ranking, gap ahead, position | Race |
| Weather and temperature changes, events, tyre sets | Race |

### R11. Fair comparison
**User story:** As the driver, I want to know when two laps aren't comparable, so that I don't mistake a different car or setting for progress.

| ID | Acceptance criterion |
|---|---|
| R11.1 | WHILE two laps are compared, the page SHALL show which of these differ: session type, car type, assists, tyre compound and age, fuel, weather, track temperature and AI difficulty |
| R11.2 | IF none of them differ, the page SHALL say that the conditions were the same |
| R11.3 | A best lap SHALL NOT be shown without its session type and car type |

### R12. Delete a drive
**User story:** As the driver, I want to delete a drive I don't need, so that my library holds only what matters.

| ID | Acceptance criterion |
|---|---|
| R12.1 | The driver SHALL be able to delete a drive from the list of drives and from After the drive |
| R12.2 | BEFORE deleting, the app SHALL say that the drive and its original recording are removed for good, and SHALL ask for the circuit name to be typed |
| R12.3 | WHEN a drive is deleted, it SHALL disappear from every page in ≤ 1 s, and best laps, totals and marks SHALL be worked out again without it |
| R12.4 | WHEN the deleted drive was the chosen one, the app SHALL choose the newest drive that is left |
| R12.5 | IF the drive is still being recorded, its recording also holds another drive, or recordings are being processed, the app SHALL NOT delete it and SHALL say why |
| R12.6 | IF something could not be removed, the app SHALL list what is left |

## 6. Quality limits
| ID | Limit |
|---|---|
| Q1 | WHEN a drive is chosen, After the drive, Lap and Car SHALL each be shown in ≤ 1 s (median of 5, app already running), including for a race of 50 laps or more |
| Q2 | Selecting a part, switching the comparison and changing mode SHALL each take ≤ 0.2 s, apart from the animation |
| Q3 | The replay SHALL run at 50 frames per second or more on Enzo's PC |
| Q4 | IF Windows is set to reduce animations, the app SHALL change views without animation |
| Q5 | The app SHALL work without an internet connection and SHALL send nothing to the internet |
| Q6 | The recorder and the raw recordings SHALL NOT change |
| Q7 | The opening times of `007` SHALL still be met |

## 7. Risks and open points
| # | Point | Impact | Action |
|---|---|---|---|
| 1 | The Race page wasn't in the prototype when this was approved | Its look was unknown | Done: Enzo saw it on 2026-12-27 and kept the rival it starts with |
| 2 | Decisions 13 and 14 change the constitution | They can't be built before the rules allow them | Constitution amendment, approved by Enzo together with `design.md` |
| 3 | The name of car type 8 isn't confirmed. All 20 cars have team number 41, which the public tables don't list. It may be the car of the F1 World mode | The app would show a number | Enzo records one short F1 World drive; if it is type 8, the name is confirmed |
| 4 | Zone results need every lap of a drive. Reading one lap takes about 0.08 s today, so 57 laps would take about 5 s | Q1 fails | Design must prepare these results when a drive is processed |
| 5 | R8.6 needs every recording to be processed again | A long one-time wait | Measure it in the design; run it in the background |
| 6 | R4.6 needs drives to be processed without opening the library. The 60 s are estimated from 456 MB in 11.6 s | It builds on `007`; the limit may be wrong | Finish `007` first and measure a one-hour drive |
| 7 | New stored data and new answers of the app change its structure and interfaces | Vault rule | Vault proposal before code |
| 8 | How to draw the car for other games, and which data iRacing sends, isn't known | R1.6 hides what is missing | Checked in the specs for those games |
