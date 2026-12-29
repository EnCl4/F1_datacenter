# Live Page: Requirements

> Status: approved 2026-12-28 (R1.4, R1.5, R4.4, R4.9 and R4.10 corrected since)
> Branch: `010-live-page` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
The game sends much more during a drive than its own screen and the wheel show. Today this data can only be looked at after the drive, when nothing can be decided any more.

The result wanted: a page on a second monitor that shows what a race engineer would look at, and helps to decide: when to stop, on which tyre, whether to attack, defend or save. While driving it can be read at a glance. In a pause it shows everything.

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| A Live page in the app, on a monitor of the same PC | Phone or tablet (decision 1) |
| Two views: while driving, and everything | Advice in words or by voice: Strategists |
| A plan for the next stop: tyre and lap, chosen by the driver | Setting the tyre in the game: *Game control* of Strategists (decision 9, risk 7) |
| Data of the driver's car, and of the rivals what a real team knows | Rivals' tyre wear, fuel and battery (decision 3) |
| | Live data for other programs (`Implementation.md` #1) |
| | Changing the plan from the wheel (`Implementation.md` #14) |
| | Other games (the page is built so that they fit later) |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | The page is for a second monitor of this PC. The app stays closed to the network | 2026-12-28 |
| 2 | Two views with a button to change between them: "While driving" and "Everything" | 2026-12-28 |
| 3 | Of the rivals, only what a real team knows: position, gaps, lap times, tyre type and age, stops and penalties | 2026-12-28 |
| 4 | The contents are chosen as a race engineer would, to help decisions. The engine temperature is part of it | 2026-12-28 |
| 5 | The driver chooses the tyre and the lap of the next stop, and the page shows what follows from it | 2026-12-28 |
| 6 | The page shows facts, forecasts and warnings from fixed rules. It never says "stop now": judging the whole race is what Strategists is for | 2026-12-28 |
| 7 | A forecast always says that it is one, and what it is based on. It was right in 8 of 10 real stops, not always | 2026-12-28 |
| 8 | A time trial has the same page. Parts about rivals and stops say that there is nothing to show, and the driver's laps get their space | 2026-12-28 |

Decided with this document, 2026-12-28:

| # | Proposal | Why |
|---|---|---|
| 9 | This version doesn't set the tyre in the game. The plan is kept so that *Game control* of Strategists can use it later | The game has no way in for other programs, so it would mean pressing its keys. That needs its own test first (risk 7) |

Decided after trying the interactive version, 2026-12-28:

| # | Decision | Why |
|---|---|---|
| 10 | A time penalty isn't added to the time lost in a stop | The game doesn't serve it there (section 5) |
| 11 | The page counts track-limit warnings and warns before the one that gives a penalty | Every third one gave 3 s (section 5) |
| 12 | The place after a stop is also shown on a ring of one lap of time, as F1 strategists do | Enzo's wish. It shows the gap to land in, and lapped cars too |
| 13 | The strategy decision comes from Strategists, and on the live page the engineer can overwrite it. Until Strategists has live advice, every plan is the engineer's | Enzo, 2026-12-28 |
| 14 | Before this race has shown what a stop costs, the page uses the value that is published for real F1 | Enzo, 2026-12-28 |

## 4. Glossary
| Term | Meaning |
|---|---|
| Stop | Changing tyres in the pits |
| Plan | The tyre set and the lap that the driver chose for the next stop |
| Time lost in a stop | How much longer the lap in and the lap out take together than two normal laps |
| Rejoin position | The position after leaving the pits |
| Tyre set | One of the 20 sets the game gives for the weekend, each with its laps left |
| Usual engine temperature | The middle of the highest temperature of each lap, in the driver's earlier drives at the same circuit, or in this drive when there are none |
| Engineer | Whoever uses the page: the driver, or someone who watches |
| The ring | A circle on which once around is one lap of time. Every car sits on it by its gap to the driver |
| Normal lap | A lap that counts, without a stop or a safety car |

## 5. Measured before writing this
Seven real races of 29 to 71 laps, 2026-12-28.

| What | Result | Used for |
|---|---|---|
| Time lost in a stop, by the AI cars of one race | Median 19.8 to 23.2 s; half of them within about ± 0.5 s of it | R4.4 |
| The same for the driver's own stops at one circuit in the dry | Within 1.4 s of each other | R4.4 |
| Rejoin position worked out from gaps and time lost | Right in 8 of 10 stops. The two others were laps in which 16 other cars also stopped | R4.5, decision 7 |
| Rejoin position that the game gives | Right in 5 of 10 | rejected as the only source |
| Tyre sets | For each set: available or not, wear, laps left, and the time per lap against the fitted set | R4.2, R4.3 |
| Time penalties and stops, in two races | Three stops with a 3 or 6 s penalty: the car stood 2.8 s, as without one. The penalty stayed, and in the race whose result was looked at, it was in the final result | R4.9 |
| Track-limit warnings, in five races | Every third one gave a penalty of 3 s, 14 of 14 times | R5.7 |
| Rain forecast of the game, in two races in which rain began | Right to the minute, up to 30 minutes ahead; its chance of rain said only 32 to 35 % | R3.8, R5.1 |
| Engine temperature | 107 to 134 °C. The middle differs by race, from 116 to 127 °C | R5.3 |

## 6. Requirements
### R1. The page
**User story:** As the driver, I want live data beside the game, so that I see more than the game shows.

| ID | Acceptance criterion |
|---|---|
| R1.1 | WHILE the recorder window is open and a drive is running, the Live page SHALL show its data, with saving on and off |
| R1.2 | WHEN a drive starts, the page SHALL show it by itself, without a reload |
| R1.3 | WHILE no drive is running, the page SHALL say what it is waiting for: the recorder window or a drive |
| R1.4 | WHILE no data arrives for more than 2 s, the page SHALL keep the last values greyed, and say for how long, and that the game is paused or has stopped sending |
| R1.5 | IF the recorder or the live service has ended, the page SHALL say which one, and SHALL NOT show old values as if they were live |
| R1.6 | WHEN the page is opened or reloaded during a drive, it SHALL show the whole drive so far, including its laps |
| R1.7 | WHEN a drive ends, the page SHALL keep its last state until the next drive starts or the page is left |

### R2. While driving
**User story:** As the driver, I want the few things that matter very large, so that a short look is enough.

| ID | Acceptance criterion |
|---|---|
| R2.1 | The view SHALL show: position, lap, time gap to the reference lap, gaps ahead and behind with their direction, tyres, fuel, battery, the plan and the most important warning |
| R2.2 | Its main values SHALL be readable from 1.5 m on a monitor of 1920 × 1080 |
| R2.3 | Each value SHALL keep its place, whatever happens |
| R2.4 | Its layout SHALL NOT need scrolling at 1920 × 1080 |

### R3. Everything
**User story:** As the driver in a pause, or as someone watching, I want to see all of it, as a race engineer does.

| ID | Acceptance criterion |
|---|---|
| R3.1 | **Lap:** time, sectors, gap to the reference lap, expected lap time, and whether the lap still counts |
| R3.2 | **Battle:** for the car ahead and the car behind: gap, its direction, last lap, tyre type and age, stops made |
| R3.3 | **Map:** every car on the circuit, with the driver and the cars around them told apart, and yellow flags where they are |
| R3.4 | **Tyres and brakes:** for each wheel: temperature, pressure and wear, and wear per lap |
| R3.5 | **Energy and fuel:** battery, mode, used and gained in this lap, and fuel to spare or missing at the end, in laps |
| R3.6 | **Car:** engine temperature, damage of every part that has any, and wear of the engine parts |
| R3.7 | **All cars:** order, gap, last lap, best lap, tyre type and age, stops and penalties |
| R3.8 | **Weather:** now, and the game's forecast for the coming minutes with the chance of rain |
| R3.9 | **Your laps:** each lap of this drive with its sectors, tyre and wear |
| R3.10 | **What happened:** overtakes near the driver, penalties, fastest laps, stops, safety car and retirements, newest first |
| R3.11 | Everything needed for a decision (R3.1, R3.2, R3.4, R3.5, R4 and R5) SHALL be visible without scrolling at 1920 × 1080 |

### R4. The plan for the next stop
**User story:** As the driver, I want to choose the tyre and the lap of my next stop and see what follows, so that I can decide before I reach the pits.

| ID | Acceptance criterion |
|---|---|
| R4.1 | The driver SHALL be able to choose the lap of the next stop, from the current lap to the last one, and to change it at any time |
| R4.2 | The driver SHALL be able to choose the tyre from the sets that are still available, with the wear and laps left of each |
| R4.3 | The plan SHALL show whether the chosen set lasts to the end of the race, or by how many laps it is short |
| R4.4 | The plan SHALL show the time lost in the stop, from the stops of this race. IF there are none yet, the published value of real F1 for the circuit; IF there is none, from earlier races at the same circuit. It SHALL say which. IF there is neither, it SHALL say that it isn't known, and show the position that the game gives |
| R4.5 | The plan SHALL show the expected rejoin position, and the cars directly ahead and behind there with their gaps |
| R4.6 | The plan SHALL show the wear that the fitted tyres will have on the chosen lap |
| R4.7 | The plan SHALL show the same forecast for the laps around the chosen one, so that they can be compared |
| R4.8 | IF the planned tyres break the rule of two dry tyre types in a dry race, the plan SHALL say so |
| R4.9 | A time penalty SHALL NOT be added to the time lost. The page SHALL show it with the driver's expected result, as time that the game adds at the end |
| R4.10 | WHILE the safety car is out, the plan SHALL say that position and time lost are not known |
| R4.11 | IF the planned lap passes without a stop, the page SHALL say so and keep the tyre |
| R4.12 | WHEN the driver stops, the page SHALL show how the stop compares with the forecast, and start an empty plan |
| R4.13 | WHEN the page is reloaded, the plan SHALL still be there |
| R4.14 | The page SHALL say that the tyre must also be chosen in the game |
| R4.15 | The ring SHALL show every car by its gap, the driver now, and the place where the driver comes back, for the planned lap. Without a plan it SHALL show a stop made now |

### R5. Warnings
**User story:** As the driver, I want to be told when something changes that needs a decision, so that I don't have to watch everything.

| ID | Acceptance criterion |
|---|---|
| R5.1 | The page SHALL warn about: yellow flag, safety car, rain expected, new damage, penalty, invalid lap, tyres past their planned life, fuel missing for the end, a car close behind that is getting closer, and the planned stop lap and the lap before it |
| R5.2 | Each warning SHALL say what happened and the number that matters, for example "Fuel: 0.6 laps short" |
| R5.3 | WHEN the engine temperature is clearly above the usual one, the page SHALL warn. The design sets the limit from real drives |
| R5.4 | Warnings SHALL be in a fixed order of importance, and the while-driving view SHALL show only the first |
| R5.5 | A warning SHALL leave by itself when its reason is over, and SHALL NOT flicker around a limit |
| R5.6 | Warnings SHALL be told apart by words, not only by colour, and SHALL NOT make a sound |
| R5.7 | In a race, the page SHALL show how many track-limit warnings count towards the next penalty, and SHALL warn when the next one gives it |

### R6. Kinds of drive
**User story:** As the driver, I want the page to fit what I'm driving, without having to set it.

| ID | Acceptance criterion |
|---|---|
| R6.1 | In a race, all parts SHALL show |
| R6.2 | In a time trial, the page SHALL be the same, and the parts about rivals and stops SHALL say that there is nothing to show (decision 8) |
| R6.3 | In practice and qualifying, the order SHALL be by best lap, and the plan SHALL be left out |
| R6.4 | IF a value isn't sent by the game, the page SHALL show "–" and never a made-up value |

### R7. Same rules as the rest of the app
**User story:** As the driver, I want live numbers that agree with the ones after the drive.

| ID | Acceptance criterion |
|---|---|
| R7.1 | The gap to the reference lap SHALL be taken at the same metre, as on the Lap page |
| R7.2 | The reference lap SHALL be named: best lap of this drive, or a best lap of an earlier drive with its date and what differs |
| R7.3 | A lap SHALL count by the same rules as in the library |
| R7.4 | Lap and sector times of the page SHALL equal those of the library after the drive |

## 7. Quality limits
| ID | Limit |
|---|---|
| Q1 | From the game's packet to the screen: ≤ 100 ms for 95 of 100 values of the while-driving view |
| Q2 | Gap, speed and map move at ≥ 30 pictures per second on this PC while the game runs |
| Q3 | Recording and wheel aren't disturbed: no more packets lost, and the wheel's frames as often as without the page |
| Q4 | All of it uses ≤ 10 % of the processor and ≤ 300 MB of memory, apart from the browser |
| Q5 | IF anything of the Live page fails, recording and wheel SHALL go on |
| Q6 | `src/f1dc/capture/` doesn't change |
| Q7 | No new package |
| Q8 | Light and dark mode, contrast ≥ 4.5:1, and usable with the keyboard |

## 8. Risks and open points
| # | Point | Impact | Action |
|---|---|---|---|
| 1 | In full screen, a click on the other monitor takes the driver out of the game | The plan is hard to change while driving | "Borderless" in the game's video settings avoids most of it. The plan is made to need few clicks. The wheel's buttons come later (#14) |
| 2 | Other cars stop at the same time | The rejoin position is wrong, as in 2 of 10 real stops | Decision 7; the laps around it are shown too (R4.7) |
| 3 | The reference lap from earlier drives ignores the car type today (`live/reference.py`) | The gap could be against another car | R7.2 needs it right. It is also corrected for the wheel, with Enzo's approval in the design |
| 4 | The game, recorder, wheel, page and browser run at the same time | The game could stutter | Q3 and Q4 are measured with real data, and Enzo checks it in the game |
| 5 | The game's weather forecast could be wrong | A wrong warning about rain | Compared with two real races in which rain began: right to the minute (design 1) |
| 6 | Too much on one page | Nothing is found quickly | An interactive version with a real race is shown before the design is approved |
| 7 | Setting the tyre by pressing the game's keys from a program | The anti-cheat could see it as cheating, and the telemetry only says which menu is open, not which tyre is chosen | Not in this version. Strategists already limits it to races against the AI, after a confirmation |
