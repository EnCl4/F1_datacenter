# Assetto Corsa: Verification

> Status: plan approved 2026-12-31. Done on 2026-12-31, with the exceptions in section 3. The frame rate was not measured
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13, Node 22, Edge. Nothing heavy running while times are measured |
| **The test drive** | The practice at Mugello of 2026-12-30, with its settings files, in `C:\RDC-test-data\assetto-corsa\`. Real data, so never in the repository |
| **The stand-in game** | `tests/ac_game.py`: puts values into real shared memory under other names, at the speed of the game. It plays the test drive, or a drive made up by a test |
| Library | A copy of `C:\F1Data` in a temporary folder. **The real folder is only read** |
| F1 23 | Real recordings sent again to a real recorder over UDP, on free ports |
| Tools | `pytest`, `npm test`, `tools/check_pages.mjs` |

**What can't be checked now.** Enzo doesn't drive for tests at the moment. Checks that need the real game are in §2.8. They are done with his first normal drives, after the merge into `dev`. Until then they stay ⬜, are listed in `Implementation.md`, and the feature isn't closed or merged into `main`.

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.

### 2.1 Recording
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1, R1.3 | T | `test_ac_recorder.py`: open the stand-in game before and after the recorder; send F1 23 in the same run | Both games recorded, no setting changed | ✅ | `test_ac_recorder.py`: both games in any order | 2026-12-31 |
| R1.2 | T | The real recorder window with the stand-in game, 5 starts | "Recording", game, circuit and lap in ≤ 5 s each time | ✅ | `test_window_ac.py`. Real recorder and window, 7 starts: 0.5 to 1.2 s | 2026-12-31 |
| R1.4 | T | Start the recorder at 200 s of the test drive | The rest is recorded; the window says that it started late | ✅ | `test_started_late`, `test_what_the_window_warns_of` | 2026-12-31 |
| R1.5 | T | Play the test drive and compare each saved copy with the bytes that the stand-in game wrote | All equal; no copy mixes two moments | ✅ | `test_every_copy_is_what_the_game_showed_at_one_moment` | 2026-12-31 |
| R1.6 | T | Change `race.ini` and `assists.ini` after the start of a drive | The recording holds the files as they were at the start, byte for byte | ✅ | `test_the_settings_are_saved_as_they_were_at_the_start` | 2026-12-31 |
| R1.7 | I, T | Read the Windows calls in `capture/memory.py`; try to write through its view; compare the settings files before and after | Memory opened for reading only; writing fails; files unchanged | ✅ | `test_the_memory_is_opened_for_reading_only`; the calls in `capture/memory.py` read | 2026-12-31 |
| R1.8 | T | End the stand-in game by force, and the recorder by force, 20 times each at random moments | Every recording can be processed; at most the last 3 s are missing | ✅ | 20 and 20 forced ends at random moments: at most 0.8 s and 1.1 s missing, all 40 recordings processed. After a killed recorder, the app waits 10 s before it processes the recording, as before | 2026-12-31 |
| R1.9 | T | Both games at the same time for 10 minutes; make the Assetto Corsa reader fail once | Two recordings; the F1 23 one is equal to the packets sent, 0 lost, also after the failure | ⚠️ | 23 minutes of both games: 502,059 F1 23 packets in order, same bytes, none missing between them. In 50 s with 30,000 packets of a real race: all recorded. `test_a_failing_reader_leaves_f1_23_alone_and_comes_back`. Run ended early (3) | 2026-12-31 |
| R1.10 | T | The status "off" and "replay" for 60 s each | No file | ✅ | `test_no_drive_in_a_menu_or_a_replay`, shorter than 60 s | 2026-12-31 |
| R1.11 | T | Another version, and no version at all | Saved; the window says that the version isn't known; no values in the library | ✅ | `test_an_unknown_version_is_saved_whole`, `test_an_unknown_memory_waits_without_a_look_at_its_values` | 2026-12-31 |

### 2.2 Drives
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R2.1 | T | `test_ac_drives.py`: change the session, car, circuit and game process, one by one | One new drive for each change | ✅ | `test_ac_drives.py`: `test_each_change_begins_exactly_one_drive`; `test_a_restart_and_each_change_begin_a_new_drive` | 2026-12-31 |
| R2.2, R2.3 | T | The test drive, with its pause and restart | Exactly 2 drives, with 2 and 1 full laps; the pause isn't in the driving time | ✅ | `test_the_test_drive_is_two_drives`, `test_the_test_drive_has_the_laps_of_the_game`, `test_a_pause_is_no_driving` | 2026-12-31 |
| R2.4 | T | Close and open the recorder at 20 random moments of the test drive, for 5 to 60 s | One drive each time, unless the restart lay in between | ✅ | `test_the_recorder_closed_at_any_second_of_the_test_drive`: every second, closed for 5, 13 and 60 s | 2026-12-31 |
| R2.5 | T | A drive of 60 s | Treated as an F1 23 drive without a full lap | ✅ | `test_a_drive_without_a_full_lap_is_kept_as_for_f1_23` | 2026-12-31 |
| R2.6 | T | The tests of spec 009 with Assetto Corsa drives: button, question, delete, note | The same results; circuit, type, length and laps in the question equal the library | ✅ | `test_window_ac.py`, `test_recorded_ac.py`; the tests of spec 009 pass | 2026-12-31 |
| R2.7 | T | Process the test drive twice | All tables equal, apart from the time of processing | ✅ | `test_the_test_drive_twice`, `test_processing_again_gives_the_same_bytes` | 2026-12-31 |
| R2.8 | T | The test drive with the session number changed to race, hotlap and an unknown one; then add the type to the list | Saved and counted as waiting, no value shown; after the change, the drive appears | ✅ | `test_an_unmeasured_type_waits_until_a_version_knows_it`, `test_waiting.py` | 2026-12-31 |

### 2.3 Laps
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1 | T | The test drive against §5 of the requirements and the game's `race_out.json` | All 3 lap times and all 9 sectors equal to the millisecond. The values are kept outside the repository | ✅ | `test_the_test_drive_has_the_laps_of_the_game`: 3 laps and 9 sectors equal | 2026-12-31 |
| R3.2 | T | The grid of each lap | One point per metre, from the start line to the track length, always forward. The game's own distance counter equals the speed added up, within 2 m per lap | ✅ | `test_the_grid_has_one_row_per_metre_and_ends_with_the_lap_time`, `test_two_laps_of_the_test_drive_are_at_the_same_place` | 2026-12-31 |
| R3.2 | T | Signs of steering, g-force and the drawing: 5 corners and 5 braking zones of the test drive | The same signs as F1 23; the circuit isn't mirrored, compared with the game's `map.png` | ✅ | `test_the_directions_are_those_of_f1_23`: 5 corners, 5 braking zones. 89 % of the driven points lie on the road of `map.png`, 8 % if it is mirrored | 2026-12-31 |
| R3.3, R3.4, R3.6 | T | The three laps of the test drive, and laps made up by a test | None of the three counts. Reasons: pit, pit, pit; laps 1 and 2 also marked "off track". A clean lap counts | ✅ | `test_the_test_drive_has_the_laps_of_the_game`, `test_clean_laps_count_and_have_the_times_of_the_game`, `test_a_lap_off_the_track_is_marked_and_does_not_count` | 2026-12-31 |
| R3.5 | T | The rule with a made-up race | Lap 1 doesn't count, with its reason | ✅ | `test_a_first_lap_in_a_race_does_not_count` | 2026-12-31 |
| R3.7 | T | Remove 0.5 s of copies from the test drive | Missing in the charts and counted as loss | ✅ | `test_a_gap_is_missing_in_the_trace_and_counted_as_loss` | 2026-12-31 |
| R3.8 | T | Made-up circuits with 2 and 4 sectors | 2 and 4 sectors on the pages | ✅ | `test_the_circuit_decides_how_many_sectors_there_are`; on the pages, circuits with 1, 3 and 5 sectors | 2026-12-31 |

### 2.4 Comparing
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1 | T | Ask for a comparison between games, circuits and layouts | Refused, with the reason | ✅ | `test_api_two_games.py`: 3 tests of refused comparisons | 2026-12-31 |
| R4.1 | T | The numbers of all circuits, layouts and cars of the installed game | All different, all above 1,000,000,000 | ✅ | `test_every_installed_car_and_circuit_has_its_own_number` | 2026-12-31 |
| R4.2 | T | Two cars on one circuit | Two best laps and two lines of progress | ✅ | `test_the_best_laps_are_kept_for_each_car`; `drives.test.ts` | 2026-12-31 |
| R4.3 | T | Change each value of R4.3 alone | Each one is named as different | ✅ | `test_each_condition_that_differs_is_named` | 2026-12-31 |
| R4.4, R4.5 | T | With `assists.ini`, without it, and with an empty one | All 8 assists shown; otherwise "assists not known" | ✅ | `test_ac_assists.py`, `test_assists_that_cannot_be_read_are_not_known` | 2026-12-31 |

### 2.5 Pages
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.8 | T | `check_pages.mjs use` on a library with both games | The game in words on each page; the Month totals equal the sum of both | ✅ | `use`: 012 R5.1; the totals of 4 months equal the drives | 2026-12-31 |
| R5.2 | T | Libraries with one game and with both | The choice only with both; Home opens with the game of the newest drive | ✅ | `use`: 012 R5.2; `home.test.ts` | 2026-12-31 |
| R5.3 | T | All cars and circuits of the installed game; a missing and a broken file | The names of the game; otherwise its short name | ✅ | `test_every_installed_car_and_circuit_has_its_name`, `test_a_name_is_read_tolerantly` | 2026-12-31 |
| R5.4 | T | After the drive and Lap with two laps of the test drive. None of its laps counts, so one is marked as counting in a temporary copy | Every part works; the time gap at the line equals the difference of the lap times | ✅ | `views` on the test drive; `test_the_pages_work_with_the_test_drive` | 2026-12-31 |
| R5.5 | T | Car, against values read directly from the test drive | Equal for tyres, fuel, damage and brakes | ✅ | `test_the_test_drive_has_the_values_of_its_recording` | 2026-12-31 |
| R5.6 | T | The test drive: brake temperature, ERS, DRS and setup | "Not available", or not there; no 0 and no flat line | ✅ | `use`: 012 R5.5, R5.6; `test_what_the_game_does_not_give_is_empty_and_never_zero` | 2026-12-31 |
| R5.7 | T | The Race page with a made-up race | Own place, laps and stops; the sentence about other cars | ✅ | `use`: 012 R5.7, with a made-up race | 2026-12-31 |
| R5.9 | T | Close the window after the test drive | Its summary opens | ⚠️ | `test_the_summary_opens_for_a_drive_with_a_lap_that_counts`. It doesn't open for the test drive (3) | 2026-12-31 |
| All | D | Enzo looks at the pages with the test drive | He approves the look | ✅ | He saw five pages and asked for a neutral car (C14) | 2026-12-31 |

### 2.6 F1 23
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R6.1 | T | Process all real F1 23 drives again on a copy, and compare every table | Only the version and the new, empty columns differ | ✅ | 51 drives, 634 tables, 91 million values equal. Also different, as designed: `track_id` and `formula` have a wider type, with the same values | 2026-12-31 |
| R6.1 | T | The answers of the library before and after, with old and new sessions mixed | Equal, apart from the new fields | ✅ | `test_api_two_games.py`, `test_the_conditions_of_f1_23_are_those_of_before`; texts of 33 page views equal apart from the game's name | 2026-12-31 |
| R6.2 | T | Send a real drive; compare what arrives at the wheel's port. The tests of specs 004 and 010 | All packets, same bytes and order; the tests pass | ✅ | 30,000 packets of a real race with Assetto Corsa running: same bytes and order at the port. The tests of 004 and 010 pass | 2026-12-31 |
| R6.3 | T | The live page while the stand-in game drives | The sentence of design 5.6 | ✅ | `test_hub.py`; the real recorder and page in Edge | 2026-12-31 |

### 2.7 Quality limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1, Q2 | T | The stand-in game for 30 minutes, with F1 23 at the same time and another program writing 1 GB to the disk | ≥ 60 copies per second; ≤ 0.1 % missing; no gap > 0.1 s | ⚠️ | 62.5 copies per second; 2 of 87,179 missing (0.002 %); longest gap 40 ms. The run ended after 23 minutes (3) | 2026-12-31 |
| Q3 | T | The size of that recording | ≤ 0.25 GB per hour | ✅ | 0.212 GB per hour | 2026-12-31 |
| Q4 | T | Processor time of the recorder in that run, against the recorder of today | ≤ 5 % of one core more | ✅ | Two runs of a minute with and two without: 3.3 % and 2.5 % of one core, so 0.8 % more. Not in the long run, which ended before its report | 2026-12-31 |
| Q5 | T | `check_pages.mjs times` with both games and 1,000 drives | The limits of spec 008 | ⚠️ | 750 drives of F1 23 and 250 of Assetto Corsa: all limits met but one. The Lap page opens in 1.17 s, before this feature in 1.14 s. With 53 drives: 0.45 s (3) | 2026-12-31 |
| Q6 | T | `tests/contract/test_capture_isolation.py` | Pass | ✅ | Pass | 2026-12-31 |
| Q7 | I | The test file and `git diff --stat dev` | No names, no real lap time, no file of the game | ✅ | Read: no name, no real lap time, no file of the game. An earlier version of this file had lap times (3) | 2026-12-31 |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm test`, `tsc --noEmit`, `npm run build`, `check_pages.mjs views` and `use` | All pass | ⚠️ | 1,636 passed, 1 skipped, with the reference race; `ruff` and `tsc` clean; `npm test` 210; `views` 54 ok; `use` 79 ok, 2 not run because the library has no such drives, and one failure: deleting a drive (3) | 2026-12-31 |

