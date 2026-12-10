---
description: "Task list for feature 004 — Live Wheel Feed"
---

# Tasks: Live Wheel Feed

**Input**: [plan.md](./plan.md) · [spec.md](./spec.md) · [research.md](./research.md) ·
[contracts/serial-protocol.md](./contracts/serial-protocol.md)

**Tests**: mandatory. `{model}` per research R10.

## Phase 1: Setup

- [x] T001 {opus} Constitution → 1.2.0 (principle II: writer-thread forward); `pyserial` dependency

## Phase 2: Foundational

- [ ] T002 [P] {haiku · H1} `live/frames.py`: encode/decode FAST, CAR, SESSION and wheel→PC frames; CRC-16/CCITT-FALSE; sentinels; stream decoder with resynchronisation
- [ ] T003 [P] {haiku · H1} `tests/contract/test_serial_protocol.py`: sizes (31/52/28-byte payloads), CRC check value 0x29B1, round trips, sentinels, resync after corruption, unknown type/version skipped, the worked-example frame pinned
- [ ] T004 {haiku · H1} `f1dc wheel example`: print the worked-example frame's bytes; write them into `docs/wheel-protocol.md`
- [ ] T005 {opus} Recorder forward (R1): writer thread, non-blocking, errors counted; `--forward-port`; lossless test extended with forwarding on and no listener (SC-003)

## Phase 3: US1 Basics · US5 Firmware support (P1, P5)

- [ ] T006 {opus} `live/link.py`: detection, DTR/RTS low, drop-not-queue, reconnect, reader thread
- [ ] T007 {opus} `live/engine.py` basics + `live/service.py` scheduler and status file; `f1dc live`
- [ ] T008 {opus} `live/replay.py` + `f1dc wheel replay`; determinism test (SC-006)
- [ ] T009 {sonnet · S1} `f1dc wheel inspect`: live decoded view of frames from a port or from replay
- [ ] T010 {sonnet · S1} Launcher: starts and stops `f1dc live` with the recorder; wheel status line

## Phase 4: US2 Delta (P2)

- [ ] T011 {opus} Session-best reference from live-built traces; past-best lookup (`live/reference.py`); delta and prediction
- [ ] T012 {opus} Tests: replay the reference race, delta at each lap end within 50 ms of the official difference (SC-004); unavailable cases

## Phase 5: US3 Tyres/fuel/battery · US4 Gaps (P3, P4)

- [ ] T013 {opus} CAR frame content, tyre status with `wheel.json` windows, gaps and trends
- [ ] T014 {opus} Tests on the reference race: lap-3 core temperatures, battery, gap ahead at end of lap 2, pit-lane gaps unavailable

## Phase 6: Verification

- [ ] T015 {opus} Latency (SC-001) and rate (SC-002) measured; recorder loss unchanged (SC-003)
- [ ] T016 {opus} Replay to the real wheel port only with the owner's go-ahead; reconnect check (SC-005)
- [ ] T017 {sonnet · S1} README: wheel setup and the firmware workflow
