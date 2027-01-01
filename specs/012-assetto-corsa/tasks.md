# Assetto Corsa: Tasks

> Status: approved 2026-12-31
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Vault proposal | main session | n/a | none | Structure; Enzo approves it before code |
| T2 Parsers, test drive and stand-in game | Opus | medium | T1 | Checked against real recorded bytes |
| T3 Library: columns, names, comparing | Opus | medium | T1 | Decides which laps may be compared |
| T4 Memory reader | Opus | high | T2 | What it loses is lost for good |
| T5 Builder: laps, grid, waiting drives | Opus | high | T2, T3 | Core rules for laps, checked against the test drive |
| T6 Window, question and live message | Sonnet | high | T4, T5 | Clear behaviour, many small cases |
| T7 Pages | Sonnet | high | T5 | Follows pages that exist |
| T8 Join and check | main session | n/a | all | Reviews every change and the evidence |

| Round | At the same time |
|---|---|
| 1 | T1 |
| 2 | T2, T3 |
| 3 | T4, T5 |
| 4 | T6, T7 |
| 5 | T8 |

**Rules for every task**
- Tests first. Write only to temporary folders and copies, never to `C:\F1Data` or the game's folders.
- The receive loop and the writer of F1 23 don't change. `src/rdc/capture/` uses only the standard library.
- Put no real lap data, driver names, game files or screenshots in the repository.
- Before a test with a real recorder, check that Enzo's recorder is closed. Use free ports.
- A value that wasn't measured isn't guessed. If the design doesn't answer something, stop and ask.
- Each task works in its own copy of the code. The main session joins them.

## Step 1: the vault
### [x] T1. Vault proposal (vault `6b7cb56`)
- **Do:** the proposal of design §8, with the changed notes marked
- **Files:** the vault only, on the branch `proposal/012-assetto-corsa`
- **Read:** design §1, §8
- **Done when:** `vault.py check` says "no problems"
- **Req:** none (project rule)

**Gate:** Enzo approves the branch, then the proposal, and merges it

## Step 2: the parts
### [x] T2. Parsers, test drive and stand-in game (`c503d14`)
- **Do:** the parsers for the three areas and the settings files; turn the saved test drive into a recording with the records of design §4.2; the small anonymous test file; the stand-in game
- **Files:** `src/rdc/wire/ac/`, `tools/make_ac_fixture.py`, `tests/ac_game.py`, `tests/fixtures/`, `tests/unit/test_codecs_ac.py`, `tests/contract/test_wire_sizes.py`
- **Read:** design §4.1, §4.2, §7 (III)
- **Done when:** the sizes are 592, 304 and 684 bytes, and the parsed test drive gives the times and values of requirements §5
- **Req:** R1.5, R1.11, R4.5, Q7

### [x] T3. Library (`c503d14`)
- **Do:** the new columns, joined by name; the numbers and names of circuits and cars; the context of a comparison; best laps for each car; the game in each answer
- **Files:** `store/schema.py`, `store/catalog.py`, `store/notes.py`, `models.py`, `ingest/ac/names.py`, `analysis/`, `api/routes/`; their tests
- **Read:** design D10, D11, §4.4 to §4.6, §5.4
- **Done when:** the tests pass, and the answers for real F1 23 drives equal those of `dev`, apart from the new fields
- **Req:** R4.1 to R4.4, R5.3, R6.1

### [x] T4. Memory reader (`c503d14`)
- **Do:** find the game, read, decide on a new drive, write; start and stop it in the recorder; the status
- **Files:** `capture/memory.py`, `capture/recorder.py` (start, stop and `snapshot()` only), `capture/status.py`; `tests/integration/test_ac_recorder.py`, `tests/unit/test_ac_drives.py`
- **Read:** design D1 to D8, §4.1 to §4.3, §5.1, §6, §7 (I, II)
- **Done when:** the checks of verification §2.1 without the window, R2.1 to R2.4, Q1 to Q3 and Q6 pass with the stand-in game
- **Req:** R1.1, R1.3 to R1.11, R2.1 to R2.4, Q1 to Q4, Q6

### [x] T5. Builder (`c503d14`)
- **Do:** laps, sectors, reasons, grid, tables for the car, assists; choose the builder by the format; let unmeasured types wait
- **Files:** `ingest/ac/`, `ingest/pipeline.py`, `ingest/validity.py`, `ingest/__init__.py`; `tests/integration/test_ac_ingest.py`
- **Read:** design D9, D12, D14, §5.2 to §5.5, §6
- **Done when:** the checks of verification §2.3, R2.5, R2.7, R2.8 and R6.1 pass with the test drive
- **Req:** R2.5, R2.7, R2.8, R3.1 to R3.8, R4.4, R4.5, R5.5, R6.1

### [x] Join, review, all tests, commit message
**Gate:** Enzo approves the commit

## Step 3: what the driver sees
### [x] T6. Window, question and live message (`9045328`)
- **Do:** game, circuit and lap in the window; the messages for "started late" and an unknown version; the question and the note for these drives; the sentence on the live page
- **Files:** `launcher/app.py`, `launcher/question.py`, `ingest/recorded.py`, `live/hub.py`, `frontend/src/live/`; tests of spec 009 for both games
- **Read:** design D13, §5.1, §5.5, §5.6, §6
- **Done when:** R1.2, R2.6, R5.9 and R6.3 pass, and the tests of specs 009 and 010 still pass
- **Req:** R1.2, R1.4, R1.11, R2.6, R5.9, R6.2, R6.3

### [x] T7. Pages (`9045328`)
- **Do:** the choice of game, the game on each page, any number of sectors, "not available", the waiting drives, the tyres with three surface values
- **Files:** `frontend/src/` without `live/`, `frontend/tests/`, `tools/pages/`
- **Read:** design §4.5, §4.6, §5.4 to §5.6
- **Done when:** the checks of verification §2.5 and Q5 pass, and the F1 23 pages look the same as before, apart from the game's name
- **Req:** R3.6 to R3.8, R4.3, R4.4, R5.1, R5.2, R5.4 to R5.8, Q5

### [x] Join, review, all tests, commit message
**Gate:** Enzo sees the pages with the test drive, then approves the commit

## Last step: verification
### [x] T8. Run every check of verification §2.1 to §2.7 and fill in results and evidence
- Then update `CHANGELOG.md`, `specs/README.md`, `README.md`, `Implementation.md` (with the open checks of §2.8) and the vault notes

**Gate:** all rows of §2.1 to §2.7 ✅ or ⚠️, then "Ready to merge" into `dev`

### [x] T9. The checks of verification §2.8, with Enzo's first normal drives
**Gate:** all rows ✅ or ⚠️. Then the feature is closed and may go to `main`
