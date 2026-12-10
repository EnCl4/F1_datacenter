# Implementation Plan: Live Wheel Feed

**Branch**: `004-live-wheel-feed` | **Date**: 2026-12-10 | **Spec**: [spec.md](./spec.md)

## Summary

```text
F1 23 ──UDP 20777──▶ recorder ──raw log (unchanged)
                        │ writer thread: non-blocking forward (R1)
                        ▼
                  UDP 127.0.0.1:20778
                        ▼
                f1dc live  (own process)
                  ├ live engine: codecs + ingest's validity and resampling (R3)
                  ├ reference: this session's best, else past best (read-only store) (R4)
                  ├ scheduler: FAST per telemetry frame · CAR 5/s · SESSION on change
                  └ serial link: DTR/RTS low, drop-not-queue, auto-reconnect (R5)
                        ▼
                  USB serial ──▶ ESP32 wheel     (format: contracts/serial-protocol.md)

f1dc wheel replay <log> ── same engine, original pace ──▶ serial or inspector
```

## Technical Context

Python 3.13. Adds **pyserial**, used only by `f1dc live` (never by `capture/`). No frontend
changes. Targets: under 20 ms from packet to serial write (SC-001), at least 30 FAST
frames/s (SC-002), reconnect within 2 s (SC-005).

## Constitution Check — amended to v1.2.0

| # | Principle | Verdict | How |
|---|---|---|---|
| I | Raw capture authoritative | **PASS** | Raw logs unchanged; replay reads them read-only. |
| II | Capture path never blocks | **PASS under 1.2.0** | The forward runs in the writer thread, not the receive loop, through a non-blocking socket whose errors are swallowed (R1: 9.2 µs, 0 errors with no listener). Amended with owner approval 2026-12-10. |
| III | Dispatch by wire contract | **PASS** | Live decoding uses the same registry. |
| IV | Validated against real bytes | **PASS** | The forwarding cost is measured; the delta is tested by replaying the reference race (SC-004); the codec is pinned to its contract by tests. |
| V | Distance axis | **PASS** | The delta is measured by track distance against per-metre traces. |
| VI | No incomparable laps | **PASS** | Past references must share circuit, assists and tyre type; the counting rule is ingest's own. |
| VII | Ingest isolated | **PASS** | The live service only reads the derived store. |
| VIII | Data outside sync roots | **PASS** | `wheel.json` lives in the data directory. |
| Tech | UI read-only except deletion | **PASS** | No web routes are added. |

**No violations. Complexity Tracking is empty.**

## Project Structure

```text
src/f1dc/
├── capture/recorder.py      # + forward_port, writer-thread forward (stdlib only)
├── live/
│   ├── frames.py            # H1: codec + CRC, per contracts/serial-protocol.md
│   ├── engine.py            # live state, laps, reference, delta, gaps, tyre status
│   ├── reference.py         # past-best lookup (read-only)
│   ├── link.py              # serial link: detect, open low, drop, reconnect, read
│   ├── service.py           # UDP 20778 → engine → scheduler → link; live-status.json
│   ├── replay.py            # raw log → engine at original pace
│   └── config.py            # wheel.json: port, baud, tyre windows
├── launcher/app.py          # S1: starts `f1dc live` too; wheel status line
└── cli/main.py              # f1dc live · f1dc wheel {ports,replay,inspect,example}
docs/wheel-protocol.md       # the firmware-facing copy, with generated example bytes
```
