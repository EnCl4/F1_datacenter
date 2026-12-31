# Assetto Corsa: Verification

> Status: plan approved 2026-12-31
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
| R1.1, R1.3 | T | `test_ac_recorder.py`: open the stand-in game before and after the recorder; send F1 23 in the same run | Both games recorded, no setting changed | ⬜ | | |
| R1.2 | T | The real recorder window with the stand-in game, 5 starts | "Recording", game, circuit and lap in ≤ 5 s each time | ⬜ | | |
| R1.4 | T | Start the recorder at 200 s of the test drive | The rest is recorded; the window says that it started late | ⬜ | | |
| R1.5 | T | Play the test drive and compare each saved copy with the bytes that the stand-in game wrote | All equal; no copy mixes two moments | ⬜ | | |
| R1.6 | T | Change `race.ini` and `assists.ini` after the start of a drive | The recording holds the files as they were at the start, byte for byte | ⬜ | | |
| R1.7 | I, T | Read the Windows calls in `capture/memory.py`; try to write through its view; compare the settings files before and after | Memory opened for reading only; writing fails; files unchanged | ⬜ | | |
| R1.8 | T | End the stand-in game by force, and the recorder by force, 20 times each at random moments | Every recording can be processed; at most the last 3 s are missing | ⬜ | | |
| R1.9 | T | Both games at the same time for 10 minutes; make the Assetto Corsa reader fail once | Two recordings; the F1 23 one is equal to the packets sent, 0 lost, also after the failure | ⬜ | | |
| R1.10 | T | The status "off" and "replay" for 60 s each | No file | ⬜ | | |
| R1.11 | T | Another version, and no version at all | Saved; the window says that the version isn't known; no values in the library | ⬜ | | |

### 2.2 Drives
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R2.1 | T | `test_ac_drives.py`: change the session, car, circuit and game process, one by one | One new drive for each change | ⬜ | | |
| R2.2, R2.3 | T | The test drive, with its pause and restart | Exactly 2 drives, with 2 and 1 full laps; the pause isn't in the driving time | ⬜ | | |
| R2.4 | T | Close and open the recorder at 20 random moments of the test drive, for 5 to 60 s | One drive each time, unless the restart lay in between | ⬜ | | |
| R2.5 | T | A drive of 60 s | Treated as an F1 23 drive without a full lap | ⬜ | | |
| R2.6 | T | The tests of spec 009 with Assetto Corsa drives: button, question, delete, note | The same results; circuit, type, length and laps in the question equal the library | ⬜ | | |
| R2.7 | T | Process the test drive twice | All tables equal, apart from the time of processing | ⬜ | | |
| R2.8 | T | The test drive with the session number changed to race, hotlap and an unknown one; then add the type to the list | Saved and counted as waiting, no value shown; after the change, the drive appears | ⬜ | | |

### 2.3 Laps
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1 | T | The test drive against §5 of the requirements and the game's `race_out.json` | All 3 lap times and all 9 sectors equal to the millisecond. The values are kept outside the repository | ⬜ | | |
| R3.2 | T | The grid of each lap | One point per metre, from the start line to the track length, always forward. The game's own distance counter equals the speed added up, within 2 m per lap | ⬜ | | |
| R3.2 | T | Signs of steering, g-force and the drawing: 5 corners and 5 braking zones of the test drive | The same signs as F1 23; the circuit isn't mirrored, compared with the game's `map.png` | ⬜ | | |
| R3.3, R3.4, R3.6 | T | The three laps of the test drive, and laps made up by a test | None of the three counts. Reasons: pit, pit, pit; laps 1 and 2 also marked "off track". A clean lap counts | ⬜ | | |
| R3.5 | T | The rule with a made-up race | Lap 1 doesn't count, with its reason | ⬜ | | |
| R3.7 | T | Remove 0.5 s of copies from the test drive | Missing in the charts and counted as loss | ⬜ | | |
| R3.8 | T | Made-up circuits with 2 and 4 sectors | 2 and 4 sectors on the pages | ⬜ | | |

