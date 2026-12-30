# Rename to Racing Data Center: Verification

> Status: plan approved 2026-12-30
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
| R1.1 | T | The help of every command and subcommand, old and new | equal, apart from the name | ⬜ | | |
| R1.2 | T | `resolve_data_dir()` with each row of the table in design §4 | 4 of 4 as written; no folder is made when it stops | ⬜ | | |
| R1.3 | I | Read README, CLAUDE.md, `docs/`, constitution, `docs/old-names.md` | new names only; all 8 rows of design §3.3 are in the list with a reason | ⬜ | | |
| R1.4 | T | `tests/contract/test_names.py`; then put an old name into a source file and into a document | passes; fails both times and names file and line | ⬜ | | |
| R1.5 | I | `specs/README.md`; the changed files of the branch | the line is there; no file in specs 001 to 010 changed | ⬜ | | |
| R2.1, R2.5 | T | Send the same packets to the old and the new recorder. Read the changes in `capture/` | recordings equal byte by byte, apart from the times of arrival; only names changed | ⬜ | | |
| R2.2 | T | Open a copy of a finished library with the new code; hash all files before and after | nothing is processed; the files of all drives are equal | ⬜ | | |
| R2.2, Q2 | T | Read 3 real recordings (a race, a time trial, one in parts) with old and new code into empty libraries | all tables equal | ⬜ | | |
| R2.3, Q2 | T | The frames for the wheel from one real race, old and new; the USB ID | byte by byte equal; `0483:F1DC` | ⬜ | | |
| R2.4 | T | Set dark mode and a plan with the old code, then open the new code at the same address and in the same browser | both are still there | ⬜ | | |
| R3.1 | T | `install_shortcut.ps1` into a temporary folder that holds shortcuts of the old kind and one of another program | 2 shortcuts, both start `rdc`; the other program's is untouched | ⬜ | | |
| R4.3 | I | The steps in `tasks.md` | one command each, each with a check and a way back | ⬜ | | |
| Q1 | T | All tests, old and new, with a complete recording; `ruff`, `tsc`, `npm test`, page checks | the same number passes, plus the new tests | ⬜ | | |
| Q3 | I | `pyproject.toml`, `package.json` | the same packages | ⬜ | | |

### 2.2 The switch (step B, by Enzo)
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1 | D | Enzo opens both icons; read where they point | the recorder window and the library open, from the new folder | ⬜ | | |
| R3.2 | T | `python -c "import f1dc"` outside the folder | fails with `ModuleNotFoundError` | ⬜ | | |
| R2.2 | D | The library after the first start | all drives are there; nothing is processed again | ⬜ | | |
| R2.3 | D | Enzo drives a few laps with the wheel and the live page | the Wheelbase is found; the wheel and the page show data; the drive is saved | ⬜ | | |
| R4.1 | T | All branches, tags and commits, before and after | equal, plus the merge | ⬜ | | |
| R4.2 | T | Names and hashes of the 3 HTML files, before and after | equal | ⬜ | | |
| R4.4 | D | A new Claude session in the new folder | it finds `CLAUDE.md`, and the paths in it exist | ⬜ | | |

### 2.3 The other projects (step C)
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1 | T | `vault.py check`; search for the old names | "no problems"; only old proposals, dated decisions and the names of design §3.3 are left | ⬜ | | |
| R5.2 | T | Every link from the vault to a file of this repo | all files exist | ⬜ | | |
| R5.3 | T | `send_test_frames.py` loads the encoder; again with a wrong folder | loads it; the error names the folder | ⬜ | | |
| R5.3 | D | One of the wheel's tools with the Wheelbase connected | frames arrive as before | ⬜ | | |
| R5.4 | I | `CLAUDE.md` of Strategists | new name | ⬜ | | |
| R5.5 | I | The history of the three projects | each change is on its own branch, made after the open branch was merged | ⬜ | | |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
