# Assetto Corsa, Races and Live: Tasks

> Status: approved 2027-01-01
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Race rules and builder | Opus | high | none | Decides laps; checked against real recordings |
| T2 Race page and Lap page | Sonnet | medium | T1 | Small changes to pages that exist |
| T3 Vault proposal | main session | n/a | none | Structure; approved before the code of step B |
| T4 Pass on, and choice of the game | Opus | high | T3 | Touches the recorder; F1 23 must stay the same |
| T5 Engine, reference lap and wheel frames | Opus | high | T1, T3 | Decides the difference between laps |
| T6 Page: state, messages, map | Opus | medium | T4, T5 | Joins the drive so far with live data |
| T7 Page: both views | Sonnet | high | T6 | Many parts, with a clear picture |
| T8 Coach: numbers | Opus | high | T5, T6 | Compares laps |
| T9 Coach: page | Sonnet | medium | T7, T8 | Fixed rules for what shows when |
| T10 Trial add-on | Opus | high | T4 | Unknown ground inside the game |
| T11 Recorder, places and gaps | Opus | high | T10, trial approved | Raw data and calculation |
| T12 Install and window | Sonnet | high | T10, trial approved | Writes into the game's folder; many cases |
| T13 Other cars on page and in library | Sonnet | high | T11 | Uses tables and parts of F1 23 |
| T14 Join and check | main session | n/a | all | Reviews every change and the evidence |

| Round | At the same time |
|---|---|
| 1 | T1 · T3 |
| 2 | T2 |
| 3 | T4, T5 |
| 4 | T6, then T7 |
| 5 | T8, then T9 |
| 6 | T10, then the trial race |
| 7 | T11, T12, then T13 |

**Rules for every task**
- Tests first. Write only to temporary folders and copies, never to `C:\F1Data` or the game's folder.
- `src/rdc/capture/` uses only the standard library. The receive loop of F1 23 doesn't change.
- Put no real lap data, driver names, files of the game or screenshots in the repository.
- Before a test with a real recorder, check that Enzo's recorder is closed. Use free ports.
- A value that wasn't measured isn't guessed. If the design doesn't answer something, stop and ask.
- At the same time, each task works in its own copy of the code. The main session joins them.

## Step A: races in the library
### [x] T1. Race rules and builder
- **Do:** the rules of design §5.1, the two columns, the version of processing for each game
- **Files:** `ingest/ac/drive.py`, `builder.py`, `sessions.py`; `ingest/pipeline.py`, `ingest/__init__.py`, `store/schema.py`, `store/catalog.py`, `analysis/library.py`, `models.py`; their tests
- **Read:** design D5, D6, §4.5, §5.1, §10
- **Done when:** R1.1 to R1.10 of verification §2.1 pass, and no F1 23 drive is processed again
- **Req:** R1.1 to R1.10

### [x] T2. Race page and Lap page
- **Do:** start, finish, stops and "wasn't finished" on the Race page; the sentence instead of empty charts
- **Files:** `frontend/src/pages/Race.tsx`, `pages/race/`, the Lap page; their tests
- **Read:** design §3 step A, §4.5, §5.1
- **Done when:** the pages show R1.3 to R1.8 of the race, and R7.1 passes
- **Req:** R1.3 to R1.8, R7.1

- In the same commit: the date of 0.3.0 in `CHANGELOG.md` becomes 2027-01-01

### [x] Join, review, all tests, commit message
**Gate:** Enzo sees his race in the library, then approves the commit

## Step B: wheel and live page
### [x] T3. Vault proposal (vault `09077da`)
- **Do:** the second proposal, design §9
- **Files:** the vault only, on a branch of its own
- **Read:** design §1, §4, §9
- **Done when:** `vault.py check` says "no problems"
- **Req:** none (project rule)

**Gate:** Enzo approves the new branch, then the proposal, before any code of step B

### [x] T4. Pass on, and choice of the game
- **Do:** forward each record; `GameSwitch`; order of the frames; larger buffers
- **Files:** `capture/memory.py`, `capture/recorder.py` (only what §5.2 names), `live/switch.py`, `live/service.py`, `live/replay.py`; their tests
- **Read:** design D2 to D4, §4.1, §4.2, §5.2, §5.3; `wheel-interface.md` §6
- **Done when:** R2.1, R2.9 to R2.12, R6.1, Q3, Q6 and Q7 pass, with a made-up engine
- **Req:** R2.1, R2.9 to R2.12, R6.1, Q1, Q3, Q6, Q7

### [x] T5. Engine, reference lap and wheel frames
- **Do:** `AcEngine`, the best earlier lap, the new fields of the frames, the protocol page
- **Files:** `live/ac/engine.py`, `live/ac/reference.py`, `live/frames.py`, `live/engine.py` (only `game` and `driving`), `live/protocol_doc.py`, the protocol pages; their tests
- **Read:** design D1, §4.2, §5.4; `wheel-interface.md`
- **Done when:** R2.2 to R2.8, R2.13, R2.14, R3.5, R3.6, R3.9 and R6.1 pass, without the real wheel
- **Req:** R2.2 to R2.8, R2.13, R2.14, R3.4 to R3.6, R3.9, R6.1

