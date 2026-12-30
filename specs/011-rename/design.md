# Rename to Racing Data Center: Design

> Status: approved 2026-12-30
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
```mermaid
flowchart LR
  A[A. Build and test<br/>in a separate copy] --> W{ped-fw-v1 merged<br/>in the wheel project<br/>and in the vault?}
  W -->|yes| B[B. The switch<br/>Enzo, about 15 minutes]
  B --> C[C. The other projects<br/>vault, wheel's tools, Strategists]
```
Until B, nothing changes for the shortcuts, the wheel's tools or the vault.

The rename was tried in a copy on 2026-12-30: 144 files outside the specs change, and 1,070 tests passed without any other change (5 skipped). The slowest tests were not part of the try. They run in step A.

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | A separate copy (`git worktree`) holds the branch while it is built. The main folder stays on `dev` | Build in the main folder | Python and the wheel's tools use the main folder directly. They would stop at the first change | R5.5 |
| D2 | A small script does the rename, with the rules of 3.1. It isn't kept in the repo | By hand; search and replace in an editor | It can run again if `dev` moves in the meantime | R1.1 |
| D3 | One commit for package and text together, with `git mv` | Two commits | No commit is broken. Git still follows all 85 moved files | R4.1 |
| D4 | An old variable without the new one stops the app | Read both names | A forgotten old variable would otherwise send new drives to another folder. Two names forever is what this feature removes | R1.2 |
| D5 | A test holds the list of places that may keep the old name | Only a document | The list can't grow by accident | R1.4 |
| D6 | The study requests keep the slug `F1DC` | `RDC` from now on | The numbers go on, and another place uses them | R1.4 |
| D7 | The folder moves in the same step in which the merge takes effect | Weeks later | Python is installed once, and the wheel's tools change once | R4, R5.3 |
| D8 | In the wheel project, only the path and the shown name change. Its option `--f1dc` and the variable `F1DC_ROOT` stay | Rename them too | They are that project's own names, like `f1dc_proto` | R5.3 |

## 3. Structure
### 3.1 What the script changes
| Old | New | Where |
|---|---|---|
| `src/f1dc/` | `src/rdc/` | folder |
| `f1dc` as a word, or beside `_` | `rdc` | code, tests, tools, documents |
| `F1DC_…` | `RDC_…` | environment variables, also those of the tests |
| `F1 Data Center` | `Racing Data Center` | documents, `f1dc doctor`, the API's title |

It skips `specs/`, `CHANGELOG.md`, `STUDY_REQUESTS.md` and binary files.

### 3.2 What is done by hand
| File | Change |
|---|---|
| `config.py` | the check of D4 (section 4) |
| `tools/install_shortcut.ps1` | keeps the old shortcut names, to remove them. A shortcut counts as ours if it starts `rdc.cli.main` or `f1dc.cli.main` |
| `docs/wheel-packets.txt` | the title in capitals |
| `docs/old-names.md` | new: the list of 3.3 with the reasons |
| `tests/contract/test_names.py` | new: the check of D5 |
| `specs/README.md` | one line: "`f1dc` in specs 001 to 010 is `rdc` today" |
| `CHANGELOG.md`, `Implementation.md` | the entry, and #16 is done |
| `.specify/memory/constitution.md` | the title, see 3.4 |

### 3.3 What keeps the old name
| Name | Where | Reason |
|---|---|---|
| `F1DCRAW` | first bytes of each recording | old recordings must stay readable |
| `.f1raw` | ending of each recording | the same |
| `0483:F1DC` | USB ID of the Wheelbase | it is in the wheel's firmware |
| F1DC Wheel Serial Protocol | title of `docs/wheel-protocol.md` | the wheel's documents refer to it |
| `C:\F1Data` | data folder | decision 3 |
| `F1DC_DATA_DIR`, `F1DC_ALLOW_SYNC_ROOT` | `config.py` | D4 looks for them |
| "F1 Data Center - Record" and "- Library" | `install_shortcut.ps1` | to remove old shortcuts |
| `REQ-F1DC-…` | `STUDY_REQUESTS.md` | D6 |

