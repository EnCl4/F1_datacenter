# Rename to Racing Data Center: Requirements

> Status: approved 2026-12-30
> Branch: `011-rename` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
Since version 0.2 the app is called Racing Data Center in everything it shows. Everything behind it still has the old names: the folder `F1_datacenter`, the command and the package `f1dc`, and "F1 Data Center" in the documents and the vault. Two names for one thing confuse whoever reads the code or the map, and the old one says that the app is only for F1. Other games come next.

The result wanted: one name everywhere. The app does exactly the same as before, all recordings stay readable, and the wheel keeps working.

## 2. Scope
| In | Out (and why) |
|---|---|
| Package, command, environment variables and the names in the code | Everything that is written in files or sent to the wheel (R2) |
| Documents of this repo that say how it is now | Specs 001 to 010 and old changelog entries: they say how it was |
| Folder and GitHub repository | The data folder `C:\F1Data` (decision 3) |
| The two shortcuts | Any change in what the app does |
| The vault: name, notes, links | Names inside the wheel's firmware (`f1dc_proto`): that project's own choice |
| What other projects need to find this one | Support for other games (`Implementation.md` #10) |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | The complete rename is done now, before other games | Enzo, 2026-12-30 |
| 2 | The command and the package are called `rdc`. The old command `f1dc` goes away | Enzo, 2026-12-30 |
| 3 | The data folder stays `C:\F1Data` | Enzo, 2026-12-30 |
| 4 | The folder is `C:\Projects\Racing_data_center`, and the repository `Racing_data_center` | Enzo, 2026-12-30 |
| 5 | Old specs and changelog entries stay as they are | Enzo, 2026-12-30 |
| 6 | The rename is prepared now, and takes effect after `ped-fw-v1` is merged in the wheel project and in the vault | Enzo, 2026-12-30 |

## 4. Glossary
| Term | Meaning |
|---|---|
| Old names | `f1dc`, `F1DC`, `F1_datacenter`, "F1 Data Center" |
| Wheel's tools | Test programs in `F1 Steering Wheel/Software/Firmware/tools`. `send_test_frames.py` loads `src/f1dc/live/frames.py` from this project's folder, and five others use it |

## 5. Requirements
### R1. One name
**User story:** As the owner, I want one name everywhere, so that nobody has to know that two names mean the same.

| ID | Acceptance criterion |
|---|---|
| R1.1 | The package and the command SHALL be called `rdc`, with the same subcommands and options as `f1dc` before |
| R1.2 | The environment variables SHALL start with `RDC_`. IF only the old variable is set, the app SHALL stop with a message that names the new one, and SHALL NOT use another data folder in silence |
| R1.3 | The documents that say how the app is now SHALL use the new names. Where an old name must stay (R2), one document SHALL list it with the reason |
| R1.4 | No other place in the repo SHALL hold an old name, apart from specs 001 to 010, old changelog entries and `STUDY_REQUESTS.md`. A test SHALL check this |
| R1.5 | Specs 001 to 010 SHALL say at one place, `specs/README.md`, that `f1dc` is called `rdc` today |

### R2. Nothing that is stored or sent changes
**User story:** As the driver, I want all my drives and my wheel to work as before, so that a name never costs me data.

| ID | Acceptance criterion |
|---|---|
| R2.1 | The first bytes of a recording (`F1DCRAW`) and the ending `.f1raw` SHALL stay |
| R2.2 | Every file in the data folder SHALL keep its name and its content. The library SHALL NOT process any recording again because of the rename |
| R2.3 | The bytes sent to the wheel, and the USB ID `0483:F1DC` by which the Wheelbase is found, SHALL stay. The protocol keeps its name, "F1DC Wheel Serial Protocol" |
| R2.4 | What the browser remembers (light or dark, the plan) SHALL stay |
| R2.5 | `capture/` SHALL only change in names. The recorder SHALL write the same bytes as before |

### R3. The shortcuts
**User story:** As the driver, I want to click the same icons as yesterday.

| ID | Acceptance criterion |
|---|---|
| R3.1 | After `tools/install_shortcut.ps1`, both shortcuts SHALL start the app from the new folder, and none SHALL be left that starts the old one |
| R3.2 | The old installation SHALL be removed from Python, so that `import f1dc` fails instead of starting old code |

### R4. The folder and the repository
**User story:** As the owner, I want the folder and GitHub to have the new name, without losing history or work.

| ID | Acceptance criterion |
|---|---|
| R4.1 | All branches, tags and commits SHALL be the same before and after |
| R4.2 | The files that aren't in Git (`prototype.html`, `designs.html`) SHALL move along |
| R4.3 | There SHALL be written steps for Enzo, one command each, with a check after each and a way back |
| R4.4 | WHEN the folder has moved, a new Claude session in the new folder SHALL find `CLAUDE.md` with the right paths |

### R5. The other projects
**User story:** As the owner of the other projects, I want them to keep finding this one.

| ID | Acceptance criterion |
|---|---|
| R5.1 | The vault SHALL use the new name for the project, its folder and its notes, and `_tools/vault.py check` SHALL find no problems |
| R5.2 | All links from the vault to files of this repo (55 today) SHALL open |
| R5.3 | The wheel's tools SHALL find this project under its new name. IF they don't find it, they SHALL say which folder they looked for, as today |
| R5.4 | The rules of Strategists that name this project SHALL use the new name |
| R5.5 | Work that isn't finished in another project SHALL NOT be touched: its changes start only when its own branch is merged |

## 6. Quality limits
| ID | Criterion |
|---|---|
| Q1 | All tests pass before and after, in the same number, plus the new one of R1.4 |
| Q2 | The same recording gives the same library data and the same wheel frames before and after |
| Q3 | No new package |

## 7. Risks and open points
| # | Risk | Effect | Answer |
|---|---|---|---|
| 1 | An old name in a stored format is changed by mistake | Old recordings can't be read | R2.1, and Q2 with real recordings |
| 2 | The folder is renamed while a program uses it | Windows refuses, or half of it moves | It is one of the last steps, with everything closed, by Enzo |
| 3 | The conversation with Claude belongs to the folder | This session doesn't continue in the new folder | What matters is written in the repo before; a new session starts there |
| 4 | The wheel project is working on `ped-fw-v1` now. Its tools load a file from `F1_datacenter/src/f1dc`, so they stop as soon as the package or the folder has the new name | Its tests stop in the middle of that work | Decision 6: this rename is built and tested in a separate copy. It is merged, and the folder moved, when `ped-fw-v1` is merged |
| 5 | Python keeps the old installation | The shortcuts start old code | R3.2 |
