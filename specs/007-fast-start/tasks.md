# Fast Start: Tasks

> Status: approved 2026-12-27
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Check tool | Sonnet | medium | none | Scripts with exact commands |
| T2 Safe writing | Opus | high | none | Handles the original recordings; a mistake can lose data |
| T3 Fast reading | Opus | medium | T2 | Changes how compared laps are read; checked on real data |
| T4 Port and start | Sonnet | high | none | Clear interface, order of steps matters |
| T5 Ingest as a child | Sonnet | high | T2 | Clear interface, processes |
| T6 Processing in the app | Sonnet | high | T4, T5 | Threads and processes |
| T7 Page | Sonnet | medium | none; checked after T6 | Small change with exact texts |
| T8 Checks | main session | n/a | all | Reviews the evidence |

Tasks that don't share files run at the same time (Enzo, 2026-12-27). Each works in its own copy of the code, and the main session joins the changes, reviews them and runs all tests on the result. The commits stay one per step.

| Round | At the same time |
|---|---|
| 1 | T1, T2, T4, T7 (T7 is checked in the browser after T6) |
| 2 | T3, T5 |
| 3 | T6 |
| 4 | T8 |

**Rules for every task:** tests first. Use only temporary folders and copies; never write to `C:\F1Data`. Don't touch `src/f1dc/capture/`, `src/f1dc/launcher/` or `src/f1dc/live/` (R4.4), and add no dependency (Q1). If the design doesn't answer something, stop and ask.

## Step 1: safe writing and fast reading
### [x] T1. Check tool  (`666e3cc`)
- **Do:** `tools/check_fast_start.py` with the 5 commands of `verification.md` section 1. Then run `save`, `start` and `answers` on today's code, and keep the output outside the repo
- **Files:** `tools/check_fast_start.py`
- **Read:** `verification.md` section 1; design 4.5, 5.1
- **Done when:** on today's code, `save` followed by `same` gives 0 differences, and `start` and `answers` give values close to the "today" table in `requirements.md`
- **Req:** R1.1, R1.2, R3.1, R3.2, R4.1, R4.2

### [x] T2. Safe writing  (`666e3cc`)
- **Do:** the lock held by the system, the `.old` folder, `recover`, the `.zst.part` file, and finishing an interrupted compression
- **Files:** `store/lock.py`, `store/layout.py`, `store/delete.py`, `ingest/pipeline.py`, `ingest/compress.py`; tests in `tests/unit/test_write_lock.py`, `tests/integration/test_interrupted_ingest.py`, and `test_delete_session.py`, where the test about an old lock changes to "a lock file without a holder doesn't block"
- **Read:** design 4.6, 4.7, 5.3, 5.4
- **Done when:** the tests for R4.3 pass (5 moments, plus deleting afterwards), and all existing tests pass
- **Req:** R4.2, R4.3

### [x] T3. Fast reading  (`666e3cc`)
- **Do:** read one session from its own files, read several through `readable_session_dirs`, and repeat when a file disappears
- **Files:** `store/catalog.py`, `analysis/compare.py`, `analysis/car.py`, `_scan_session_dirs` and `session_glob` in `store/layout.py`; test in `tests/integration/test_read_while_replaced.py`
- **Read:** design 4.7 to 4.9, D9
- **Done when:** `check_fast_start.py same` gives 0 differences, `answers` is inside the limits of R3.1 and R3.2, and the reading test for R2.1 passes
- **Req:** R2.1, R3.1, R3.2, R4.1

### [x] Review, all tests, commit message
**Gate:** Enzo approves the commit

## Step 2: open first, process later
### [x] T4. Port and start  (`02a8535`)
- **Do:** take the port, recognise the running library, open the browser, then load the server. In this task `open` still processes recordings before step 1 of design 5.1, so the app keeps working until T6
- **Files:** `cli/port.py`, `cli/main.py` (`open` and `serve`), `api/main.py` (`serve`); test in `tests/integration/test_open.py`
- **Read:** design 4.1, 4.2, 5.1
- **Done when:** the tests for R1.3 pass, and a test shows that nothing before step 4 imports FastAPI, DuckDB, pyarrow or uvicorn
- **Req:** R1.2, R1.3

### [x] T5. Ingest as a child  (`666e3cc`, `02a8535`)
- **Do:** `--child`, the events, and ending when `stdin` closes
- **Files:** `cli/main.py` (`ingest`), `ingest/pipeline.py`; test in `tests/integration/test_ingest_child.py`
- **Read:** design 4.3, 5.5, and "Errors and limits"
- **Done when:** the events for 2 good recordings and 1 broken one are exactly those of design 4.3, the child ends ≤ 2 s after its parent is killed, and `ingest` without `--child` prints the same as before
- **Req:** R2.4, R4.3, Q2

### [x] T6. Processing in the app  (`02a8535`)
- **Do:** the `Processing` class, the `processing` field, and `open` without processing first
- **Files:** `api/processing.py`, `api/main.py`, `api/routes/sessions.py`, `cli/main.py` (`open`); tests in `tests/unit/test_processing.py`, `tests/integration/test_open.py`, `tests/contract/test_api_sessions.py`
- **Read:** design 4.2 to 4.5, 5.1, 5.2, and "Errors and limits"
- **Done when:** the tests for R2.1, R2.2, R2.4 and Q2 pass, and `check_fast_start.py start --new` is inside the limits of R1.1 and R1.2
- **Req:** R1.1, R1.2, R2.1, R2.2, R2.4, Q2

### [x] Review, all tests, commit message
**Gate:** Enzo approves the commit

## Step 3: the page
### [x] T7. Page  (`5467b86`)
- **Do:** the line above the list, and loading the list again when `library_revision` changes
- **Files:** `frontend/src/api.ts`, `App.tsx`, `SessionLibrary.tsx`, `styles.css`
- **Read:** design 4.5, 4.10
- **Done when:** `npm run build` passes, and in a real browser the filters and an open delete window stay as they were when a new session appears
- **Req:** R2.2, R2.3

### [x] Review, build, commit message
**Gate:** Enzo approves the commit

## Last step: verification
### [x] T8. Run every check left in `verification.md` and fill in results and evidence
- Enzo does two: open the library once after restarting the PC, and close it while recordings are processed
- Then update `CHANGELOG.md`, `specs/README.md`, `Implementation.md`, `README.md` (opening twice, leaving it open) and the vault notes

**Gate:** all rows ✅ or ⚠️, then "Ready to merge"
