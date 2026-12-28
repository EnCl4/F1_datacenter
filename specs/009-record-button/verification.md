# Record Button: Verification

> Status: verified 2026-12-28
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13, Node 22, Edge. Nothing heavy running while times are measured |
| Library | A copy of `C:\F1Data` in a temporary folder. **The real folder is only read** |
| Drives | Real recordings sent again to a real recorder over UDP, into the temporary folder |
| Recorder window | The real window, driven by a test: it presses the buttons and reads the texts |
| Tools | `pytest`, `tools/check_pages.mjs`, `tools/check_fast_start.py` |

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.

### The button and the marks
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 to R1.3, R1.7 | T | `tests/integration/test_record_button.py` on the real window: open, press with mouse and keyboard | On at the start; text and button change in ≤ 0.5 s; every state has its words | ✅ | `test_record_button.py`: press to changed text 5 ms, at most 17 ms | 2026-12-28 |
| R1.4, R1.5, R2.1, R2.2 | T | `tests/unit/test_marks.py`: every order of driving, pause, menu, new drive, and pressing | The marks of design D2 and 5.1 | ✅ | `test_marks.py` | 2026-12-28 |
| R1.4 | A | Packets per second of all real recordings, in driving, pause and menu | 100 separates driving from the rest in each of them | ✅ | 54 recordings: medians while driving from 272 to 600 per second. Menus ≤ 23, apart from one second in two recordings (128 and 158): the second in which the game loads the drive. In 3 short recordings, 27 to 47 % of the seconds of the drive are below 100; one second above it is enough for a mark | 2026-12-28 |
| R1.6, R2.4 | T | `test_record_button.py`: end the recorder by force while saving is off | Same position and mark; one drive in the question | ✅ | `test_record_button.py`, `test_recorded.py` | 2026-12-28 |
| R2.3, R6.1, R6.2, Q2 | T | Send one recording with saving on and one with it off, pressing the button 20 times | The same packets in both files and to the wheel's port; the same loss | ✅ | Two real drives, 20 presses in the second: all 61,135 packets reach the wheel's port, same bytes and order, 0 lost. The files hold the same, apart from the last block of 1 MB (#19 of `Implementation.md`) | 2026-12-28 |

### The question
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1 | T | Close the window after a 2 GB recording, 5 times | Question shown in ≤ 2 s each time | ✅ | 99-minute race of 2.2 GB, 8 times: 0.42 to 0.58 s | 2026-12-28 |
| R3.2 | T | `f1dc window list` on every real recording, against the library | Circuit, type, start and laps equal; length within 1 s | ✅ | 47 of 47 drives for circuit, type, laps and length. The start was compared after D11 | 2026-12-28 |
| R3.2 | T | A recording cut at the start, one cut in the middle of a packet, and one of a format that isn't known | Laps equal to the library; no error | ✅ | Cut at the start 5 laps, cut in a packet 2 laps, both as the library; unknown format in `test_recorded.py` | 2026-12-28 |
| R3.3 to R3.6 | T | `test_record_button.py`: two drives, one saved and one unwanted; change both; confirm | Start as marked; the button's text for each combination; exactly the chosen files are gone | ✅ | `test_record_button.py`, and with two real drives, the real recorder and library | 2026-12-28 |
| R3.7, R3.9 | T | Close the question with X and with Esc; leave it open for 60 s with an open library | All files there, and nothing processed while it was open | ✅ | `test_record_button.py`; open for 62 s with an open library: nothing processed | 2026-12-28 |
| R3.8 | T | No drive; only menu recordings; real menu recordings | No question | ✅ | `test_recorded.py`; the 11 real menu recordings (≤ 30 kB) give no drive | 2026-12-28 |
| R3.10 | T | Enter with all on "Keep", and with one on "Delete" | Confirms; does nothing | ✅ | `test_record_button.py` | 2026-12-28 |

### Start times
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| D11 | T | Process the real drives again on a copy, against ingest 1.3.0 | Start equal to the recording's name; nothing else changes than start, end and version | ✅ | 47 of 47 start at the time in the name; only start, end and version changed | 2026-12-28 |

### Nothing is lost
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1 | T | End the window by force while driving, in the question, and while deleting, 20 times each at random moments | Every drive that wasn't confirmed is in the library; no drive is half deleted | ✅ | 51 times while driving or closing: always kept. The delete command 60 times in each of 3 runs: every drive whole or gone | 2026-12-28 |
| R4.2 | T | `tests/integration/test_window_delete.py`: a recording open in another program; the write lock taken for 5 s and for longer than 60 s | Name and reason shown; the other drive is deleted; nothing half deleted | ✅ | `test_window_delete.py` | 2026-12-28 |
| R4.3, R4.4, R2.5 | T | `test_window_delete.py`: an older drive, a kept one, and a session with a part from an earlier window | Refused, or only the new part deleted, as in design 4.3 | ✅ | `test_window_delete.py` | 2026-12-28 |
| R3.6, R7.3 | T | `test_window_delete.py`: make each step fail in turn (note, rename, remove) | Design 6, for each step | ✅ | `test_window_delete.py`, each step for new and processed drives | 2026-12-28 |

### Library, summary and notes
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.2 | T | Library open all the time; opened between two drives; opened while the question is open | An unwanted drive is never in `/sessions`, asked every 0.2 s | ✅ | `test_window_state.py`; real drives with the library open: asked every 0.2 s, the unwanted one never shown | 2026-12-28 |
| R5.3, R5.4 | T | Keep the older of two drives; keep none | The summary of the kept one opens once; no page | ✅ | `test_window_state.py`, `test_record_button.py` | 2026-12-28 |
| R7.1, R7.2 | T | Delete the same drive in the three ways, on copies | Three equal notes, with only the listed fields; no note without a full lap | ✅ | `test_window_delete.py`; real drives: 47 of 47 notes equal before and after processing | 2026-12-28 |
| R7.4, R7.5, R7.6, R7.9 | T | `npm test` for the totals; `check_pages.mjs use` on a library with notes | Totals equal those worked out from sessions and notes; not on another page; no best lap | ✅ | `npm test` 112 pass; `check_pages.mjs use` | 2026-12-28 |
| R7.7, R7.8 | T | `check_pages.mjs use`: open a note, say no, then yes; reload | Stays, then is gone for good | ✅ | `check_pages.mjs use` | 2026-12-28 |
| R7.10 | T | Process all sessions again; remove `derived/` and process again | `deleted_drives.json` equal byte for byte | ✅ | `test_notes.py`, `test_window_delete.py` | 2026-12-28 |
| R7.11 | I | The texts of the question and of the delete window | Both name the note | ✅ | Read in the pictures of both | 2026-12-28 |

### Quality limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1, Q5 | I | `git diff --stat dev -- src/f1dc/capture src/f1dc/live pyproject.toml frontend/package.json` | Empty | ✅ | Empty | 2026-12-28 |
| Q3 | T | Delete the 99-minute drive from the question, 5 times | ≤ 3 s each | ✅ | 5 times: 0.98 to 1.0 s. With 1 GB of free memory and a busy disk it once took 3.9 s | 2026-12-28 |
| Q4 | T | The 99-minute race: time from the answer to the browser call | Median of 3 ≤ 60 s | ✅ | 52.0, 50.8 and 51.1 s: median 51.1 s | 2026-12-28 |
| Q6 | T | `check_pages.mjs times` and `views` with 1,000 notes | Month ≤ 1 s, no failure in light and dark at 900 and 1500 px | ✅ | Month 373 ms with 1,000 notes; `views` 9 of 9 for it | 2026-12-28 |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm test`, `tsc --noEmit`, `npm run build`; `check_pages.mjs views` and `use`; `check_fast_start.py same` and `start` | All pass; no difference in the answers of today, apart from the new state | ✅ | `pytest` 1,136 pass, 23 skipped; `--raw` 36 pass; ruff, `tsc`, build and `npm test` pass; `use` 63 of 63 (1 not run: that drive has no zone to work on), `views` 54 of 54; `same`: 569 answers, only the ingest version differs; `start`: list 1.88 s | 2026-12-28 |
| All | D | Enzo drives twice, once with saving off, closes the window, keeps one and deletes the other | It does what he chose, the note is in the month, and he approves the look | ✅ | Two real drives, one kept and one deleted; the look approved | 2026-12-28 |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