### 3.4 Constitution 1.5.1 (needs Enzo's approval)
Only the title changes: "F1 Data Center Constitution" becomes "Racing Data Center Constitution". The version goes from 1.5.0 to 1.5.1, because no rule changes.

## 4. Interfaces and data
- **Command:** `rdc <the same subcommands and options>`. `python -m rdc.cli.main …` in the shortcuts.
- **Old variables**, in `resolve_data_dir()`:

| Set | Result |
|---|---|
| `RDC_DATA_DIR`, or a folder given with `--data-dir` | used, whatever the old one says |
| only `F1DC_DATA_DIR` | `ConfigError`: "F1DC_DATA_DIR is now called RDC_DATA_DIR. Rename it, then start again." |
| only `F1DC_ALLOW_SYNC_ROOT` | the same kind of message |
| none | `C:\F1Data`, as today |

None of them is set on Enzo's PC.
- **Unchanged:** the HTTP API, the ports, all files in the data folder, the wheel's bytes, what the browser keeps (it belongs to the address `localhost:8420`).

## 5. The switch (step B)
Enzo runs it when `ped-fw-v1` is merged in both places. `tasks.md` holds each command. After each step there is a check, and a way back:

| # | Step | Check | Way back |
|---|---|---|---|
| 1 | Close recorder, library, Obsidian and the wheel's tools | the ports 20777 to 20779 and 8420 are free | – |
| 2 | Merge `011-rename` into `dev`, and push | tests passed in the copy | `git revert` of the merge |
| 3 | Rename the repository on GitHub (Settings), then set the new address in Git | `git fetch` works | rename it back; GitHub forwards the old address |
| 4 | Close the Claude session, then rename the folder | `git status`, and the three HTML files are there | rename it back |
| 5 | Remove `f1dc` from Python, install `rdc`, make the shortcuts | `import f1dc` fails; both icons open the app | install again from the commit before |
| 6 | Start a new Claude session in the new folder | it finds `CLAUDE.md` | – |

From step 2 to step 5 the shortcuts don't work. Don't start it right before a race.

## 6. The other projects (step C)
| Project | Change | When |
|---|---|---|
| Vault | folder and note become `Racing Data Center`, code `RDC`, `F1DC HTTP API` becomes `RDC HTTP API`, 55 links, the folder in `repo:`. Old proposals and dated decisions keep their text; only their links change | Branch `proposal/011-rename`, from `main` after `ped-fw-v1`. Prepared before the switch, merged with it |
| F1 Steering Wheel | `send_test_frames.py`: folder and package path. The shown name in it and in the five tools that use it | Its own small branch from `dev`, after `ped-fw-v1`. The tools find nothing between the switch and this merge, so it follows right after |
| Strategists | the name in `CLAUDE.md`, `Implementation.md` and the speed test's design | After `feature/speed-test` is merged. Nothing there stops working before |

## 7. Errors and edge cases
| Case | What happens | Req |
|---|---|---|
| `dev` gets new commits before the switch | run the script again on the new state, and all tests | R1.1 |
| Windows refuses to rename the folder | a program still uses it: close it, nothing has changed | R4.3 |
| The old installation is still there | `import f1dc` works: step 5 isn't finished | R3.2 |
| A text brings back an old name later | `test_names.py` fails and names file and line | R1.4 |
| Old links to GitHub | GitHub forwards them, as long as no new repository takes the old name | R4 |

## 8. Requirements covered
| Req | Where |
|---|---|
| R1 | 3.1, 3.2, 4, D4, D5 |
| R2 | 3.3, 4 |
| R3 | 3.2, 5 |
| R4 | 5 |
| R5 | D1, D8, 6 |
| Q1, Q2 | step A: all tests, and the same recordings read by the old and the new code |
| Q3 | no new package |
