# New Pages: Verification

> Status: plan approved 2026-12-27
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13, Node 22, Edge. Nothing heavy running while times are measured |
| Library | A copy of `C:\F1Data` in a temporary folder. **The real folder is only read** |
| Before | `check_fast_start.py save` on the code of `dev`, before any change |
| Tools | `tools/check_pages.mjs` (new, task T8) and `tools/check_fast_start.py` (from `007`) |

`check_pages.mjs` starts the library on the copy and opens it in an Edge of its own, with an empty profile. It clicks, types and measures as a driver would. It is written for Node, which can already control a browser, so no package is needed. Its screenshots stay outside the repo, because they show real lap data. Each command takes about 1 minute.

| Command | Does |
|---|---|
| `views` | Opens every page with every drive that has a full lap, light and dark, at 900 and 1500 px. Fails on a console error, "NaN", "undefined" or "null" in the text or drawing, sideways scrolling, cut-off text or an empty chart |
| `use` | Goes through the actions named "`use`" in section 2 and checks the result of each |
| `times` | Median of 5 for each page and action, on the race with 71 laps |
| `replay` | Pictures per second during 10 s of replay, in a visible window |
| `look` | Saves one screenshot per page and mode for Enzo |

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.

### Look and choosing a drive
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | `views` | Name, logo and the same 6 links on every page | ⬜ | | |
| R1.2 | T | `use`: open with Windows in light and in dark; change it; reload | Follows Windows, then keeps the choice | ⬜ | | |
| R1.3 | T | `views`: contrast of every text against what is behind it | All ≥ 4.5:1 in both modes | ⬜ | | |
| R1.4 | T | `use`: lost and gained parts of the map and the zone list | Different sign or thickness each time | ⬜ | | |
| R1.5, R1.6 | T | `views` | 0 failures | ⬜ | | |
| R1.6 | T | `use`: a time trial on Race, a drive without a setup on Car, a lap without a trace on Lap | One sentence each, no empty chart | ⬜ | | |
| R1.7 | T | `tests/geometry.test.ts`: points with a known place; then Enzo compares Interlagos with an official map | x to the right, z down, same scale; Enzo agrees | ⬜ | | |
| R1.8 | T | `use`: go through every page with only the keyboard | Every button, link, drive, zone and chart can be reached and used | ⬜ | | |
| R2.1, R2.5 | T | `use`: choose a drive, then visit the 4 pages | The same circuit, type, date and car type on each | ⬜ | | |
| R2.2, R2.3, R2.4 | T | `use`: open the list, use each filter, ask for drives without a full lap | Rows equal those worked out from the session files, newest first | ⬜ | | |
| R2.6 | T | `use`: Earlier and Later | The next drive with a full lap, one click each | ⬜ | | |
| R2.7 | T | `tests/drives.test.ts`, and `use` on the real list | One mark for each circuit, type and car type; the fastest | ⬜ | | |

### Home and After the drive
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1, R3.2 | T | `use`: open the zone from Home | Newest drive with a counting lap; the zone and lap given by `/zones` | ⬜ | | |
| R3.3 | T | Contract test of `/circuits`; `use` on Home | Every driven circuit; the same metres per pixel for all | ⬜ | | |
| R3.4 | T | `tests/drives.test.ts` | Only drives with the same type, assists and car type share a line | ⬜ | | |
| R3.5 | T | `use`: open a drive from a circuit | Its summary opens | ⬜ | | |
| R4.1, R4.2, R4.3 | T | `use` | Values equal `/zones` and the session; "estimate" is written; laps that don't count are hollow | ⬜ | | |
| R4.4 | T | `tests/unit/test_zones.py`: drives made for the test with a known loss and spread | Loss exact to 1 ms, spread to 0.1 m | ⬜ | | |
| R4.4 | T | The same values worked out by a second, slow method on 5 real drives | Equal | ⬜ | | |
| R4.5 | T | `test_zones.py` with 2 full laps; `use` on a real drive with fewer than 3 | The three values are `null`; "too few laps" on the page | ⬜ | | |
| R4.6 | T | `tests/integration/test_after_drive.py`: window closes with the library closed, and with it open | The browser is called once, with the right drive | ⬜ | | |
| R4.6 | T | The 99-minute race as a new recording: time from closing to the browser call | ≤ 60 s. It is longer than the hour the limit asks for | ⬜ | | |
| R4.7 | T | `test_after_drive.py`: a recorder starts before the drive is ready | Browser not called | ⬜ | | |
| R4.8 | T | `test_after_drive.py`: no counting lap | Browser not called; the library ends if it was started for this | ⬜ | | |
| R4.6, R4.7 | D | Enzo drives, closes the recorder window and waits | The summary opens by itself; during the drive nothing appeared over the game | ⬜ | | |

