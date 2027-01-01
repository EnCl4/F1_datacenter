# Assetto Corsa, Races and Live: Verification

> Status: plan approved 2027-01-01
> Requirements: `requirements.md` · Design: `design.md` · Interface with the wheel: `wheel-interface.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13, Node, Edge. Nothing heavy runs while times are measured |
| **The race** | Mugello, 2027-01-01: 5 laps, 7 cars, one stop. Real data, so never in the repository |
| **The practices** | 11 recordings of 6 cars, 2026-12-30 to 2027-01-01, also outside the repository |
| **The made-up drives** | Small drives written by the tests, for what was never recorded: a race that is left, two games, a fuel shortage |
| **The stand-in game** | `tests/ac_game.py`, which plays a drive into real shared memory under other names. Step C adds the add-on's memory |
| F1 23 | The reference race, sent again over UDP on free ports |
| Library | Copies in a temporary folder. `C:\F1Data` is never used |
| The real wheel | Enzo's, with today's firmware. **Only he can confirm these checks** |
| Tools | `pytest`, `npm test`, `tools/check_pages.mjs`, `rdc wheel inspect` |

Before a test with a real recorder, the ports and Enzo's recorder are checked.

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.
**(E)** needs Enzo, with the game or the wheel.

### 2.1 Step A: races in the library
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | Process a copy of a library in which the race waits, without any other command | The race is in the library, and no longer among the waiting drives | ✅ | Library with the race waiting: after a normal run of the new version it is shown, and nothing waits. `test_a_race_that_waited_appears_by_itself` | 2027-01-01 |
| R1.2 | T | All laps of the race against the game's own last lap and sector times in the recording | 5 laps and 15 sectors equal to the millisecond | ✅ | 5 laps and 15 sectors equal the recording to the millisecond | 2027-01-01 |
| R1.3 | T | The race; and a made-up one with a change of place at every line | Start 7, then 1 after each lap and at the finish. Made up: each place as given | ✅ | 7, then 1 five times. `test_the_place_at_the_start_and_after_each_lap` | 2027-01-01 |
| R1.4 | T | The race, with 12,722 copies after the finish | 5 laps. No stop, no lap and no time off the track after the finish | ✅ | 5 laps, nothing after the finish. `test_a_race_ends_at_its_finish`, also for the recorder window's list | 2027-01-01 |
| R1.5 | T | The race | One stop, lap 5, 28.7 s ± 0.1 s, Medium before and Soft after | ✅ | Lap 5, 28.675 s, Medium then Soft. `test_a_stop_has_its_lap_its_time_and_both_tyres` | 2027-01-01 |
| R1.6 | T | The race, all practices, and a made-up change to the same type of tyre | 2 stints in the race, 1 in each practice, 2 in the made-up drive | ✅ | 2 stints in the race, 1 in each practice; the one real change in an older test drive is still found | 2027-01-01 |
| R1.7 | T | The race | Lap 1: first lap. Laps 4 and 5: pit lane. None of them counts | ✅ | Lap 1 first lap, laps 4 and 5 pit. Lap 3 doesn't count either: off the track | 2027-01-01 |
| R1.8 | T | The race cut off on lap 4 | 3 full laps kept, and the page says on which lap it was left | ✅ | The race cut off on lap 4: 3 full laps. The page with made-up values: "You left the race on lap 4." | 2027-01-01 |
| R1.9 | T | The race with 0 as its number of laps; the types qualifying, hotlap and time attack | All wait, and no value is shown | ✅ | `test_a_race_by_time_waits`, `test_an_unmeasured_type_waits_until_a_version_knows_it` | 2027-01-01 |
| R1.10 | T | All practices processed with 0.3.0 and with the new version, every table compared | Equal, except in laps with a false tyre change: tyre averages, tyre age and stints | ✅ | 13 drives, all tables: 9 equal, 4 differ only through the false change on lap 1 | 2027-01-01 |
| R7.1 | T, D | The drive in which the car never moved, on the Lap page | One sentence and no chart. The page check that failed in 0.3.0 passes | ✅ | "This lap has no point on the track, so it has no charts." Page checks of that drive: 36 of 36 | 2027-01-01 |

### 2.2 Step B: the wheel
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R2.1 | T | The stand-in game, a real recorder and the live service with a simulated wheel; saving on and off | The same frames both times | ✅ | `test_from_the_game_to_the_wheel_with_both_games`, and the run of Q1. The switch for saving is only in the window: recorder and live service aren't told, so they do the same both times | 2027-01-01 |
| R2.2 | T | The frames of the race read by the decoding code of today's `WHL-FW`, built on the PC | Every frame is accepted; no flag, safety car or alert | ✅ | Compiled on the PC: all 59,532 frames of the race accepted, longest 93 bytes, no safety car and no flag. "PIT LIMITER" in 654 frames, because it was on | 2027-01-01 |
| R2.2 | D (E) | The real wheel with today's firmware, one drive | The F1 pages, `--` where there is no value, no wrong alert | ⬜ | | |
| R2.3 | T | 100 moments of the race: each field against the copy it came from | All equal after rounding | ✅ | 100 moments in each of 12 drives: no difference | 2027-01-01 |
| R2.4 | T | The race: brake temperature, DRS, battery, tyre status, flags | All "not available", none 0 | ✅ | As R2.3: all not available | 2027-01-01 |
| R2.5 | T | A practice with fuel use, and the race without it | Not available before the first full lap, then fuel ÷ use within 0.01 laps. Without fuel use: not available | ✅ | 37,726 values in two practices; a third one without a full lap outside the pits has none. Race: not available | 2027-01-01 |
| R2.6 | T | Engine speed from 0 to 110 % of the maximum | 0 at 80 %, 100 and all lights at 98 % and above | ✅ | `test_ac_engine.py` | 2027-01-01 |
| R2.7, R2.8 | T | All frames of all drives | Tyre status and flags always "not available" | ✅ | 12 drives and the race | 2027-01-01 |
| R2.9 | T | The race with its pause; then the game ends | `data_age_ms` > 200 within 0.3 s of the pause. No active frame later than 2.5 s after the game ended | ✅ | `test_ac_engine.py`, `test_switch.py`, with made-up drives | 2027-01-01 |
| R2.10, R2.12 | T | F1 23, then Assetto Corsa, and back, 10 times; a receiver that starts late | The right number in ≤ 5 s each time; then again at least every 2 s | ✅ | `test_switch.py`, `test_from_the_game_to_the_wheel_with_both_games` | 2027-01-01 |
| R2.11 | T | Both games at once: one drives and the other is paused, both ways | Only the driven game. Between the games one inactive `FAST` and `SESSION`; no frame with values of both | ✅ | As R2.10. The page: `test_hub.py` | 2027-01-01 |
| R2.13 | T | The fields of `wheel-interface.md` §4, written and read again, with and without values | All equal. `CAR` has 83 bytes of content, and F1 23 has 59 | ✅ | `test_serial_protocol.py`; the example of the interface gives the same bytes | 2027-01-01 |
| R2.13 | I (E) | Enzo compares the list with the layout of his other project | Nothing is missing | ⬜ | | |
| R2.14 | T | A frame with the game number 2 and 200 | Today's decoding code accepts it | ✅ | 8,000 frames | 2027-01-01 |
| R6.1 | T | The reference race through the program of `dev` and the new one | The same bytes in every frame | ✅ | 42,218 frames, 1,942,404 bytes equal | 2027-01-01 |

### 2.3 Step B: the live page
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1, R3.2 | T, D | The race and a practice, sent again at their own speed; both views | The page starts by itself and names the game. Every value of R3.2 is there, and equals the copy | ✅ | Real drives at their own speed in both views; the messages against the copies: `test_ac_page.py` | 2027-01-01 |
| R3.3 | T | The text and the charts of both views, in every state | No 0 and no empty chart for a missing value | ✅ | `ac_words.test.ts`, `ac_rules.test.ts`, `test_ac_page.py`, and `check_pages.mjs live` with missing values | 2027-01-01 |
| R3.4 | T | A made-up race with too much and one with too little fuel; the real race without fuel use | Laps and difference as calculated by hand, with the word "forecast". "Fuel use is switched off" | ✅ | `ac_words.test.ts`, `test_ac_engine.py`; the race says "Fuel use is switched off" | 2027-01-01 |
| R3.5 | T | A first drive, a drive with an earlier one, and another tyre | The right lap is named, with what differs. Never a lap of another car, layout or game | ✅ | `test_ac_engine.py`, with the rule of the Compare page | 2027-01-01 |
| R3.6 | T | The difference at 200 places of a lap against the two traces | Equal within 5 ms, at the same metre | ⚠️ | Equal within 5 ms in 55,077 of 55,104 copies of three drives. The other 27 are in the first 43 m or the last metre, up to 42 ms off (see §3) | 2027-01-01 |
| R3.7 | T | Made-up damage, fuel shortage and a lap off the track | Each warning starts and ends as in design §5.5 | ✅ | `ac_rules.test.ts` | 2027-01-01 |
| R3.8 | T | The page opened at 20 random moments of the race | The same laps and values as a page that was open from the start, in ≤ 10 s | ✅ | 20 moments: no difference, 0.4 to 3.4 s. Practices: 6.1 s at most | 2027-01-01 |
| R3.9 | T | All laps of all drives: page against library | Times, sectors, counts and reasons equal | ✅ | 12 drives: equal | 2027-01-01 |
| R3.10 | T, D | All 45 layouts; then the map with a recorded drive | 38 closed maps, 6 open ones. One says that it comes after the first lap. Driven line ≤ 10 m from the map | ⚠️ | 38 closed, 6 open, 1 after the first lap; 35 with corner names. Driven line: 9.5 m at most on laps without the pits, 21 m near the pit entry and exit (see §3) | 2027-01-01 |
| R3.11 | D | A race without the add-on | The sentence of design §5.5 | ⬜ | | |
| R3.12 | D | "While driving" at 1920 × 1080 | Sizes of 010 §5.7, and nothing outside the window | ✅ | Pictures of both views, `check_pages.mjs live` | 2027-01-01 |
| R3.12 | D (E) | Enzo drives with the page beside the game | He can read it while driving | ⬜ | | |
| R6.2 | T | The live page and the library with the reference race: `dev` against the new version | The same messages and answers, apart from the game's name | ⬜ | | |

### 2.4 Step B2: the coach
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R8.1 | T | Every counting lap of all drives, sent at the real speed | The result in ≤ 2 s after the line; the three largest losses in the right order | ✅ | The two real laps that get advice, at their own speed: 49 and 82 ms. The Nordschleife with 51 zones: 211 ms. Order: `test_ac_coach.py` | 2027-01-01 |
| R8.2 | T | Two laps with known differences, and two equal ones | Metres, speed and throttle as given; what is equal is left out | ✅ | `test_ac_coach.py`, `ac_coach.test.ts` | 2027-01-01 |
| R8.3 | T | Mugello, the Nordschleife and a layout without names | The game's names; repeated ones have a number; without names: number and distance | ✅ | `test_ac_coach.py` with made-up names; real files of all layouts read | 2027-01-01 |
| R8.4 | T, D | Laps with a first corner early and late after the line | Visible for 5 to 10 s in all, never with the brake above 20 % | ✅ | `ac_coach.test.ts`; a real practice sent again: shown after the line and gone 10 s after it. IF the driver brakes almost all the time, it can be less than 5 s in all (design §5.6) | 2027-01-01 |
| R8.5 | T | No reference lap, a lap in the pits, one off the track, one with a gap | No advice, and the right reason | ✅ | `test_ac_coach.py`; the race shows first lap, no reference, off the track and pits | 2027-01-01 |
| R8.6 | T | The tyres of a lap against values calculated by hand; a drive with 2 counting laps | Equal. With fewer than 3 laps the page says so. No words like "too high" | ✅ | `test_ac_coach.py`, `ac_coach.test.ts` | 2027-01-01 |
| R8.7 | T | Made-up laps with +0.15 s and with 0 s per lap; 3 laps | 0.15, "steady", and nothing | ✅ | `test_ac_coach.py` | 2027-01-01 |
| R8.8 | T | Coach against the Lap page for the same two laps and the same laps in the library | All numbers equal | ✅ | 21 laps, 973,156 values, no difference. Two of them get advice; with a looser rule only for the test 11 laps, also no difference | 2027-01-01 |
| R8.9, R8.10 | I | All sentences of the coach | No locked or spinning wheels, no steering limit, no advice on strategy | ✅ | All sentences read: none of these | 2027-01-01 |
| R8.11 | T | Pressure and temperature rising and falling across the limits | One warning, with the number and what it is compared with; no flicker | ✅ | `ac_coach.test.ts` | 2027-01-01 |
| R8.11 | A (E) | The drives of step B2: how far do good laps differ? | The limit is confirmed or changed, and Enzo approves it | ⬜ | | |
| R8.1, R8.2 | D (E) | Enzo drives 5 laps with the coach | The corner fits what he felt, or the reason is understood | ⬜ | | |

### 2.5 Step C: the trial
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4, R5 | T (E) | The trial add-on in a race of ≥ 8 laps, cars of similar speed, two overtakes, one stop | Every question of design §5.7 is answered with a number. Then design §4.6 and §5.7 are made final and approved again | ⬜ | | |

### 2.6 Step C: places, gaps and the add-on
The rows are checked again after the trial, and changed if it showed something else.

| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1, R4.6 | T | The race of the trial, sent again: leading, in the pits, last, in the middle | Place and both gaps on wheel and page, with the right direction; "not available" where F1 23 has none | ⬜ | | |
| R4.2 | T | The calculated gap at each line crossing against the difference between the crossings | ≤ 0.1 s, for every pair of neighbours | ⬜ | | |
| R4.3 | T | Both overtakes of the trial race | The new place in ≤ 1 s | ⬜ | | |
| R4.4, R4.5 | T | All cars of the trial race; a made-up lapped car | All values there and equal to the recording; laps instead of seconds | ⬜ | | |
| R4.7 | T | The saved records against what the stand-in add-on wrote | The same bytes | ⬜ | | |
| R4.8 | T, D | The trial race and the race of 2027-01-01 in the library | All cars with places and lap times; and "weren't recorded" | ⬜ | | |
| R4.9 | T | The add-on missing, stopped, and with wrong values | Recording complete; wheel and page as in step B within 3 s | ⬜ | | |
| R4.10 | T | `make_ac_fixture.py` with the trial race | No name of another driver in the file | ⬜ | | |
| R5.1, R5.2 | T | Install, remove and both twice, in a copy of the game's folder with another add-on; each file compared before and after | Only `apps/python/rdc_cars` changes. Nothing happens without the command | ⬜ | | |
| R5.3, R5.4 | D (E) | Enzo installs it and switches it on | ≤ 3 steps; the window says "running" | ⬜ | | |
| R5.5 | I | Every call in the add-on | Only reading calls to the game, and no network | ⬜ | | |
| R5.6 | T | An older version installed | The window says so, and replaces it on request | ⬜ | | |

### 2.7 Quality limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1 | T | Count the `FAST` frames over 5 minutes of the race at its real speed | ≥ 50 per second in every second of driving | ✅ | 303 seconds of the race: 62 at least. From the stand-in game to a simulated wheel | 2027-01-01 |
| Q2 | T | Time from the copy to the page, 5 minutes | ≤ 100 ms for 95 % | ✅ | The same run: 2.2 ms for 95 %, 59 ms at most | 2027-01-01 |
| Q3 | T | The checks Q1 and Q2 of 012 with wheel, page and, in step C, the add-on's memory | The limits of 012 hold; no copy is lost because of the live part | ⬜ | Step B, the same run: 62.5 copies per second, 0 of 19,078 missing, longest gap 19 ms. With the add-on in step C | 2027-01-01 |
| Q4 | T | Processor time of service and library, 5 minutes | ≤ 10 % together, measured as in 010 | ⬜ | Step B, the same run: service 2.3 % and library 2.4 % of one core. With the add-on in step C | 2027-01-01 |
| Q5 | T (E) | The time that the add-on measures itself, 20 cars | ≤ 1 ms for 99 of 100 pictures | ⬜ | | |
| Q6 | T | End service, page and add-on by force, 10 times each | The recording is complete each time | ⬜ | Service and page: 10 times each, 0 of 1,400 copies missing. The add-on in step C | 2027-01-01 |
| Q7 | T | `tests/contract/test_capture_isolation.py` | Passes | ✅ | Passes | 2027-01-01 |
| Q8 | I | All files of the branch | No real lap data, names, or files of the game | ⬜ | | |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
| R3.6 | Right at the line, the difference can be up to 42 ms off for an instant (27 of 55,104 copies) | The game shows the same place in two copies there, while its lap clock goes on. The next copies are right, and no lap time uses it |  2027-01-01 |
| R3.10 | On laps through the pits, the driven line is up to 21 m from the map | The map shows the circuit, not the road to the pits. Laps without the pits meet the limit |  2027-01-01 |
