# Assetto Corsa: Requirements

> Status: approved 2026-12-31, changed and approved again with the design on the same day
> Branch: `012-assetto-corsa` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
The app records and shows only F1 23. The driver also drives Assetto Corsa, alone, in races against AI and online, and nothing of that is kept.

The result wanted: the driver opens the same recorder window, drives either game, and finds the drive in the same library. The recorder finds out by itself which game is running. For the driver's own car, the pages answer the same questions as for F1 23: where the time went, and what the car did. What Assetto Corsa doesn't give is named as missing and never shown as zero.

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| Recording Assetto Corsa with the recorder window of today | The live page and the wheel for Assetto Corsa (`Implementation.md` #10) |
| Recording: every type of session, offline and online, for the driver's own car. In the library: practice first, the other types once a real recording of them was checked (decision 8) | Other cars: gaps and maybe their place on the track. A later spec, because it needs its own test in a race |
| The pages Home, After the drive, Lap, Car, Race and Month for these drives | Drift and drag sessions |
| The record button, the question when the window is closed, and deleting | The car setup: the game doesn't give it |
| | Assetto Corsa Competizione, Assetto Corsa EVO and iRacing (`Implementation.md` #10) |
| | The mods Content Manager and Custom Shaders Patch: not tested |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | The game is the original Assetto Corsa, version 1.16.4, without mods | 2026-12-30 |
| 2 | All three ways of driving count: alone, against AI and online | 2026-12-30 |
| 3 | The first version is recording and the library. The live page and the wheel come later | 2026-12-30 |
| 4 | The recorder detects the game by itself, with one button for both games | 2026-12-30 |
| 5 | For other cars, gaps and maybe the place on the track are enough, in F1 too. An add-on inside the game is allowed for that | 2026-12-30 |
| 6 | A lap with all four wheels off the track is shown and marked, but doesn't count for best laps and comparisons, in every type of session | 2026-12-31 |
| 7 | Laps of different games are never compared, also on the same circuit | 2026-12-31 |
| 8 | No more test drives for now. This version is built from the drive that exists, and the next steps follow from later recordings | 2026-12-31 |

## 4. Glossary
| Term | Meaning |
|---|---|
| Drive | One session of the game, from its start to its end, or to a restart |
| Restart | The driver starts the same session again. The game sets its laps and clock back to zero |
| Copy | All values the game shows at one moment, saved together |
| Game settings | The files in which the game keeps the session, the weather, the AI level and the assists |
| Off the track | All four wheels are outside the track at the same time, as the game reports it |
| Counting lap | A lap that is used for best laps, progress and comparisons, as in spec 008 |
| Not available | The page says that this game or this car doesn't give the value |

## 5. What was measured
One drive on 2026-12-30: practice at Mugello, Porsche Panamera, about 10 minutes, with a pit stop, a pause and a restart.

| Point | Measured |
|---|---|
| Lap times | 3 laps. The sectors add up to the lap time in all 3; the last lap and its sectors equal the game's own result file |
| Distance | On the 2 laps compared, the distance equals the speed added up over time, within 1 m |
| How often values change | About 320 times per second (car), about 160 per second (session) |
| Size | 183 MB per hour at 60 copies per second, 80 MB compressed |
| Pit stop | Tyre wear back to 100 %, temperature and pressure back to the start values |
| Pause | The values of the car stop |
| Restart | The lap counter goes to 0, then the clock and the last lap |
| Off the track | 3 times, for 2 to 3 s. The game counted 0 cuts, with penalties off |
| Brake temperature | 26 °C all the time: not simulated for this car |
| Test reader | Missed 1.1 % of the car's changes, longest gap 0.5 s. Cause: it wrote to the disk in the same loop |

**Not measured yet:** races, online, hotlap, time attack, flags, damage, and cars with DRS or ERS.

## 6. Requirements
### R1. Recording
**User story:** As the driver, I want to press one button and drive either game, so that I don't have to think about the recorder.

| ID | Acceptance criterion |
|---|---|
| R1.1 | WHILE the recorder window is open, it SHALL record F1 23 and Assetto Corsa without a choice by the driver |
| R1.2 | WHEN a drive starts in Assetto Corsa, the window SHALL show "Recording", the game, the circuit and the lap in ≤ 5 s |
| R1.3 | It SHALL not matter whether the game or the recorder window is opened first |
| R1.4 | IF the recorder is started in the middle of a drive, it SHALL record the rest, and the window SHALL say that it started late, as for F1 23 |
| R1.5 | Every copy SHALL be saved as the game gave it, before anything is calculated from it |
| R1.6 | WHEN a drive starts, the recording SHALL also hold the game settings of that drive as they are at that moment |
| R1.7 | The recorder SHALL only read from the game. It SHALL NOT change a file, a setting or the memory of the game |
| R1.8 | IF the game crashes or is closed, everything recorded until then SHALL stay readable, apart from the last 3 s |
| R1.9 | IF both games run at the same time, each SHALL get its own recording |
| R1.10 | WHILE a replay is shown or the game is in its menus, no drive SHALL be created |
| R1.11 | IF the game's version has another layout of its values, the recorder SHALL still save them, and the window SHALL say that this version isn't known |

### R2. Drives
**User story:** As the driver, I want each session to be one drive in the library, so that I find it again.

| ID | Acceptance criterion |
|---|---|
| R2.1 | WHEN the game starts another session, a new drive SHALL start |
| R2.2 | WHEN the session is restarted, the drive SHALL end and a new one SHALL start. The laps before the restart SHALL be kept |
| R2.3 | A pause SHALL NOT end a drive, and SHALL NOT count as driving time |
| R2.4 | IF the recorder is started again during the same session, both parts SHALL be one drive |
| R2.5 | A drive without a full lap SHALL be treated as for F1 23 |
| R2.6 | The record button, the question when the window is closed, and the note of a deleted drive SHALL work as in spec 009 |
| R2.7 | Processing the same recording again SHALL give the same drive and the same values |
| R2.8 | IF no real recording of a type of session was checked yet, a drive of that type SHALL be recorded in full and kept, and the library SHALL say how many such drives are waiting. It SHALL NOT show values of them |

### R3. Laps
**User story:** As the driver, I want to trust my lap times, so that I can see whether I'm getting faster.

| ID | Acceptance criterion |
|---|---|
| R3.1 | Lap and sector times SHALL equal those of the game to the millisecond |
| R3.2 | Every lap SHALL be shown on a grid of its distance on the track, one point per metre, as for F1 23 |
| R3.3 | WHEN the car was off the track, the lap SHALL be marked "off track" and SHALL NOT count |
| R3.4 | A lap that touches the pit lane, and an incomplete lap, SHALL NOT count |
| R3.5 | In a race, lap 1 SHALL NOT count |
| R3.6 | A lap that doesn't count SHALL still be shown, with the reason |
| R3.7 | IF a lap has a gap in its recording, the charts SHALL show the gap as missing |
| R3.8 | The number of sectors SHALL be the one of the circuit. The app SHALL NOT assume three |

### R4. Comparing
**User story:** As the driver, I want fair comparisons, so that a change of car or assists doesn't look like progress.

| ID | Acceptance criterion |
|---|---|
| R4.1 | Laps SHALL only be compared within the same game, circuit and layout |
| R4.2 | Best laps and progress SHALL be kept for each car model separately |
| R4.3 | Each comparison SHALL show what differs: session type, car, assists, tyre, tyre wear, fuel, weather, air and track temperature, grip of the track and AI level |
| R4.4 | IF the game settings of a drive are missing, the app SHALL say that the assists aren't known. It SHALL NOT assume any |
| R4.5 | The assists SHALL include ABS, traction control, stability control, automatic gears, clutch and throttle blip, braking help and the racing line |

### R5. The pages
**User story:** As the driver, I want the pages I know, so that I don't have to learn a second app.

| ID | Acceptance criterion |
|---|---|
| R5.1 | Every page SHALL say of which game a drive is, in words |
| R5.2 | Home SHALL let the driver choose the game, and SHALL open with the game of the newest drive |
| R5.3 | Circuits and cars SHALL have the names that the game shows. IF a name can't be found, the game's own short name SHALL be shown |
| R5.4 | After the drive and Lap SHALL work as for F1 23: where the time went, braking zones, close-up, replay and the circuit drawing |
| R5.5 | Car SHALL show for each tyre the temperature inside and on three parts of the surface, wear and pressure, and also fuel, damage and brakes |
| R5.6 | IF the game or the car doesn't give a value, the page SHALL say "not available" or leave the part out. It SHALL NOT show 0 or a flat line |
| R5.7 | Race SHALL show the driver's own place, laps and pit stops, and SHALL say that other cars aren't recorded |
| R5.8 | Month SHALL count the drives of both games together, and each drive SHALL name its game |
| R5.9 | WHEN the window is closed after a drive, its summary SHALL open as in spec 008 |

### R6. F1 23 stays as it is
| ID | Acceptance criterion |
|---|---|
| R6.1 | The recordings, laps and values of existing F1 23 drives SHALL stay the same |
| R6.2 | The wheel and the live page SHALL get the same data from F1 23 as before |
| R6.3 | WHILE Assetto Corsa is driven, the live page SHALL say that it doesn't support this game yet |

## 7. Quality limits
| ID | Limit |
|---|---|
| Q1 | At least 60 copies per second while driving |
| Q2 | At most 0.1 % of the copies missing in a drive of 30 minutes, and no gap longer than 0.1 s that the recorder caused |
| Q3 | At most 0.25 GB per hour before compression |
| Q4 | The recorder uses at most 5 % of one processor core more than today, and the frame rate of the game doesn't drop by more than 1 % |
| Q5 | The time limits of spec 008 hold for a library with both games |
| Q6 | The part that records uses only the standard library of Python |
| Q7 | No copy of the game's files, no real lap data and no driver names in the repository. Test data is cut down and made anonymous |

## 8. Risks and open points
| # | Point | Impact | Action |
|---|---|---|---|
| 1 | The constitution speaks of network packets and of F1 23 only. Here the recorder saves copies of the game's memory and of its settings | Principles I and II and the technology constraints need new text. Both principles are marked non-negotiable | The design proposes the exact text; Enzo approves it before any code |
| 2 | Races, online, hotlap and time attack weren't measured | A session could start or end in another way | Each type waits until one real recording was checked (R2.8). Enzo's normal drives are the test data |
| 3 | The test reader had gaps, because it read and wrote in one loop | Q2 could fail | The design keeps reading and writing apart; checked with the first real drive |
| 4 | "Off the track" depends on what the maker of a circuit marked as track | A harmless kerb could cost a lap on some circuits | The lap is still shown with its reason. Checked on more circuits |
| 5 | The game doesn't give a number for a session | Two parts of one session, or two similar sessions, could be mixed up | The design has a rule (D7). It finds the one restart of the test drive; other cases are checked with later drives |
| 6 | The assists come from a file that the driver can change between sessions | Wrong assists on a drive | Copied at the start of each drive (R1.6). In the test, the file and the game's memory disagreed about stability control: to be cleared up |
| 7 | Many places in the library expect the numbers of F1 23 for circuits, cars and tyres | More work than recording itself | The design lists each place |
| 8 | The vault map shows only F1 23 as a source | The change needs a proposal in the vault first | With the design |
