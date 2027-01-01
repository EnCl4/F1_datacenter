# CLAUDE.md

## Hard rules
The [constitution](.specify/memory/constitution.md) is authoritative; read it before changing capture, parsers or lap comparison. Its non-negotiables, in short:
- Raw capture is the system of record: every datagram is appended verbatim before any parsing, and raw logs are never modified.
- The capture path never blocks. `src/rdc/capture/` is standard-library only (enforced by `tests/contract/test_capture_isolation.py`).
- Parsers are dispatched on (packetFormat, packetId, packetVersion), never a hardcoded format, and each one is tested against bytes from a real capture.
- Laps are compared on a lap-distance grid, never on time, and are never shown side by side without their comparability context.
- Claims about game behaviour need a measurement from a real capture, not an assumption.

## Where things are
| Question | File |
|---|---|
| What comes next, pending checks, deferred ideas | `Implementation.md` (the only list; don't start another) |
| What each feature does and its status | `specs/README.md` |
| What changed in each version | `CHANGELOG.md` |
| Git exceptions of this repo | `VersionControl.md` |

## Commands
- Install: `pip install -e ".[dev]"` (Python 3.13+)
- Test: `pytest`; add `--raw <path-to-capture>.f1raw` for the full-capture end-to-end tests
- Lint/format: `ruff check .` and `ruff format .`
- Frontend (in `frontend/`): `npm run dev`, `npm run build`

## Workflow
- How to work with me: read `C:\Projects\SysDev\Standards\Interaction.md` (shared by all projects).
- Approved spec before code: `requirements.md`, then `design.md`, then the `verification.md` plan with `tasks.md`, with my approval at each gate. Format: `C:\Projects\SysDev\Standards\Spec Template.md`. Folder `specs/00N-name/`, on a branch of the same name created from `dev`. Specs 001–006 were made with spec-kit and stay as they are.
- Run each task with the model and reasoning effort listed in `tasks.md`. Work that is checked against real captures or decides lap comparison is Opus.
- Git: follow `C:\Projects\SysDev\Standards\Version Control.md` (shared by all projects). Commit only after I approve that step, with my configured git identity and no attribution lines (`Co-Authored-By`, "Generated with"). Exceptions are in `VersionControl.md`.
- One feature branch at a time. When a feature is finished, update `CHANGELOG.md`, `specs/README.md` and `Implementation.md` in the same commit, then say "Ready to merge" and, once merged and pushed, "Ready to delete".
- Reply in the language I write in (English or Portuguese).

## Study requests (knowledge this project needs)
Follow `C:\Projects\SysDev\Standards\Study Requests.md` (when to log, rules, format). Requests go at the end of this repo's `STUDY_REQUESTS.md`. Don't read or use `C:\Studies`, and don't guess my level.

## System map (SysDev vault)

Map: `C:\Projects\SysDev\Projects\Racing Data Center\Racing Data Center.md`. Follow `C:\Projects\SysDev\AGENTS.md` §5 *Change review*: read the map to understand the problem, and get Enzo's approval of a vault proposal **before writing code** that changes structure or interfaces.
