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
- Features go through spec-kit (`/speckit-specify` → plan → tasks → implement), in `specs/00N-name/` on a branch of the same name.
- In `tasks.md`, tag each task with the model that should do it: Haiku (mechanical work against a verified spec), Sonnet (large well-specified code), Opus (algorithmic core, checking against real captures).
- Reply in the language I write in (English or Portuguese).

## Study requests (knowledge this project needs)
- Don't read or use `C:\Studies` (my study vault and knowledge base), and don't guess my level. Describe only what the **project** needs.
- Whenever a decision, bug, review or datasheet shows that the project needs a piece of knowledge, append a request to `STUDY_REQUESTS.md` at the repo root, following the format in that file's header exactly:
  - `needed`: the current design uses it
  - `alternative`: a better option you considered but didn't choose (say what it would unlock)
  - `stretch`: state of the art, where the project could go next
- One request = one concept or technique, not a task. Append only; never delete a request or edit its `status`.
- When you finish a session where you logged requests, tell me in one line: "Logged N study requests (REQ-…)".

## System map (SysDev vault)

**System map:** `C:\Projects\SysDev\Projects\F1 Data Center\F1 Data Center.md` — read the project note to understand the problem; open lower nodes only when the discussion touches them. The vault is the current state, not a constraint. Specs and code win; flag any conflict. To propose changes, follow `C:\Projects\SysDev\AGENTS.md` → *Change review*.
