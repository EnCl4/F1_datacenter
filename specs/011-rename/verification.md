# Rename to Racing Data Center: Verification

> Status: plan approved 2026-12-30. Sections 2.1 and 2.2 passed on 2026-12-30; Strategists (R5.4) is open
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
- Windows 10, Python 3.13, Node, the PC of Enzo. The same machine for old and new.
- **Old code:** `dev` at `3789f60` in a separate copy. **New code:** the branch in another copy. Neither is the main folder.
- **Data:** a copy of the library and of real recordings in a temporary folder. `C:\F1Data` is only looked at after the switch, and only through the app.
- **When:** the checks of section 2.1 pass before the merge. Those of 2.2 and 2.3 can only run after it, so "Ready to merge" needs 2.1 only. The feature is closed when all three are done.

## 2. Checks
### 2.1 Before the merge (step A)
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | The help of every command and subcommand, old and new | equal, apart from the name | ✅ | 19 commands and subcommands, all texts equal | 2026-12-30 |
| R1.2 | T | `resolve_data_dir()` with each row of the table in design §4 | 4 of 4 as written; no folder is made when it stops | ✅ | `test_config.py`, 7 tests. In the real recorder window: a message window, end code 4, no folder made. The window was missing at first (3) | 2026-12-30 |
| R1.3 | I | Read README, CLAUDE.md, `docs/`, constitution, `docs/old-names.md` | new names only; all 8 rows of design §3.3 are in the list with a reason | ✅ | read line by line; `docs/old-names.md` has all 8 rows | 2026-12-30 |
| R1.4 | T | `tests/contract/test_names.py`; then put an old name into a source file and into a document | passes; fails both times and names file and line | ✅ | `test_names.py` passes. `hub.py:655` and `wheel-protocol.md:193` were found when an old name was put back | 2026-12-30 |
| R1.5 | I | `specs/README.md`; the changed files of the branch | the line is there; no file in specs 001 to 010 changed | ✅ | the line is in `specs/README.md`; no file of 001 to 010 changed | 2026-12-30 |
| R2.1, R2.5 | T | Send the same packets to the old and the new recorder. Read the changes in `capture/` | recordings equal byte by byte, apart from the times of arrival; only names changed | ✅ | 20,000 packets: files equal apart from the arrival times; `F1DCRAW` first; `capture/` is equal once the names are replaced | 2026-12-30 |
| R2.2 | T | Open a copy of a finished library with the new code; hash all files before and after | nothing is processed; the files of all drives are equal | ✅ | 3 of 3 drives current, 0 processed; only the lock file changed, which holds the number of the program | 2026-12-30 |
| R2.2, Q2 | T | Read 3 real recordings (a race, a time trial, one in parts) with old and new code into empty libraries | all tables equal | ✅ | 5 recordings of 3 sessions, 39 tables, 160,947 rows equal, apart from the time of processing and the path of the folder | 2026-12-30 |
| R2.3, Q2 | T | The frames for the wheel from one real race, old and new; the USB ID | byte by byte equal; `0483:F1DC` | ✅ | 42,218 frames, 1,942,404 bytes, equal; `0483:F1DC` | 2026-12-30 |
| R2.4 | T | Set dark mode and a plan with the old code, then open the new code at the same address and in the same browser | both are still there | ✅ | light mode and a plan set with the old code are there with the new one, on the same address | 2026-12-30 |
| R3.1 | T | `install_shortcut.ps1` into a temporary folder that holds shortcuts of the old kind and one of another program | 2 shortcuts, both start `rdc`; the other program's is untouched | ✅ | 2 shortcuts start `rdc`; the old one is gone; two of other programs untouched, one of them with an old name of ours | 2026-12-30 |
| R4.3 | I | The steps in `tasks.md` | one command each, each with a check and a way back | ✅ | 6 steps in T4 | 2026-12-30 |
| Q1 | T | All tests, old and new, with a complete recording; `ruff`, `tsc`, `npm test`, page checks | the same number passes, plus the new tests | ✅ | 1,359 passed, 1 skipped (1,349 and 1 before, plus 10 new); `npm test` 198; page checks 12 of 12; `ruff` and `tsc` clean. An earlier run had 2 failures (3) | 2026-12-30 |
| Q3 | I | `pyproject.toml`, `package.json` | the same packages | ✅ | `pyproject.toml` and `package-lock.json`: only the name changed | 2026-12-30 |

