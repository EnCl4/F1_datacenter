# Live Page: Tasks

> Status: approved 2026-12-28, built; the checks of T7 are open
> Requirements: `requirements.md` · Design: `design.md` · Verification: `verification.md`
> `[ ]` to do · `[~]` in progress · `[x]` done (commit hash)

## Delegation
| Task | Model | Effort | Depends on | Why this level |
|---|---|---|---|---|
| T1 The race: every car, messages | Opus | high | none | Reads real recordings, checked against real captures |
| T2 Earlier drives and the reference lap | Opus | medium | none | Decides which lap is compared; changes the wheel |
| T3 Forecasts, warnings and plan in the page | Opus | medium | none (messages as written in the design) | Formulas that a decision depends on |
| T4 Button and command | Sonnet | medium | none | Small, follows code that exists |
| T5 From the wheel's process to the page | Opus | high | T1, T2 | Must not disturb recording or wheel; two threads |
| T6 The page | Sonnet | high | T3 (uses made-up messages until T5 is ready) | Look and words are fixed by the prototype |
| T7 Join and check | main session | n/a | all | Reviews every change and the evidence |

| Round | At the same time |
|---|---|
| 1 | T1, T2, T3, T4 |
| 2 | T5, T6 |
| 3 | T7 |

**Rules for every task**
- Tests first. Write only to temporary folders and copies, never to `C:\F1Data`.
- Don't touch `src/f1dc/capture/` (Q6), and add no package (Q7).
- Before anything is sent over UDP, use other ports than 20777 to 20779, or make sure that Enzo's recorder is closed.
- Put no real lap data, driver names or screenshots in the repo. `prototype.html` is only read, never committed.
- If the design doesn't answer something, stop and ask.
- Each task works in its own copy of the code. The main session joins them.

## Step 1: the parts
### [x] T1. The race
- **Do:** `Board`: places, gaps, change of a gap, pace, laps, stops, time lost, events; the weather forecast from the packet; the messages of 4.3
- **Files:** `live/board.py`, `live/messages.py`, `wire/f1_2023/session.py`; tests `tests/unit/test_board.py`, `test_live_messages.py`, `test_codecs.py`; `tools/check_live.py` (comparing with the library)
- **Read:** design 4.3, 5.2, 5.3 (time lost), 5.4
- **Done when:** the tests pass, and on 3 real races positions, laps, sectors and gaps agree with the library as in `verification.md`
- **Req:** R3.1 to R3.10, R4.4, R4.9, R6.3, R6.4, R7.3, R7.4

### [x] T2. Earlier drives and the reference lap
- **Do:** car type and times by metre in the reference; its name and what differs; usual engine temperature, own time lost and shape of the circuit from the library
- **Files:** `live/reference.py`, `live/engine.py`, `live/earlier.py`; tests `tests/unit/test_reference.py`, `test_earlier.py`, `tests/integration/test_live_feed.py`
- **Read:** design D10, D12, D13, D14, 7.3
- **Done when:** the tests pass, and the wheel's gap differs only where D13 says so
- **Req:** R4.4, R5.3, R7.1, R7.2

### [x] T3. Forecasts, warnings and plan
- **Do:** the formulas, the 13 warnings and the plan, without any page code
- **Files:** `frontend/src/live/forecast.ts`, `warnings.ts`, `plan.ts`, `types.ts` (the messages); tests `frontend/tests/forecast.test.ts`, `warnings.test.ts`, `plan.test.ts`
- **Read:** design D7, D8, 4.3, 4.4, 5.3 to 5.5
- **Done when:** the tests pass, with every row of 5.5 at both limits
- **Req:** R4.1 to R4.13, R4.15, R5.1 to R5.7

### [x] T4. Button and command
- **Do:** "Live page" in the recorder window, usable with mouse and keyboard; `f1dc open --page live`; no processing while the recorder is open (D6)
- **Files:** `launcher/app.py`, `cli/main.py`, `api/processing.py`; tests `tests/integration/test_record_button.py`, `test_open.py`, `tests/unit/test_processing.py`
- **Read:** design D5, D6, 4.5
- **Done when:** the tests pass, and the library's normal start is as before
- **Req:** R1.1

## Step 2: joined
### [x] T5. From the wheel's process to the page
- **Do:** passing the packets on; the hub with its states; reading the drive so far; the event stream
- **Files:** `live/service.py`, `live/config.py`, `live/hub.py`, `api/routes/live.py`, `api/main.py`; tests `tests/unit/test_hub.py`, `tests/integration/test_live_page.py`, `test_live_service.py`
- **Read:** design D1 to D4, D11, 4.1, 4.2, 5.1, 6
- **Done when:** the tests pass, each new part was made to fail once, and the wheel's frames are the same as before
- **Req:** R1.1 to R1.7, Q1, Q3, Q4, Q5

### [x] T6. The page
- **Do:** both views, all parts, the ring and the map, the states, the address and the navigation
- **Files:** `frontend/src/live/stream.ts`, `pages/Live.tsx`, `pages/live/*`, `address.ts`, `App.tsx`, `theme.css`; tests in `frontend/tests/`; new part `tools/pages/use_live.mjs` with made-up messages
- **Read:** design 5.3, 5.5 to 5.7, 6, and the prototype
- **Done when:** the tests and the page checks pass in both modes, and both views look like the prototype
- **Req:** R1.3 to R1.7, R2.1 to R2.4, R3.1 to R3.11, R4.1 to R4.15, R5.2, R5.4, R5.6, R6.1 to R6.4, Q2, Q8

### [x] Join, review, all tests, commit message
**Gate:** Enzo sees the real page with a real race sent again, then approves the commit

## Last step: verification
### [ ] T7. Run every check of `verification.md` and fill in results and evidence
- Enzo does one: some laps with the page on his second monitor
- Then update `CHANGELOG.md`, `specs/README.md`, `Implementation.md`, `README.md` and the vault notes

**Gate:** all rows ✅ or ⚠️, then "Ready to merge"
