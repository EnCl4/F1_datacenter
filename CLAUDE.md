# CLAUDE.md

## Hard rules
The [constitution](.specify/memory/constitution.md) is authoritative; read it before changing capture, parsers or lap comparison. Its non-negotiables, in short:
- Raw capture is the system of record: every datagram is appended verbatim before any parsing, and raw logs are never modified.
- The capture path never blocks. `src/f1dc/capture/` is standard-library only (enforced by `tests/contract/test_capture_isolation.py`).
- Parsers are dispatched on (packetFormat, packetId, packetVersion), never a hardcoded format, and each one is tested against bytes from a real capture.
- Laps are compared on a lap-distance grid, never on time, and are never shown side by side without their comparability context.
- Claims about game behaviour need a measurement from a real capture, not an assumption.

## Commands
- Install: `pip install -e ".[dev]"` (Python 3.13+)
- Test: `pytest`; add `--raw <path-to-capture>.f1raw` for the full-capture end-to-end tests
- Lint/format: `ruff check .` and `ruff format .`
- Frontend (in `frontend/`): `npm run dev`, `npm run build`

## Workflow
- How to work with me: read `C:\Projects\SysDev\Standards\Interaction.md` (shared by all projects). This repo's spec-kit flow replaces its `/Specs` folder.
- Features go through spec-kit (`/speckit-specify` → plan → tasks → implement), in `specs/00N-name/` on a branch of the same name.
- In `tasks.md`, tag each task with the model that should do it: Haiku (mechanical work against a verified spec), Sonnet (large well-specified code), Opus (algorithmic core, checking against real captures).
- Git: follow `C:\Projects\SysDev\Standards\Version Control.md` (shared by all projects). Commit only after I approve that step, with my configured git identity and no attribution lines (`Co-Authored-By`, "Generated with"). Exception here: branches are spec-kit's `00N-name` off `main`, with no `dev`.
- Reply in the language I write in (English or Portuguese).

## Study requests (knowledge this project needs)
Follow `C:\Projects\SysDev\Standards\Study Requests.md` (when to log, rules, format). Requests go at the end of this repo's `STUDY_REQUESTS.md`. Don't read or use `C:\Studies`, and don't guess my level.

## System map (SysDev vault)

Map: `C:\Projects\SysDev\Projects\F1 Data Center\F1 Data Center.md`. Follow `C:\Projects\SysDev\AGENTS.md` §5 *Change review*: read the map to understand the problem, and get Enzo's approval of a vault proposal **before writing code** that changes structure or interfaces.