### 2.2 The switch (step B, by Enzo)
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1 | D | Enzo opens both icons; read where they point | the recorder window and the library open, from the new folder | ✅ | Enzo opened both. They start `rdc` from `C:\Projects\Racing_data_center` | 2026-12-30 |
| R3.2 | T | `python -c "import f1dc"` outside the folder | fails with `ModuleNotFoundError` | ✅ | `ModuleNotFoundError`. A leftover `src/f1dc` with only temporary files had to go first (3) | 2026-12-30 |
| R2.2 | D | The library after the first start | all drives are there; nothing is processed again | ✅ | Enzo: the icons and the library are fine | 2026-12-30 |
| R2.3 | D | Enzo drives a few laps with the wheel and the live page | the Wheelbase is found; the wheel and the page show data; the drive is saved | ✅ | Enzo: it worked fine | 2026-12-30 |
| R4.1 | T | All branches, tags and commits, before and after | equal, plus the merge | ✅ | all branches and tags equal; 62 commits before, 63 after: the merge `080ddc3` | 2026-12-30 |
| R4.2 | T | Names and hashes of the 3 HTML files, before and after | equal | ✅ | 3 of 3 equal | 2026-12-30 |
| R4.4 | D | A new Claude session in the new folder | it finds `CLAUDE.md`, and the paths in it exist | ✅ | a session in the new folder read `CLAUDE.md`; all 6 paths in it exist | 2026-12-30 |

### 2.3 The other projects (step C)
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1 | T | `vault.py check`; search for the old names | "no problems"; only old proposals, dated decisions and the names of design §3.3 are left | ✅ | "no problems". Left as planned, plus one line in `Standards/Version Control.md` (3) | 2026-12-30 |
| R5.2 | T | Every link from the vault to a file of this repo | all files exist | ✅ | 55 of 55 | 2026-12-30 |
| R5.3 | T | `send_test_frames.py` loads the encoder; again with a wrong folder | loads it; the error names the folder | ✅ | 223 of 223 messages correct from the real folder; with a wrong folder it stops and names it | 2026-12-30 |
| R5.3 | D | One of the wheel's tools with the Wheelbase connected | frames arrive as before | ✅ | `send_test_frames.py`, 10 s: 661 of 661 valid messages arrived at the wheel's radio, 0 failed | 2026-12-30 |
| R5.4 | I | `CLAUDE.md` of Strategists | new name | ⚠️ | waits for `feature/speed-test` (3) | 2026-12-30 |
| R5.5 | I | The history of the three projects | each change is on its own branch, made after the open branch was merged | ✅ | vault `809573f`, wheel `e199b1a`, each made after `ped-fw-v1` was merged there | 2026-12-30 |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
| R1.2 | The recorder's icon has no console, so the message was not visible | Fixed: a message window, with a test | n/a, passes now |
| Q1 | Two tests failed in a run with three rows of tests at the same time | Not caused by the rename: a lost local web request, as known since 010, and a wait that was too short under load. Both passed 6 of 6 and 12 of 12 times alone, in the old and the new code, and in the full run with two rows | n/a, passes now |
| R3.2 | After the merge, Windows kept `src/f1dc` with temporary files of Python, and `import f1dc` still found that folder | Removed after checking that nothing else was in it | n/a, passes now |
| R5.1 | `Standards/Version Control.md` in the vault still has the old name in one line | Enzo had uncommitted changes in that file. In `Implementation.md`, pending checks | Enzo, 2026-12-30 |
| R5.4 | Strategists still has the old name, also in the command `f1dc record` of its speed test | Its branch `feature/speed-test` is open, as planned in T7. In `Implementation.md`, pending checks | Enzo, 2026-12-30 |
| Q1 | After the switch, one test failed once in the new folder (`test_read_while_replaced.py`, Windows refused to rename a folder under load) | It passed 8 of 8 times alone. The code differs from 0.2.0 only in names | n/a, passes now |
