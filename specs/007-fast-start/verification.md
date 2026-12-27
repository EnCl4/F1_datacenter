# Fast Start: Verification

> Status: plan approved 2026-12-27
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

| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | `check_fast_start.py start` | List ready, median of 6 ≤ 2.3 s | ⬜ | | |
| R1.1 | T | `check_fast_start.py start --new` | List ready, median of 6 ≤ 2.3 s | ⬜ | | |
| R1.1 | D | Enzo opens the library once after restarting the PC | Time recorded. No limit | ⬜ | | |
| R1.2 | T | `check_fast_start.py start` | Browser called ≤ 0.5 s in all 6; its first request answers 200 in all 6 | ⬜ | | |
| R1.3 | T | Integration test: `open` twice with the same data folder | Second one calls the browser in ≤ 1 s, exit code 0, no error text | ⬜ | | |
| R1.3 | T | Integration test: the port is used by another program | Clear message, exit code 1, browser not called | ⬜ | | |
| R2.1 | T | Integration test: ask for the list and one lap 50 times while recordings are processed | 50 of 50 answered, with all the sessions that existed before | ⬜ | | |
| R2.1 | T | Integration test: 3 readers while one session is replaced for 10 s | No error, no missing session | ⬜ | | |
| R2.2 | D | Open the page in a browser, then process a new recording | Session appears ≤ 5 s after its folder exists, page not reloaded | ⬜ | | |
| R2.2 | T | Integration test: a recording is added while the app runs, recorder open, then stopped | Nothing starts while it is open; processed after it stops | ⬜ | | |
| R2.3 | D | Same page as R2.2 | "Processing new recordings: 1 of 4 done…" is visible, and goes away at the end | ⬜ | | |
| R2.4 | T | Integration test: 1 broken recording among 3 | The 2 others appear; `problems` names the broken file; that file isn't changed | ⬜ | | |
| R2.3 | T | Integration test: a library with only small recordings without a session, one of them with 0 bytes | `total` is 0, `problems` is empty, the files stay | ⬜ | | |
| R3.1 | T | `check_fast_start.py answers` | Comparison, median of 5 ≤ 0.35 s | ⬜ | | |
| R3.2 | T | `check_fast_start.py answers` | Laps, stints and details: each median of 5 ≤ 0.03 s | ⬜ | | |
| R4.1 | T | `check_fast_start.py same` with the file saved before the change | 0 differences, apart from the new field `processing` | ⬜ | | |
| R4.2 | T | `check_fast_start.py rebuild` | 0 differences in all sessions | ⬜ | | |
| R4.3 | T | Integration test: end the processing at 5 moments: writing, between the two renames, before deleting the old folder, compressing, and after the compressed file is in place | Every time: originals intact, no session missing, and the next run finishes at once, without waiting for the lock | ⬜ | | |
| R4.3 | T | Integration test: end it between the two renames, then delete the session | The session doesn't come back | ⬜ | | |
| R4.4 | I | `git diff --stat dev -- src/f1dc/capture src/f1dc/launcher src/f1dc/live` | Empty | ⬜ | | |
| Q1 | I | `git diff dev -- pyproject.toml frontend/package.json` | No new dependency | ⬜ | | |
| Q2 | T | Integration test: the app is killed while processing | No process of the app is left after 2 s | ⬜ | | |
| Q2 | D | Enzo closes the library window while recordings are processed | No `python.exe` of the library in Task Manager | ⬜ | | |
| All | T | `pytest`, `pytest --raw <capture>`, `ruff check .`, `npm run build` | All pass | ⬜ | | |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
