# Assetto Corsa, Races and Live: Requirements

> Status: approved 2027-01-01, with the changes of design §10 approved the same day
> Branch: `013-assetto-corsa-live` · Interface with the wheel: `wheel-interface.md` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
Since version 0.3.0, Assetto Corsa is recorded, and practices are shown in the library. Three things are missing that F1 23 has: a race can't be looked at, the wheel and the live page stay empty while driving, and nothing is known about the other cars.

The result wanted: the driver races in Assetto Corsa with live data on the wheel and on the second monitor, sees the gaps to the other cars, and finds the race in the library afterwards.

It is built in four steps. Each one is useful without the next:

| Step | What | Needs |
|---|---|---|
| A | Races in the library | The race recorded on 2027-01-01 |
| B | The wheel and the live page, for the driver's own car | The recordings that exist, then one drive with the wheel |
| B2 | The coach on the live page: where time was lost, and what the tyres and the pace say | The recordings that exist |
| C | Places and gaps of the other cars | An add-on in the game, and a new race with it |

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| Races against the AI in the library | Qualifying, hotlap, time attack and online: they wait until a real recording of each was checked (`Implementation.md` #10) |
| The wheel and the live page for Assetto Corsa, in practice and races | The plan for the next stop in Assetto Corsa (decision 6) |
| A coach on the live page, for the driver's own car (R8) | Advice by voice, and advice on strategy: Strategists |
| The place, gaps, laps and lap times of all cars, through an add-on | Speed, lines and tyres of the other cars (`Implementation.md` #5) |
| Telling the wheel which game runs, and sending the values its layout needs | Changing what the buttons of the wheel do in each game |
| Small fix: a lap in which the car never moved (R7.1) | Drawing the layouts on the wheel's screen: a feature of the project F1 Steering Wheel, because its firmware draws the pages |
| | iRacing and other games (`Implementation.md` #10) |

## 3. Decisions
Made earlier and still valid:

| # | Decision | Date |
|---|---|---|
| 1 | Of the other cars, gaps and maybe the place on the track are enough. An add-on inside the game is allowed for that | 2026-12-30 |
| 2 | The game is version 1.16.4, without mods | 2026-12-30 |
| 3 | Laps of different games are never compared | 2026-12-31 |
| 4 | The steps are built in the order A, B, B2, C | 2027-01-01 |
| 10 | Each game has its own layout on the wheel, and the wheel changes to it by itself | 2027-01-01 |
| 11 | For Assetto Corsa, the live page is a driving coach and not a copy of the F1 page. It is built after the basic page and the wheel | 2027-01-01 |

Decided with this document, 2027-01-01:

| # | Decision | Why |
|---|---|---|
| 5 | The wheel gets the messages of today, and in addition which game is running and the values that only this game has. What a game doesn't give is sent as "not available" | The wheel can choose the layout (decision 10), and today's firmware keeps working until it has the layouts |
| 6 | The live page has no plan for the next stop in this version, only a place for it. It shows for how many laps the fuel lasts and whether that is enough | The place after a stop needs the gaps of the add-on, and the game gives neither the tyre sets nor the cost of a stop |
| 7 | Without the add-on, the page shows the place with the words "at the line", and the wheel shows none | The game changed the place only at the finish line (section 5). The wheel has no room to say so |
| 8 | The driver installs the add-on with one button or command, and can remove it the same way. It is never installed without being asked | It is a file in the game's folder |
| 9 | What the driver does after the finish isn't part of the race: no lap, no stop | In the recorded race it appeared as a sixth lap with two more stops |

## 4. Glossary
| Term | Meaning |
|---|---|
| Add-on | A small program that the game itself runs. The game calls it an app |
| Gap | The time between two cars passing the same place on the track |
| Place | The position in the race: 1 is the leader |
| Finish | The moment the driver crosses the line at the end of the last lap of the race |
| Stop | Standing in the pit box during the race |
| Coach | The part of the live page that says in which corners time was lost, and what was different there |
| Corner | A named part of the circuit from the game's files. Without names, a braking zone as on the Lap page |
| Reference lap | The lap that the time difference on the wheel and the page refers to |
| Not available | The page says so or shows "–". The wheel gets the value that stands for it, never 0 |

## 5. What was measured
The race of 2027-01-01: Mugello, 5 laps, 7 cars, one stop, 14.7 minutes. "All drives" are this race and 11 practices with 6 cars.

| Point | Measured | Used for |
|---|---|---|
| Recording | 54,880 copies, none missing | step A |
| Lap times | 5 laps. In each, the sectors add up to the lap time | R1.2 |
| Time left | Infinite until 10 s before the start, then it counts down, and below 0 during the race. With today's program, lap 1 gets the time of lap 2, and lap 3 is lost | R1.2 |
| Place | 7 at the start, and 1 from the first crossing of the line. It didn't change in between | decision 7 |
| Finish | The flag changes to number 5 together with the last lap. The game goes on afterwards | R1.4 |
| Stop | 28.7 s in the pit box. The tyre name changed, and the fuel rose | R1.5 |
| Stints | Shown as 4, although the tyres were changed once | R1.6 |
| Other cars | Only their number, and in the game settings their models and AI level. No place, gap or lap time | step C |
| Brake temperature | 26 °C all the time in all drives: not simulated | R2.4 |
| DRS, ERS and KERS | No car driven so far has them | R2.4 |
| Engine speed | Above the maximum that the game names, by up to about 10 % | R2.6 |
| Fuel use | Switched off in 9 of the 12 drives | R3.4 |
| Maps and corner names | The game's files have a map for all 45 installed layouts, and corner names for 35 | R8.3, R3.10 |
| Tyre surface | In the race, the front left was 12 °C hotter outside than inside (medians 97 and 85 °C) | R8.6 |
| Steering force | Above 1 for 7 % of the race. Whether that means that the wheel is at its limit isn't known | R8.9 |
| Add-on | The game's own list names for every car: place on the track, laps, last and best lap, speed, and whether it is in the pits. **Not tried yet** | R4 |

**Not measured yet:** blue, yellow and other flags, penalties, a race by time instead of laps, a lapped car, and cars with DRS or ERS.

## 6. Requirements
### R1. Races in the library (step A)
**User story:** As the driver, I want to look at a race as I do in F1 23, so that I see where I won or lost time.

| ID | Acceptance criterion |
|---|---|
| R1.1 | Races of Assetto Corsa that were recorded before this version SHALL appear in the library by themselves |
| R1.2 | Lap and sector times SHALL equal those of the game to the millisecond, for every lap of the race |
| R1.3 | The race SHALL show the place at the start, after each lap and at the finish |
| R1.4 | The race SHALL end at the finish. Nothing after it SHALL count as a lap, a stop or off the track |
| R1.5 | Each stop SHALL be shown once, with its lap, the time in the pit box and the tyre before and after |
| R1.6 | A new stint SHALL start only with a change of tyres |
| R1.7 | Lap 1, and laps that touch the pit lane, SHALL NOT count, and SHALL say why |
| R1.8 | IF a race is left before its finish, its laps SHALL be kept, and the race SHALL say that it wasn't finished |
| R1.9 | IF a race is limited by time, or has another form that wasn't measured, it SHALL wait, as the types of session that weren't checked |
| R1.10 | The practices that are in the library today SHALL keep their values, except where a tyre change was shown that didn't happen |

### R2. The wheel (step B)
**User story:** As the driver, I want the same wheel in both games, so that I don't have to set anything.

| ID | Acceptance criterion |
|---|---|
| R2.1 | WHILE the recorder window is open and a drive runs in Assetto Corsa, the wheel SHALL get its data, with saving on and off |
| R2.2 | Today's firmware SHALL keep working. Until it has a layout for Assetto Corsa, it SHALL show its pages of today |
| R2.3 | It SHALL get: gear, speed, engine speed, shift lights, pit limiter, pit lane, lap, number of laps, lap time, time difference to the reference lap, expected lap time, sector, brake balance, whether the lap still counts, and for each tyre temperature inside and on the surface, pressure and wear |
| R2.4 | IF the game or the car doesn't give a value, the wheel SHALL get "not available". This SHALL hold for the brake temperature, and for DRS and battery in cars without them |
| R2.5 | The fuel SHALL be sent in laps once it can be calculated from a full lap of this drive |
| R2.6 | The shift lights SHALL reach their maximum no later than the highest engine speed that the game names for the car |
| R2.7 | The tyres SHALL NOT be called cold or hot, because the right range of each tyre isn't known |
| R2.8 | A flag SHALL only be sent once its number was seen in a real recording. Until then it SHALL be "not available" |
| R2.9 | WHEN the game is paused or closed, the wheel SHALL NOT show old values as if they were live |
| R2.10 | WHEN the driver changes the game, the wheel SHALL follow in ≤ 5 s, without a restart of the recorder |
| R2.11 | IF both games run, the wheel and the page SHALL show the one in which a car is driven, and SHALL NOT mix their values |
| R2.12 | WHEN a drive starts, the wheel SHALL be told which game it is, in ≤ 5 s, and again at least every 2 s, so that a wheel that was switched on later knows it too |
| R2.13 | The wheel SHALL also get the values that its layout for Assetto Corsa needs and F1 23 doesn't have. The layout is drawn in the project F1 Steering Wheel, and Enzo chooses the values there. `wheel-interface.md` has the list to choose from |
| R2.14 | A further game, such as iRacing, SHALL only need a new number for the game. IF the wheel doesn't know a number, it SHALL be able to show its pages of today |

### R3. The live page (step B)
**User story:** As the driver, I want the second monitor to help me in this game too.

| ID | Acceptance criterion |
|---|---|
| R3.1 | The page SHALL show a drive of Assetto Corsa by itself, in both views, and SHALL name the game |
| R3.2 | It SHALL show: lap, sectors, difference to the reference lap, expected lap time, whether the lap counts, tyres, fuel, damage, brake balance, air and track temperature, grip, the driver on the map, and the laps of this drive |
| R3.3 | Parts that this game can't fill SHALL be left out or say "not available". The page SHALL NOT show 0 or an empty chart for them |
| R3.4 | In a race, the page SHALL show for how many laps the fuel lasts, and how many laps are too many or missing at the finish, and that this is a forecast. IF the use of fuel is switched off, it SHALL say so |
| R3.5 | The reference lap SHALL be the best counting lap of this drive, or of an earlier drive with the same circuit, layout and car model. The page SHALL name it, and say what differs |
| R3.6 | The difference SHALL be taken at the same metre |
| R3.7 | Of the warnings of 010, those SHALL work whose values exist: invalid lap, new damage and fuel missing |
| R3.8 | WHEN the page is opened during a drive, it SHALL show the whole drive so far |
| R3.9 | Lap times, sector times and whether a lap counts SHALL equal those of the library after the drive |
| R3.10 | The map SHALL show from the first lap, made from the game's own map. IF the game has none, the page SHALL say that it comes after the first full lap |
| R3.11 | Without the add-on, the page SHALL say that the other cars are missing and how to get them |
| R3.12 | The view for driving SHALL show very large only: the difference, the expected lap time, the fuel, the most important warning and, with the add-on, the gaps. Lap and place SHALL be there in a smaller size |

### R4. Places and gaps (step C)
**User story:** As the driver, I want to know how far the cars around me are, so that I can attack or defend.

| ID | Acceptance criterion |
|---|---|
| R4.1 | With the add-on, the wheel and the page SHALL show the place during the whole lap, and the gaps to the car ahead and the car behind, with their direction |
| R4.2 | A gap SHALL be the time between the two cars at the same metre, and SHALL be right within 0.1 s |
| R4.3 | The place SHALL follow an overtake in ≤ 1 s |
| R4.4 | The page SHALL show all cars: place, name, car, gap, laps, last lap, best lap, whether in the pits, and where they are on the map |
| R4.5 | A car that is a lap ahead or behind SHALL be shown with its laps, not with a gap in seconds |
| R4.6 | WHILE the driver is in the pits or leads, the gap ahead SHALL be as for F1 23. The same SHALL hold for the last car and the gap behind |
| R4.7 | What the add-on gives SHALL be saved with the drive, as it was given, before anything is calculated from it |
| R4.8 | In the library, the race SHALL show the places and lap times of all cars. IF the add-on didn't run, it SHALL say that the other cars weren't recorded |
| R4.9 | IF the add-on is missing, stops or gives wrong values, recording, wheel and page SHALL go on as in step B |
| R4.10 | WHEN a drive is shared or used as test data, the names of other drivers SHALL be removed |

### R5. The add-on (step C)
**User story:** As the driver, I want to set it up once and forget it.

| ID | Acceptance criterion |
|---|---|
| R5.1 | The add-on SHALL be installed only when the driver asks for it, and SHALL be removable the same way |
| R5.2 | Installing and removing SHALL only touch the add-on's own folder. No file of the game or of another add-on SHALL be changed |
| R5.3 | The app SHALL say in ≤ 3 steps how to switch the add-on on in the game |
| R5.4 | The recorder window SHALL say whether the add-on is running |
| R5.5 | The add-on SHALL only read from the game, and SHALL send its values only within this PC |
| R5.6 | IF the add-on is of another version than the app, the app SHALL say so and offer to replace it |

### R8. The coach (step B2)
**User story:** As the driver, I want to know after each lap which corner to work on, so that I get faster during the drive and not only afterwards.

| ID | Acceptance criterion |
|---|---|
| R8.1 | WHEN a full lap ends, the page SHALL show in ≤ 2 s the three corners that cost the most time against the reference lap, each with its name and the time |
| R8.2 | For the first of them, the page SHALL say what was different: where braking began, in metres, the lowest speed, and where full throttle came back. It SHALL leave out what was the same |
| R8.3 | Corners SHALL have the names of the game. IF a layout has none, the page SHALL give the number of the corner and its distance |
| R8.4 | The view for driving SHALL show only the first corner, for 5 to 10 s after the line, and not while the driver brakes for the next corner |
| R8.5 | IF there is no reference lap, or the lap touched the pit lane, went off the track, wasn't recorded in full or was the first lap of a race, the page SHALL say so and SHALL NOT give advice |
| R8.6 | For each tyre, the page SHALL show the surface temperature inside, in the middle and outside, and the pressure with its difference to the driver's own best laps with the same car, circuit and tyre. IF there are none, it SHALL say so. It SHALL NOT call a pressure right or wrong |
| R8.7 | After at least 4 counting laps, the page SHALL show by how much the laps get slower or faster, in seconds per lap |
| R8.8 | The times and differences of the coach SHALL equal those of the Lap page for the same two laps |
| R8.9 | Locked wheels, spinning wheels and the steering force at its limit SHALL only be shown once a test with real drives has confirmed the limits. Until then they SHALL be left out |
| R8.10 | The coach SHALL show facts and differences. It SHALL NOT recommend a strategy |
| R8.11 | WHEN the pressure or the temperature of a tyre is clearly above the driver's own best laps, the page SHALL warn, with the number and what it is compared with. The design sets the limit from real drives |

### R6. F1 23 stays as it is
| ID | Acceptance criterion |
|---|---|
| R6.1 | The wheel SHALL get the same values from a recorded F1 23 race as before. Only the name of the game is new |
| R6.2 | The live page and the library SHALL show the same values for F1 23 as before |

### R7. Small fix
| ID | Acceptance criterion |
|---|---|
| R7.1 | IF a lap has no point on the track, the Lap page SHALL say that it has no charts, instead of drawing empty ones |

## 7. Quality limits
| ID | Limit |
|---|---|
| Q1 | The wheel gets its fast values ≥ 50 times per second |
| Q2 | From the game to the page: ≤ 100 ms for 95 of 100 values |
| Q3 | Recording isn't disturbed: the limits Q1 and Q2 of 012 hold with wheel, page and add-on running |
| Q4 | Wheel feed and page use no more processor time than the limit of 010 (≤ 10 %) |
| Q5 | The add-on uses ≤ 1 ms per picture of the game, with 20 cars |
| Q6 | IF wheel, page or add-on fails, recording SHALL go on |
| Q7 | The part that records uses only the standard library of Python |
| Q8 | No real lap data, no driver names and no files of the game in the repository |

## 8. Risks and open points
| # | Point | Impact | Action |
|---|---|---|---|
| 1 | The add-on was never tried. What the game's list promises could be missing or wrong | R4 and R5 could change | Step C starts with a small trial add-on and a real race. If it shows something else, this document is changed and approved again |
| 2 | The constitution doesn't allow the recorder to change files of the game, and it names only packets of F1 23 as the source for other cars | Installing the add-on writes a folder in the game, and the add-on is a new source | Installing is a separate action of the driver, not of the recorder. The design proposes the exact text; Enzo approves it before any code |
| 3 | The recorder has to pass its copies on to the wheel feed | It touches the part that must never wait | The design keeps the rule of today: pass on without waiting. Q3 is measured |
| 4 | The wheel's screen may show some "not available" values badly, because F1 23 rarely sends them | Strange signs on the wheel | Checked on the real wheel in step B. If needed, it becomes a wish for `WHL-FW` |
| 5 | That the place changes only at the line was seen in one race with one change | Decision 7 could be too careful | Checked again with the race of step C |
| 6 | In the recorded race the other cars were much slower | It doesn't test close gaps | The race of step C needs cars of similar speed, a few overtakes and a stop |
| 7 | The layouts need a change in the project F1 Steering Wheel | Until then, Assetto Corsa appears in the F1 layout, with gaps | The protocol page of this repo says what the wheel gets. The layouts get their own feature there |
| 8 | The coach could name a corner for the wrong reason, for example after traffic | Advice that doesn't help | It shows what was different and not why. Enzo checks it in real drives |
| 9 | The map and the corner names come from the game's files | They could differ from the recorded position | Checked with the recorded circuits. They are read on this PC and never copied into the repository |
| 10 | The change adds a source and an interface | The vault map would be out of date | A vault proposal comes with the design, before any code |
