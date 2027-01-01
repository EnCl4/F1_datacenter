# Rename to Racing Data Center: Tasks

> Status: approved 2026-12-30
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 Vault proposal | main session | n/a | none | Short, and Enzo reviews it |
| T2 Rename | main session | n/a | T1 merged | The script was already tried; a sub-agent costs more than it saves |
| T3 Checks before the merge | main session | n/a | T2 | Planned for Sonnet; the scripts were short, so a sub-agent would have cost more |
| T4 The switch | Enzo | n/a | T3, `ped-fw-v1` merged twice | Merge, GitHub and folder are Enzo's |
| T5 Vault | Haiku | low | `ped-fw-v1` merged; Enzo merges it in the same hour as T4 | Mechanical, and `vault.py check` finds mistakes |
| T6 Wheel's tools | main session | n/a | T4 | A few lines |
| T7 Strategists | main session | n/a | `feature/speed-test` merged | A few lines |

**Rules for every task**
- Work in a separate copy. The main folder stays on `dev`, so that the shortcuts and the wheel's tools keep working.
- Never write to `C:\F1Data`. No real lap data or driver names in the repo.
- Don't touch a branch or a changed file of another project.

## Step A: build and test
### [x] T1. Vault proposal
- **Do:** branch `proposal/011-rename` in the vault, from `main`, in a separate copy; `Proposals/011-rename.md`; mark the project note, `Launcher and CLI` and `F1DC HTTP API` as changed; `redraw`, `check`
- **Done when:** "no problems", and Enzo has approved and merged it
- **Req:** R5.1 (the rule of the vault: approved before code)

### [x] T2. Rename
- **Do:** the script of design §3.1, the changes by hand of §3.2, the constitution 1.5.1 of §3.4. Tests first for the old variables and the names
- **Read:** design §3, §4
- **Done when:** all tests pass, and `ruff` and `tsc` are clean
- **Req:** R1, R2, R3.1

### [x] T3. Checks before the merge
- **Do:** every row of `verification.md` 2.1, with evidence
- **Done when:** all rows ✅ or ⚠️

**Gate:** Enzo approves the commit. Then the branch waits for `ped-fw-v1`. If `dev` moved, run T2 and T3 again.

## Step B: the switch
### [x] T4. The switch (Enzo, about 15 minutes)
Not right before a race. Claude checks `ped-fw-v1` and saves the list of branches, tags and hashes (R4.1, R4.2) first, and gives these steps in the chat.

**1. Close** the recorder, the library, Obsidian and the wheel's tools.
Check: this shows nothing.
```powershell
Get-NetUDPEndpoint -LocalPort 20777,20778,20779 -ErrorAction SilentlyContinue; Get-NetTCPConnection -LocalPort 8420 -State Listen -ErrorAction SilentlyContinue
```

**2. Merge.** One command after another:
```powershell
git -C C:\Projects\F1_datacenter switch dev
```
```powershell
git -C C:\Projects\F1_datacenter merge --no-ff --no-edit 011-rename
```
```powershell
git -C C:\Projects\F1_datacenter push
```
Check: `git status` says "up to date". Way back: `git revert -m 1 HEAD`, then push.

**3. GitHub:** on the page of the repository, Settings → Repository name → `Racing_data_center` → Rename. Then:
```powershell
git -C C:\Projects\F1_datacenter remote set-url origin https://github.com/EnCl4/Racing_data_center.git
```
```powershell
git -C C:\Projects\F1_datacenter fetch
```
Check: `fetch` shows no error. Way back: the old name in the same two places.

**4. The folder.** Close the Claude app completely, and every terminal and editor that is in the folder. Open PowerShell from the Start menu:
```powershell
Rename-Item C:\Projects\F1_datacenter Racing_data_center
```
```powershell
git -C C:\Projects\Racing_data_center status
```
Check: branch `dev`, three HTML files not in Git. If Windows refuses, a program still uses the folder, and nothing has changed. Way back: `Rename-Item C:\Projects\Racing_data_center F1_datacenter`.

**5. Install:**
```powershell
python -m pip uninstall -y f1dc
```
```powershell
python -m pip install -e C:\Projects\Racing_data_center
```
```powershell
powershell -ExecutionPolicy Bypass -File C:\Projects\Racing_data_center\tools\install_shortcut.ps1
```
Check: both icons open the app, and all drives are there. Way back: the ways back of 4 and 2, then `python -m pip uninstall -y rdc`, install from the old folder, and run the script there.

**6. Claude:** open the app, start a new session in `C:\Projects\Racing_data_center`, and write: "Continue 011-rename: the switch is done".
Check: it answers with the rows of `verification.md` 2.2.

- **Done when:** all rows of `verification.md` 2.2 are ✅
- **Req:** R3, R4

## Step C: the other projects
Each on its own branch, which Enzo confirms, reviews and merges.

### [x] T5. Vault
- **Do:** design §6, first row; `redraw`, `check`, and every link to this repo. Prepared before the switch, because `CLAUDE.md` names the new note
- **Req:** R5.1, R5.2

### [x] T6. Wheel's tools (right after the switch)
- **Do:** design §6, second row, and D8
- **Req:** R5.3

### [ ] T7. Strategists
- **Do:** design §6, third row
- **Req:** R5.4

### [x] T8. Close
- **Do:** the last rows of `verification.md`, `specs/README.md`, `Implementation.md`, the vault proposal
- **Done when:** all rows ✅ or ⚠️

**Gate:** Enzo approves each commit