### [x] T6. Page: state, messages, map
- **Do:** `AcShown`, the drive so far, the messages, map and corner names
- **Files:** `live/ac/drive.py`, `live/ac/messages.py`, `live/hub.py`, `games/ac_files.py`; their tests
- **Read:** design D7 to D10, §4.3, §5.3 to §5.5
- **Done when:** R3.8 to R3.10, R6.2, Q2 and Q4 pass
- **Req:** R3.1, R3.2, R3.7 to R3.10, R6.2, Q2, Q4

### [x] T7. Page: both views
- **Do:** "Everything" and "While driving" with the parts of step B, and the warnings 1 to 3
- **Files:** `frontend/src/live/`, `frontend/src/pages/live/ac/`, `pages/Live.tsx`; `tools/check_pages.mjs`; their tests
- **Read:** design D11, §4.3, §5.5; the two pictures of 2027-01-01
- **Done when:** R3.1 to R3.4, R3.7, R3.11 and R3.12 pass, and the F1 page looks as before
- **Req:** R3.1 to R3.4, R3.7, R3.11, R3.12

### [x] Join, review, all tests, commit message
**Gate:** Enzo sees both views, then approves the commit. Then one drive with the real wheel: the rows (E) of verification §2.2 and §2.3

## Step B2: the coach
### [ ] T8. Coach: numbers
- **Do:** `compare_zones`, corners, pace, tyres against the best laps
- **Files:** `analysis/zones.py`, `store/catalog.py` (the shared function for channels), `live/ac/coach.py`, `live/ac/messages.py`; their tests
- **Read:** design D7, §4.4, §5.6
- **Done when:** R8.1 to R8.3, R8.5 to R8.8 and R8.11 pass, and the Lap page gives the same answers as before
- **Req:** R8.1 to R8.3, R8.5 to R8.11

### [ ] T9. Coach: page
- **Do:** the coach in both views, the lost corners on the map, warning 4
- **Files:** `frontend/src/pages/live/ac/`, `frontend/src/live/`; their tests
- **Read:** design §5.5, §5.6
- **Done when:** R8.4, R8.9 and R8.10 pass
- **Req:** R8.1 to R8.7, R8.9 to R8.11

### [ ] Join, review, all tests, commit message
**Gate:** Enzo sees the coach with a recorded drive, then approves the commit. Then 5 laps with it: the rows (E) of verification §2.4

## Step C: the other cars
### [ ] T10. Trial add-on
- **Do:** an add-on that fills the memory of design §4.6 and measures its own time; a small program that saves what it shows. Enzo copies the folder into the game himself, or asks for it
- **Files:** `games/ac_addon/rdc_cars/`, `tools/`; a test with a made-up `ac` module
- **Read:** design D12, §4.6, §5.7
- **Done when:** it runs with the made-up game, 20 cars, and the program saves every value
- **Req:** R5.5, Q5, and the trial for R4 and R5

**Gate:** Enzo drives the trial race. The answers go into requirements and design, and he approves them again before T11

### [ ] T11. Recorder, places and gaps
- **Do:** read and save the add-on's memory; the parser; places and gaps; values for the wheel
- **Files:** `capture/memory.py`, `capture/status.py`, `wire/ac/cars.py`, `wire/header.py`, `ingest/ac/cars.py`, `live/ac/`; `tools/make_ac_fixture.py`, `tests/ac_game.py`; their tests
- **Read:** design D12, D13, §4.6, §5.7
- **Done when:** R4.1 to R4.3, R4.5 to R4.7, R4.9, R4.10 and Q3 pass with the trial race
- **Req:** R4.1 to R4.3, R4.5 to R4.7, R4.9, R4.10, Q3

### [ ] T12. Install and window
- **Do:** install, remove, state, other version; the button and the line in the window
- **Files:** `games/ac_addon/install.py`, `cli/main.py`, `launcher/app.py`; their tests
- **Read:** design D14, §5.7
- **Done when:** R5.1, R5.2 and R5.6 pass in a copy of the game's folder
- **Req:** R5.1 to R5.4, R5.6

### [ ] T13. Other cars on page and in library
- **Do:** the tables of the other cars, the full Race page, the cars on the live page and map
- **Files:** `ingest/ac/builder.py`, `analysis/race.py`, `frontend/src/pages/Race.tsx`, `pages/live/ac/`; their tests
- **Read:** design §4.3, §5.5, §5.7
- **Done when:** R4.4, R4.5 and R4.8 pass, and the Race page of F1 23 gives the same answers
- **Req:** R3.11, R4.1, R4.4, R4.5, R4.8

### [ ] Join, review, all tests, commit message
**Gate:** Enzo sees the trial race with all cars, then approves the commit

## Last step: verification
### [ ] T14. Run every check left in `verification.md` and fill in results and evidence
- **Req:** all, and Q8 for every file of the branch
- Then update `CHANGELOG.md`, `README.md`, `specs/README.md`, `Implementation.md` and the vault notes

**Gate:** all rows ✅ or ⚠️, then "Ready to merge" into `dev`