### 2.8 With Enzo's first normal drives
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1, R1.2, R3.1 | D | A normal practice with the recorder open | Found without a click; the lap times equal the game's | ✅ | 10 practices on 3 circuits with 5 cars, found without a click. The best lap of each car on each circuit equals the game's personal best to the millisecond. All laps and sectors of the last session equal the game's own result file | 2026-12-31 |
| R1.10, R2.1 to R2.4 | D | What happens anyway: menus, a replay, a restart, another session | The drives in the library are the ones he drove | ⚠️ | Menus, pauses, restarts and new sessions: the drives are his. Not checked with a real replay, only by a test (3) | 2026-12-31 |
| R3.3 | A | Laps marked "off track", on more circuits | He agrees with the marks | ✅ | Vallelunga: he ran wide on the marked lap. Nordschleife: he found everything fine, and 46 stretches of more than 0.3 s in 3 laps were checked. In each, the tyres got dirty and all wheels were beyond the edge that the game's circuit file gives. The game itself counted no cut in these laps, so our rule is stricter, as decided (requirements, decision 6) | 2026-12-31 |
| R4.4, R4.5 | A | The assists of the menu against `assists.ini` | Equal; stability control explained | ✅ | He looked at the menu: all as the app shows it. The drives have both "on" and "factory" (design, C16). Stability control is a percentage. The game's memory says 0 for it in all drives; the reason isn't known, and the app doesn't use it | 2026-12-31 |
| Q1, Q2 | A | The recordings of drives, together at least 30 minutes | As in §2.7 | ✅ | 102.2 minutes in 10 practices: 62.5 copies per second, 5 of 383,179 missing (0.001 %), 0.21 GB per hour. Longest gap 48 ms, in the first seconds of a drive, with the car standing. Gaps up to 0.93 s only at the end of a pause, when the game itself moved on by 23 ms or less | 2026-12-31 |
| Q4 | T | Frame rate in the same replay, 3 times with and 3 times without the recorder | ≤ 1 % lower | ⚠️ | Not measured (3) | 2026-12-31 |

