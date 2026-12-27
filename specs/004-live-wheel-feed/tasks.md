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

- [x] T002 [P] {haiku · H1} `live/frames.py`: encode/decode FAST, CAR, SESSION and wheel→PC frames; CRC-16/CCITT-FALSE; sentinels; stream decoder with resynchronisation
- [x] T003 [P] {haiku · H1} `tests/contract/test_serial_protocol.py`: sizes (31/52/28-byte payloads), CRC check value 0x29B1, round trips, sentinels, resync after corruption, unknown type/version skipped, the worked-example frame pinned
- [x] T004 {haiku · H1} `f1dc wheel example`: print the worked-example frame's bytes; write them into `docs/wheel-protocol.md`
- [x] T005 {opus} Recorder forward (R1): writer thread, non-blocking, errors counted; `--forward-port`; lossless test extended with forwarding on and no listener (SC-003)

## Phase 3: US1 Basics · US5 Firmware support (P1, P5)

- [x] T006 {opus} `live/link.py`: detection, DTR/RTS low, drop-not-queue, reconnect, reader thread
- [x] T007 {opus} `live/engine.py` basics + `live/service.py` scheduler and status file; `f1dc live`
- [x] T008 {opus} `live/replay.py` + `f1dc wheel replay`; determinism test (SC-006)
- [x] T009 {sonnet · S1} `f1dc wheel inspect`: live decoded view of frames from a port or from replay
- [x] T010 {sonnet · S1} Launcher: starts and stops `f1dc live` with the recorder; wheel status line

## Phase 4: US2 Delta (P2)

- [x] T011 {opus} Session-best reference from live-built traces; past-best lookup (`live/reference.py`); delta and prediction
- [x] T012 {opus} Tests: replay the reference race, delta at each lap end within 50 ms of the official difference (SC-004); unavailable cases

## Phase 5: US3 Tyres/fuel/battery · US4 Gaps (P3, P4)

- [x] T013 {opus} CAR frame content, tyre status with `wheel.json` windows, gaps and trends
- [x] T014 {opus} Tests on the reference race: lap-3 core temperatures, battery, gap ahead at end of lap 2, pit-lane gaps unavailable

## Phase 6: Verification

- [x] T015 {opus} Latency (SC-001) and rate (SC-002) measured; recorder loss unchanged (SC-003)
- [x] T016 {opus} Replay to the real wheel port only with the owner's go-ahead; reconnect check (SC-005)
- [x] T017 {sonnet · S1} README: wheel setup and the firmware workflow

## Phase 7: Owner feedback (2026-12-11)

- [x] T018 {opus} FR-022 race flags: `fia_flag`, `safety_car`, `yellow_ahead_m` appended to FAST (31 → 34 bytes); marshal zones decoded (`decode_marshal_zones`); verified on four real races; `tests/fixtures/flags_slice.f1raw` (safety car + yellow, 2026-10-23)
- [x] T020 {opus} FR-023: `brake_bias_pct` appended to FAST (35 bytes); `engine_temp_c`, warnings, corner-cutting warnings, `penalties_s`, unserved drive-through / stop-go appended to CAR (59 bytes); checked against 35 real sessions (2026-12-18)
- [x] T019 {opus} Tyre inner temperature first in the wheel entry, renamed `core_c` → `inner_c`; receivers accept longer payloads (fields only appended)

## Status (2026-12-10)

All tasks done. **T016** was closed on 2026-12-27: the replay to the real Wheel passed on
2026-12-22 (F1 Steering Wheel, `Specs/telemetry-relay-v1/verification.md`, R1.1), and the
owner unplugged and replugged the Wheelbase during the live feed on 2026-12-26 and it kept
working. The time to resume (SC-005, 2 s) was not measured. 438 tests passed on 2026-12-10.
Measured:

- SC-001: p95 0.11 ms per packet, worst 19.5 ms (once, at a lap change). The library
  lookup for the past-best reference (0.2-1.3 s) runs on a background thread live.
- SC-002: at least 30 FAST frames in every second of the reference race (109/s median: the race was recorded at the game's 120 Hz setting).
- SC-003: the recorder and the live service run as separate processes; the recorder
  wrote the same packets with and without forwarding, in three trials of an 8540-packet
  burst at ~70x the game's rate. The live service itself received every packet at
  1000 packets/s.
- SC-004: delta at the line on the reference race: 3 ms from the official difference.
- SC-006: replay produces identical bytes.

Deviation: the gap ahead is unavailable around a pit stop even where the game's
pit_status is still 0, because the game reports a 0 ms gap there (seen in feature 003).
