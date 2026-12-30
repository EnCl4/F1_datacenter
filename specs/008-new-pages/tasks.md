# New Pages: Tasks

> Status: approved 2026-12-27, finished 2026-12-28
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Zones | Opus | high | none | Decides how laps are compared; checked on real laps |
| T2 Race | Opus | medium | none | Checked against real races |
| T3 Setup per lap | Opus | medium | none | Changes how recordings are processed |
| T4 Routes and conditions | Opus | medium | T1, T2, T3 | Changes what makes laps comparable |
| T5 Summary after a drive | Sonnet | high | none | Processes and their order |
| T6 Shell of the pages | Sonnet | high | none | Many small parts with a clear interface |
| T7 Chart and map | Opus | high | none | Everything on the pages builds on them |
| T8 Check tool | Sonnet | high | none; finished after T14 | Drives a browser from outside |
| T9 Home and Month | Sonnet | medium | T4, T6, T7 | Look and texts are in the prototype |
| T10 After the drive | Sonnet | medium | T4, T6, T7 | The same |
| T11 Lap | Opus | high | T4, T6, T7 | The most behaviour, and the comparison itself |
| T12 Replay | Opus | medium | T7 | Speed limit of 50 pictures per second |
| T13 Car | Sonnet | high | T4, T6, T7 | Three views with tables |
| T14 Race | Sonnet | medium | T4, T6, T7 | Look and texts are in the prototype |
| T15 Switch to the new pages | main session | n/a | T5, T8 to T14 | Removes the old pages |
| T16 Checks | main session | n/a | all | Reviews the evidence |

Tasks that don't share files run at the same time, each in its own copy of the code. The main session joins them, reviews every change and runs all tests on the result.

| Round | At the same time |
|---|---|
| 1 | T1, T2, T3, T5 |
| 2 | T4, T6, T7, T8 |
| 3 | T9, T10, T11, T12 |
| 4 | T13, T14 |
| 5 | T15, then T16 |

**Rules for every task**
- Tests first. Write only to temporary folders and copies, never to `C:\F1Data`.
- Don't touch `src/f1dc/capture/` or `src/f1dc/live/` (Q6), and add no package (D14).
- Put no real lap data, driver names or screenshots in the repo. Test data is made by the test, or comes from the recordings already in `tests/fixtures/`.
- The page works out no number about driving (D1). A missing number is a missing field in design 4: stop and ask.
- Until T15, the new pages start from `frontend/new.html` and `src/new.tsx`, with `src/NewApp.tsx` as the shell. The old pages keep working.
- Every page works at 900 px and wider, has no empty chart, asks nothing from the internet, and is shown in ≤ 1 s (R1.5, R1.6, Q1, Q5).
- If the design doesn't answer something, stop and ask.

## Step 1: the numbers
### [x] T1. Zones
- **Do:** read all laps of a drive at once; find the zones; results per lap and per drive; the sentences
- **Files:** `analysis/zones.py`, `store/catalog.py` (reading all laps, `car_type_name`); test `tests/unit/test_zones.py`
- **Read:** design D1 to D4, 4.1, 4.5 (names of car types), 6
- **Done when:** the tests pass, and on a copy of the library all laps of the 71-lap race take ≤ 0.2 s and no sentence goes against its numbers
- **Req:** R4.4, R4.5, R6.1 to R6.5

### [x] T2. Race
- **Do:** positions, gaps, pace, tyre and weather runs, events in words
- **Files:** `analysis/race.py`; test `tests/unit/test_race.py`
- **Read:** design D6, 4.2
- **Done when:** the tests pass, and in all real races your position is the game's own on every lap
- **Req:** R10.1

### [x] T3. Setup per lap
- **Do:** count the setups of each lap, store the most frequent one, and change the ingest version
- **Files:** `ingest/sessionizer.py`, `ingest/pipeline.py`, `ingest/__init__.py`, `store/schema.py`, `store/layout.py`; test `tests/integration/test_setup.py`
- **Read:** design D5, D7, 4.4
- **Done when:** the tests pass, the copy of the library has the one known change and no other, and all other files of the sessions are equal to before
- **Req:** R8.6

### [x] T4. Routes and conditions
- **Do:** circuits, setups, the four new routes, the new fields, and the two new conditions
- **Files:** `analysis/library.py`, `analysis/compare.py`, `api/routes/pages.py`, `api/routes/sessions.py`, `api/main.py` (register the routes); tests `tests/contract/test_api_pages.py`, `tests/unit/test_compare.py`
- **Read:** design 4.1 to 4.5, 6
- **Done when:** the tests pass, and `check_fast_start.py same` shows only the new fields
- **Req:** R3.3, R5.11, R8.7, R11.1, R11.2

### [x] Review, all tests, commit message (03bbb2c, for T1 to T4)
**Gate:** Enzo approves the commit

## Step 2: the summary after a drive
### [x] T5. Summary after a drive
- **Do:** `open --after-drive`, opening the summary once, and starting the library when the recorder window closes
- **Files:** `launcher/app.py`, `cli/main.py`, `api/processing.py`, `api/main.py` (`serve`); test `tests/integration/test_after_drive.py`
- **Read:** design D8, D9, 5.1, 6
- **Done when:** the tests for R4.6, R4.7 and R4.8 pass, and the tests of `007` still pass
- **Req:** R4.6 to R4.8, Q7