A race, a qualifying, a hotlap, a time attack and an online session each need their own check when the first recording exists (R2.8). That is a later step and doesn't hold up this feature. It includes R3.5 and R5.7 on a real race.

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
| Q1, Q2, R1.9 | The run of 30 minutes ended after 23, because the session that ran it was started again | All limits were met in those 23 minutes. The checks of §2.8 look at 30 minutes of real drives | 2026-12-31 |
| Q5 | With 1,000 drives, the Lap page opens in 1.17 s instead of 1 s | It was 1.14 s before this feature. Each list reads a file per drive. With 53 drives it takes 0.45 s. In `Implementation.md` | 2026-12-31 |
| R5.9 | The plan says that the summary of the test drive opens. It doesn't, because none of its laps counts | The rule of spec 008 is the same for both games: the summary opens for a drive with a lap that counts, and does so for Assetto Corsa. The plan was wrong | 2026-12-31 |
| Q7 | An earlier version of this file had lap times of the test drive | Removed from the file the same day. The history stays as it is, because changing it would need a forced push | 2026-12-31 |
| 008 R12.3 | With both games in the library, a deleted drive is gone after 1.03 s, and 1.2 s in the full run. The limit is 1 s. Sometimes it takes up to 4.9 s, also in a library with only F1 23 | The new list query was slower, and is corrected (C15). With only F1 23 it now takes about 0.85 s, before this feature 0.83 s. The cause of the slow moments isn't known. In `Implementation.md` | 2026-12-31 |
| Q4 | The frame rate with and without the recorder was not measured | Enzo decided to skip it. Known: the recorder uses 0.8 % more of one core (§2.7), and he reported no problem in his drives. Unknown: whether the frame rate drops | 2026-12-31 |
| R1.10 | No real replay was played with the recorder open | Skipped together with Q4. `test_no_drive_in_a_menu_or_a_replay` passes, with a stand-in for the game | 2026-12-31 |
| R1.9 | In one short run, 1 of 21,595 F1 23 packets was missing | A fault of the test: it sent the first packet before the recorder listened. In 6 runs that waited a second, none was missing | corrected |
