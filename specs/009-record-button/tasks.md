# Record Button: Tasks

> Status: approved 2026-12-28
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Drives of a window | Opus | medium | none | Reads real recordings, checked against real captures |
| T2 Leaving drives out | Opus | medium | none | Changes when recordings are processed |
| T3 Notes: file, routes, Month page | Sonnet | high | none | Clear format, follows pages that exist |
| T4 Recorder window and question | Sonnet | high | none (uses the output of T1 and T5 as written in the design) | Clear behaviour, many small cases |
| T5 Deleting | Opus | high | T1, T3 | Removes data that can't be recovered |
| T6 Join and check | main session | n/a | all | Reviews every change and the evidence |

| Round | At the same time |
|---|---|
| 1 | T1, T2, T3, T4 |
| 2 | T5 |
| 3 | T6 |

**Rules for every task**
- Tests first. Write only to temporary folders and copies, never to `C:\F1Data`.
- Don't touch `src/f1dc/capture/` or `src/f1dc/live/` (Q1), and add no package (Q5).
- Put no real lap data, driver names or screenshots in the repo.
- In doubt, a drive is kept. If the design doesn't answer something, stop and ask.
- Each task works in its own copy of the code. The main session joins them.

## Step 1: the parts
### [x] T1. Drives of a window (`096ac1e`)
- **Do:** find the drives recorded since a moment, and read their circuit, type, length and laps from the end of the recordings; the command `f1dc window list`
- **Files:** `ingest/recorded.py`, `cli/main.py`; test `tests/unit/test_recorded.py`
- **Read:** design D3, 4.2, 6
- **Done when:** the tests pass, and laps, length, circuit and type are right for every real recording
- **Req:** R2.4, R3.2, R3.8

### [x] T2. Leaving drives out (`096ac1e`)
- **Do:** `window.json`; processing leaves out the drives of design 5.4; the first run waits while the state is `choosing`
- **Files:** `store/window.py`, `ingest/pipeline.py`, `api/processing.py`; test `tests/integration/test_window_state.py`
- **Read:** design D4, D5, 4.1, 5.4
- **Done when:** the tests pass, and those of `007` and `008` still pass
- **Req:** R4.1, R5.1 to R5.4

### [x] T3. Notes (`096ac1e`)
- **Do:** read, add and remove notes; the two routes; the Month page; the line at the top while the state is `choosing`; the text of the delete window
- **Files:** `store/notes.py`, `api/routes/car.py`, `frontend/src/api.ts`, `drives.ts`, `pages/Month.tsx`, `pages/month/Notes.tsx`, `parts/RecordingStatus.tsx`, `parts/DeleteDrive.tsx`; tests `tests/unit/test_notes.py`, `tests/contract/test_api_notes.py`, `frontend/tests/month.test.ts`; new checks in `tools/pages/`
- **Read:** design D8, 4.4, 4.5, 5.4, 5.5
- **Done when:** the tests pass, and the page works with 0, 1 and 1,000 notes
- **Req:** R7.2, R7.4 to R7.11, Q6

### [x] T4. Recorder window and question (`096ac1e`)
- **Do:** the button, the marks, the texts, the steps of closing, and the question
- **Files:** `launcher/app.py`, `launcher/marks.py`, `launcher/question.py`; tests `tests/unit/test_marks.py`, `tests/integration/test_record_button.py`
- **Read:** design D1, D2, D6, 4.1 to 4.3, 5.1 to 5.3, 6
- **Done when:** the tests pass with a stand-in for `f1dc window`, and those of the recorder window of `008` still pass
- **Req:** R1.1 to R1.7, R2.1 to R2.4, R3.1 to R3.10, R6.1, R6.2

## Step 2: deleting
### [x] T5. Deleting (`096ac1e`)
- **Do:** one common way to delete a drive, for the question, the library and the command, with its note; the command `f1dc window delete`
- **Files:** `store/delete.py`, `cli/main.py`; tests `tests/integration/test_window_delete.py`, `test_delete_session.py`
- **Read:** design D7, D9, D10, 4.3, 4.4, 6
- **Done when:** the tests pass, each step was made to fail once, and nothing was ever half deleted
- **Req:** R2.5, R3.6, R4.2 to R4.4, R7.1, R7.3, Q3

### [x] Join, review, all tests, commit message (`096ac1e`)
**Gate:** Enzo sees the window and the question with pictures, then approves the commit

## Last step: verification
### [x] T6. Run every check of `verification.md` and fill in results and evidence
- Enzo does one: two real drives, keeping one and deleting the other
- Then update `CHANGELOG.md`, `specs/README.md`, `Implementation.md` (remove #17), `README.md` and the vault notes

**Gate:** all rows ✅ or ⚠️, then "Ready to merge"