### Lap
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.2 | T | `use` | Total and largest loss equal `/compare` and `/zones`; both laps in 4 charts and on the map | ⬜ | | |
| R5.3 | T | `use`: point at a chart, then at the map | All marks within 5 m of each other | ⬜ | | |
| R5.4, R5.5 | T | `use`: "My best lap", then switch the comparison off | One line per chart, no difference anywhere, braking and full throttle on the map | ⬜ | | |
| R5.6, R5.7, R5.9 | T | `use`: select 48 m, 64 m and 600 m; go back in each way | Nothing at 48 m; else charts, map and zone list hold that part, with the time from the running gap | ⬜ | | |
| R5.8 | T | `use`: choose another lap with a part selected | The part stays | ⬜ | | |
| R5.10 | T | `use`: unroll; compare 10 places with the chart below | Within 3 pixels | ⬜ | | |
| R5.11 | T | `use`: compare with a lap of another drive and car type | Works, and says what differs | ⬜ | | |
| R6.1 | T | `test_zones.py`, and all real laps | One set of zones for each circuit and car type | ⬜ | | |
| R6.2 | T | `test_zones.py`: laps made for the test with known places | Exact to 1 m and 1 km/h | ⬜ | | |
| R6.3 | T | `use`: the same zone on Home, After the drive and Lap | Same text for the same number | ⬜ | | |
| R6.4, R6.5 | T | Every sentence of every real lap checked against its numbers; each rule of design 4.1 in `test_zones.py` | 0 sentences against the numbers; "as good as" only below 0.03 s | ⬜ | | |
| R7.1, R7.3, R7.4 | T | `use`: each speed for 4 s; one lap alone; next zone; repeat | Lap time runs at the chosen speed ± 5 %; one car when alone | ⬜ | | |
| R7.2 | T | `use`: laps 0.1 s, 2 s and 15 s apart | Both cars or the arrow to the other; gap in seconds and metres, "ahead" or "behind" | ⬜ | | |

### Car, Month and Race
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R8.1, R8.2, R8.3, R8.5 | T | `use` on a race and a time trial | Values equal `/car`, `/laps` and `/trace` | ⬜ | | |
| R8.4 | T | `use`: the Bahrain time trial of 19 December, tyre temperature | The sentence instead of a chart | ⬜ | | |
| R8.6 | T | `tests/integration/test_setup.py`; process the whole copy again | A setup for every lap with a time, except laps driven before the recording started | ⬜ | | |
| R8.6 | T | Setups of all real drives | One change: Bahrain, 19 December, from lap 18: front wing 25 to 24, ride heights 35 to 31 and 39 to 35, brake bias 63 to 64. No other | ⬜ | | |
| R8.7 | T | `use`: that drive; compare it with Interlagos | Both setups with their laps, the drives that share them, and every difference | ⬜ | | |
| R8.8 | I | Read every text of the setup view | No sentence links a setup to a time | ⬜ | | |
| R9.1, R9.2 | T | `tests/drives.test.ts`; `use` on 4 months | Totals and marks equal those worked out from the session files | ⬜ | | |
| R9.3 | T | `use`: a day with one drive and a day with several at one circuit | Opens it; else lets the driver choose | ⬜ | | |
| R10.1 (Race) | T | `tests/unit/test_race.py`; positions of all real races against the game's own | Equal, except lap 18 of the Bahrain race of 9 October, where the game's stored value is a moment old; lapped, retired and part-recorded races right | ⬜ | | |
| R10.1 | I | Each row of the table in R10.1, on the page | All reachable | ⬜ | | |

### Fair comparison and deleting
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R11.1, R11.2 | T | `tests/unit/test_compare.py`: one test for each condition, and one with none | Exactly the ones that differ; else "The conditions were the same" | ⬜ | | |
| R11.3 | T | `views`: every best lap on every page | Session type and car type next to it | ⬜ | | |
| R12.1, R12.2 | T | `use`: delete from the list and from After the drive, with a wrong and a right name | Refused, then deleted; the warning is shown | ⬜ | | |
| R12.3, R12.4 | T | `use`: delete the fastest drive of a circuit while it is chosen | Gone from every page in ≤ 1 s; the mark moves; the newest drive is chosen | ⬜ | | |
| R12.5, R12.6 | T | `use` with a recorder status, a shared recording, a running processing and a locked file; `test_delete_session.py` | Nothing deleted and the reason shown; what is left is listed | ⬜ | | |

### Quality limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1 | T | `times`: After the drive, Lap and Car, 71 laps | Each median of 5 ≤ 1 s | ⬜ | | |
| Q2 | T | `times`: select, switch the comparison, change mode | Each median of 5 ≤ 0.2 s | ⬜ | | |
| Q3 | T | `replay` | ≥ 50 pictures per second, on average and in the slowest second | ⬜ | | |
| Q4 | T | `use` with animations reduced | Views change at once | ⬜ | | |
| Q5 | T | `views`: every address the page asks for | Only `127.0.0.1` | ⬜ | | |
| Q6 | I | `git diff --stat dev -- src/f1dc/capture src/f1dc/live`; checksums of the recordings in the copy before and after | Empty; the same | ⬜ | | |
| Q7 | T | `check_fast_start.py start` and `start --new` | List ≤ 2.3 s (median of 6), browser ≤ 0.5 s | ⬜ | | |
| All | T | `check_fast_start.py same` with the file saved before the change | Only the new fields of design 4.5 differ, and `gap` on laps with missing metres | ⬜ | | |
| All | T | `check_fast_start.py rebuild` against the files of `dev` | The other files are equal, except the ingest version, the safety car mark of formation laps, and the 20 race laps with only a suggested stop, which now count | ⬜ | | |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm test`, `npx tsc --noEmit`, `npm run build` | All pass | ⬜ | | |
| All | D | Enzo uses every page with his own drives, in both modes | He approves the look | ⬜ | | |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