### 2.4 Comparing
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1 | T | Ask for a comparison between games, circuits and layouts | Refused, with the reason | ⬜ | | |
| R4.1 | T | The numbers of all circuits, layouts and cars of the installed game | All different, all above 1,000,000,000 | ⬜ | | |
| R4.2 | T | Two cars on one circuit | Two best laps and two lines of progress | ⬜ | | |
| R4.3 | T | Change each value of R4.3 alone | Each one is named as different | ⬜ | | |
| R4.4, R4.5 | T | With `assists.ini`, without it, and with an empty one | All 8 assists shown; otherwise "assists not known" | ⬜ | | |

### 2.5 Pages
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.8 | T | `check_pages.mjs use` on a library with both games | The game in words on each page; the Month totals equal the sum of both | ⬜ | | |
| R5.2 | T | Libraries with one game and with both | The choice only with both; Home opens with the game of the newest drive | ⬜ | | |
| R5.3 | T | All cars and circuits of the installed game; a missing and a broken file | The names of the game; otherwise its short name | ⬜ | | |
| R5.4 | T | After the drive and Lap with two laps of the test drive. None of its laps counts, so one is marked as counting in a temporary copy | Every part works; the time gap at the line equals the difference of the lap times | ⬜ | | |
| R5.5 | T | Car, against values read directly from the test drive | Equal for tyres, fuel, damage and brakes | ⬜ | | |
| R5.6 | T | The test drive: brake temperature, ERS, DRS and setup | "Not available", or not there; no 0 and no flat line | ⬜ | | |
| R5.7 | T | The Race page with a made-up race | Own place, laps and stops; the sentence about other cars | ⬜ | | |
| R5.9 | T | Close the window after the test drive | Its summary opens | ⬜ | | |
| All | D | Enzo looks at the pages with the test drive | He approves the look | ⬜ | | |

### 2.6 F1 23
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R6.1 | T | Process all real F1 23 drives again on a copy, and compare every table | Only the version and the new, empty columns differ | ⬜ | | |
| R6.1 | T | The answers of the library before and after, with old and new sessions mixed | Equal, apart from the new fields | ⬜ | | |
| R6.2 | T | Send a real drive; compare what arrives at the wheel's port. The tests of specs 004 and 010 | All packets, same bytes and order; the tests pass | ⬜ | | |
| R6.3 | T | The live page while the stand-in game drives | The sentence of design 5.6 | ⬜ | | |

### 2.7 Quality limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1, Q2 | T | The stand-in game for 30 minutes, with F1 23 at the same time and another program writing 1 GB to the disk | ≥ 60 copies per second; ≤ 0.1 % missing; no gap > 0.1 s | ⬜ | | |
| Q3 | T | The size of that recording | ≤ 0.25 GB per hour | ⬜ | | |
| Q4 | T | Processor time of the recorder in that run, against the recorder of today | ≤ 5 % of one core more | ⬜ | | |
| Q5 | T | `check_pages.mjs times` with both games and 1,000 drives | The limits of spec 008 | ⬜ | | |
| Q6 | T | `tests/contract/test_capture_isolation.py` | Pass | ⬜ | | |
| Q7 | I | The test file and `git diff --stat dev` | No names, no real lap time, no file of the game | ⬜ | | |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm test`, `tsc --noEmit`, `npm run build`, `check_pages.mjs views` and `use` | All pass | ⬜ | | |

### 2.8 With Enzo's first normal drives
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1, R1.2, R3.1 | D | A normal practice with the recorder open | Found without a click; the lap times equal the game's | ⬜ | | |
| R1.10, R2.1 to R2.4 | D | What happens anyway: menus, a replay, a restart, another session | The drives in the library are the ones he drove | ⬜ | | |
| R3.3 | A | Laps marked "off track", on more circuits | He agrees with the marks | ⬜ | | |
| R4.4, R4.5 | A | The assists of the menu against `assists.ini` | Equal; stability control explained | ⬜ | | |
| Q1, Q2 | A | The recordings of drives, together at least 30 minutes | As in §2.7 | ⬜ | | |
| Q4 | T | Frame rate in the same replay, 3 times with and 3 times without the recorder | ≤ 1 % lower | ⬜ | | |

A race, a qualifying, a hotlap, a time attack and an online session each need their own check when the first recording exists (R2.8). That is a later step and doesn't hold up this feature. It includes R3.5 and R5.7 on a real race.

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