### [x] Review, all tests, commit message (9dc26ae, with step 5)
**Gate:** Enzo approves the commit. It is made together with step 5 or later, because the summary's address needs the new pages

## Step 3: the base of the pages
### [x] T6. Shell
- **Do:** navigation, address, colours and mode, formats, calls, recording status, processing line, choosing and deleting a drive, conditions
- **Files:** `frontend/new.html`, `src/new.tsx`, `NewApp.tsx`, `address.ts`, `format.ts`, `drives.ts` (marks and lines worked out from the list), `calls.ts` (types and calls of design 4), `theme.css`, `theme.ts`, `parts/`; tests in `frontend/tests/`: `address.test.ts`, `format.test.ts`, `drives.test.ts`; `package.json` (`npm test`)
- **Read:** design D10, D13 to D16, 3, 4, 5.2, 5.6, 5.7
- **Done when:** `npm test` and `tsc` pass, and every kind of drive can be chosen and deleted on a copy of the library
- **Req:** R1.1 to R1.3, R1.8, R2.1 to R2.7, R11.1 to R11.3, R12.1 to R12.6

### [x] T7. Chart and map
- **Do:** the pointer shared by all, the scales, the chart and the map, with selecting, fading and unrolling
- **Files:** `src/draw/cursor.ts`, `scale.ts`, `geometry.ts`, `Chart.tsx`, `Map.tsx`; tests in `frontend/tests/`: `scale.test.ts`, `geometry.test.ts`
- **Read:** design D11, D12, 5.3, 5.4, 5.7
- **Done when:** the tests pass, and on a test page with a 5,400 m lap, moving the pointer keeps 50 pictures per second
- **Req:** R1.4, R1.7, R5.3, R5.6, R5.9, R5.10, Q2, Q4

### [x] T8. Check tool
- **Do:** the 5 commands of `verification.md` section 1
- **Files:** `tools/check_pages.mjs`
- **Read:** `verification.md`; design 4.6, 5.6
- **Done when:** in round 2, `views` works on the shell, and finds a mistake put in on purpose for each kind of failure. After T14, `use` covers every action named in `verification.md`
- **Req:** all rows with one of its commands

### [x] Review, all tests, commit message (820b03a, steps 3 and 4 together)
**Gate:** Enzo approves the commit

## Step 4: the pages
Each page follows `prototype.html`, with what design 5.6 adds.

### [x] T9. Home and Month
- **Files:** `src/pages/Home.tsx`, `Month.tsx`
- **Read:** design 4.1, 4.3, 5.2, 5.6, 5.8
- **Done when:** both show the values of the server for the whole copy of the library
- **Req:** R3.1 to R3.5, R9.1 to R9.3

### [x] T10. After the drive
- **Files:** `src/pages/AfterDrive.tsx`
- **Read:** design 4.1, 5.6, 5.8, 6
- **Done when:** a race, a time trial, a drive with fewer than 3 laps and one without a counting lap are right
- **Req:** R4.1 to R4.5, R10.1

### [x] T11. Lap
- **Files:** `src/pages/Lap.tsx`, `src/pages/lap/`
- **Read:** design D4, 4.1, 4.5, 4.6, 5.3 to 5.6, 5.8, 6
- **Done when:** the whole lap and the zones work compared, alone, with a part selected, and against another drive
- **Req:** R5.1 to R5.11, R6.2 to R6.5, R10.1, R11.1, R11.2

### [x] T12. Replay
- **Files:** `src/draw/Replay.tsx`
- **Read:** design D12, 5.5
- **Done when:** it keeps 50 pictures per second on a 5,800 m lap, compared and alone
- **Req:** R7.1 to R7.4, Q3

### [x] T13. Car
- **Files:** `src/pages/Car.tsx`, `src/pages/car/`, `src/parts/CarDrawing.tsx`
- **Read:** design 4.4, 5.6, 5.8, 6
- **Done when:** a race, a time trial with values that never change, and the drive with two setups are right
- **Req:** R8.1 to R8.5, R8.7, R8.8, R10.1

### [x] T14. Race
- **Files:** `src/pages/Race.tsx`
- **Read:** design 4.2, 5.6, 6
- **Done when:** a finished race, one recorded only in part, and a time trial are right
- **Req:** R10.1

### [x] Review, all tests, commit message (820b03a, steps 3 and 4 together)
**Gate:** Enzo sees the pages with his own drives, then approves the commit

## Step 5: the switch
### [x] T15. Switch to the new pages
- **Do:** make the new shell `App.tsx` and `calls.ts` the new `api.ts`; remove `new.html`, `new.tsx`, the old pages, `charts/`, `styles.css` and `uplot`; the title and icon; the new name in the recorder window and the desktop shortcuts' texts
- **Done when:** nothing from the old pages is left, `npm run build` passes, and every row of R10.1 is reachable
- **Req:** R1.1, R10.1

### [x] Review, build, commit message (9dc26ae)
**Gate:** Enzo approves the commit, together with step 2

## Last step: verification
### [x] T16. Run every check left in `verification.md` and fill in results and evidence
- Enzo does three: a real drive with the summary at the end, the direction of the Interlagos map, and the look of every page
- Then update `CHANGELOG.md`, `specs/README.md`, `Implementation.md` (remove #2, change #4), `README.md`, `CLAUDE.md` if a rule changed, and the vault notes

**Gate:** all rows ✅ or ⚠️, then "Ready to merge"
