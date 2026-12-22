---
description: "Task list for feature 005 — Wheelbase Port Detection"
---

# Tasks: Wheelbase Port Detection

**Input**: [plan.md](./plan.md) · [spec.md](./spec.md)

- [x] T001 [US1] {sonnet} `live/link.py`: recognise `0483:F1DC`, drop ESP32 detection; tests for FR-001 to FR-004
- [x] T002 [US2] {haiku} `launcher/app.py`: show the several-Wheelbases reason; test for FR-005
- [x] T003 [US1] {haiku} `cli/main.py`: mark the Wheelbase in `f1dc wheel ports` (FR-006)
- [x] T004 {haiku} README, `docs/wheel-packets.txt` and the feature 004 notes
- [x] T005 {opus} Real Wheelbase: detection (SC-001) and accepted frames (SC-003)

## Status (2026-12-22)

468 tests pass; 22 are skipped because they need the full capture (`--raw`). Measured on the
real Wheelbase (COM6, `0483:F1DC`), with no port configured:

- SC-001: `f1dc live` connected on the first attempt; the launcher line reads
  "connected on COM6".
- SC-003: 212 frames sent through the detected port, 212 counted as valid by the Wheelbase;
  0 CRC errors, 0 dropped.

Covered by unit tests only, not with real devices: two Wheelbases, an ESP32 or ST-Link
plugged in, and a Wheelbase that returns on another port. The Wheelbase reported its radio
link as lost during the test, so the display in the Wheel was not checked.
