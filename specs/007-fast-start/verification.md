# Fast Start: Verification

> Status: passed 2026-12-27
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13. Nothing heavy running meanwhile |
| Library | A copy of `C:\F1Data` in a temporary folder. **The real folder is only read** |
| Recordings | Copies of real ones: at least 4 new ones, about 450 MB in total, not compressed |
| Broken recording | A copy of a real one, damaged so that reading it fails |
| Tool | `tools/check_fast_start.py`, made in task T1 |
| Before | `check_fast_start.py save` run on the code of commit `56e355c`, before any change |

The tool has these commands. Each one prints the measured values and finishes in about 1 minute, except `rebuild`.

| Command | Does |
|---|---|
| `save <file>` | Stores every answer of the app for every session, and 3 laps and 1 comparison per session |
| `same <file>` | Gets the same answers again and lists every difference |
| `start` | 6 starts: time until the browser is called, and until the list is ready. With `--new`, unprocessed recordings are put back before each start |
| `answers` | Median of 5 over HTTP for the comparison, laps, stints and details of the longest session |
| `rebuild` | Processes all recordings again into an empty library and compares each file with the copy, except `ingested_at` |

The time until the browser is called is measured by a small program set in the `BROWSER` variable. It writes the time and asks for the page at once.

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.

The results are of the code of commit `5467b86`, on copies of the real library.

| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | `check_fast_start.py start` | List ready, median of 6 ≤ 2.3 s | ✅ | 1.74 s (6 starts: 1.72 to 1.80 s) | 2026-12-27 |
| R1.1 | T | `check_fast_start.py start --new` | List ready, median of 6 ≤ 2.3 s | ✅ | 1.89, 1.89 and 1.82 s in 3 runs of 6. Single starts: 1.73 to 2.32 s | 2026-12-27 |
| R1.1 | D | Enzo opens the library once after restarting the PC | Time recorded. No limit | ✅ | Less than 5 s, timed by Enzo on the real library | 2026-12-27 |
| R1.2 | T | `check_fast_start.py start` | Browser called ≤ 0.5 s in all 6; its first request answers 200 in all 6 | ✅ | Slowest 0.33 s; 0.45 s with new recordings. 24 of 24 requests answered 200 | 2026-12-27 |
| R1.3 | T | Integration test: `open` twice with the same data folder | Second one calls the browser in ≤ 1 s, exit code 0, no error text | ✅ | `test_open.py`. On the full library: 0.48 to 0.49 s in 10 tries | 2026-12-27 |
| R1.3 | T | Integration test: the port is used by another program | Clear message, exit code 1, browser not called | ✅ | `test_a_port_used_by_another_program` | 2026-12-27 |
| R2.1 | T | Integration test: ask for the list and one lap 50 times while recordings are processed | 50 of 50 answered, with all the sessions that existed before | ✅ | `test_the_list_and_a_lap_are_answered_while_recordings_are_processed` | 2026-12-27 |
| R2.1 | T | Integration test: 3 readers while one session is replaced for 10 s | No error, no missing session | ✅ | `test_three_readers_while_a_session_is_replaced` | 2026-12-27 |
| R2.2 | D | Open the page in a browser, then process a new recording | Session appears ≤ 5 s after its folder exists, page not reloaded | ✅ | 4 sessions appeared after 0.4, 0.5, 1.6 and 0.6 s. Same page, scroll position, filter and open delete window | 2026-12-27 |
| R2.2 | T | Integration test: a recording is added while the app runs, recorder open, then stopped | Nothing starts while it is open; processed after it stops | ✅ | `test_a_recording_added_while_the_recorder_is_open_waits_for_it_to_stop` | 2026-12-27 |
| R2.3 | D | Same page as R2.2 | "Processing new recordings: 1 of 4 done…" is visible, and goes away at the end | ✅ | Seen: "Processing new recordings: 2 of 5 done…"; gone at the end | 2026-12-27 |
| R2.4 | T | Integration test: 1 broken recording among 3 | The 2 others appear; `problems` names the broken file; that file isn't changed | ✅ | `test_one_broken_recording_among_three` | 2026-12-27 |
| R2.3 | T | Integration test: a library with only small recordings without a session, one of them with 0 bytes | `total` is 0, `problems` is empty, the files stay | ✅ | `test_small_recordings_without_a_session_show_nothing` | 2026-12-27 |
| R3.1 | T | `check_fast_start.py answers` | Comparison, median of 5 ≤ 0.35 s | ✅ | 0.240 s, session with 71 laps | 2026-12-27 |
| R3.2 | T | `check_fast_start.py answers` | Laps, stints and details: each median of 5 ≤ 0.03 s | ✅ | Laps 0.022 s, stints 0.017 s, details 0.013 s | 2026-12-27 |
| R4.1 | T | `check_fast_start.py same` with the file saved before the change | 0 differences, apart from the new field `processing` | ✅ | 569 answers, 0 differences | 2026-12-27 |
| R4.2 | T | `check_fast_start.py rebuild` | 0 differences in all sessions | ✅ | 47 of 47 sessions, 0 differences | 2026-12-27 |
| R4.3 | T | Integration test: end the processing at 5 moments: writing, between the two renames, before deleting the old folder, compressing, and after the compressed file is in place | Every time: originals intact, no session missing, and the next run finishes at once, without waiting for the lock | ✅ | `test_interrupted_ingest.py`, 26 tests | 2026-12-27 |
| R4.3 | T | Integration test: end it between the two renames, then delete the session | The session doesn't come back | ✅ | `test_interrupted_ingest.py` | 2026-12-27 |
| R4.4 | I | `git diff --stat dev -- src/f1dc/capture src/f1dc/launcher src/f1dc/live` | Empty | ✅ | Empty | 2026-12-27 |
| Q1 | I | `git diff dev -- pyproject.toml frontend/package.json` | No new dependency | ✅ | Empty | 2026-12-27 |
| Q2 | T | Integration test: the app is killed while processing | No process of the app is left after 2 s | ✅ | `test_no_process_is_left_after_the_app_is_killed_while_processing` | 2026-12-27 |
| Q2 | D | Enzo closes the library window while recordings are processed | No `python.exe` of the library in Task Manager | ✅ | Confirmed by Enzo on the real library. Afterwards all 4 waiting drives were in it (51 sessions), with nothing left over | 2026-12-27 |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm run build` | All pass | ✅ | 651 passed, none skipped (with a full recording). ruff, tsc and the build pass | 2026-12-27 |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
