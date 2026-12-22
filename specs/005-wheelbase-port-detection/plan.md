# Implementation Plan: Wheelbase Port Detection

**Branch**: `005-wheelbase-port-detection` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

`list_candidate_ports()` marks a port as the Wheelbase only when both USB numbers match.
`detect_port()` returns the configured port, else the single Wheelbase, else no port and the
reason. The launcher shows that reason when several Wheelbases are found.

## Decisions

| # | Decision | Alternative | Why |
|---|---|---|---|
| R1 | Match `0483:F1DC` | Vendor `0483` alone | The vendor covers every ST device, ST-Link included |
| R2 | Remove ESP32 auto-detection | Keep it as a fallback | The link searches again only after a disconnect. A fallback chosen while the Wheelbase resets would keep the wrong board |
| R3 | Pass the reason in the existing status `detail` | A new link state | The status file's shape stays the same |

## Constitution Check

**PASS.** Capture, parsers, raw logs, ingest and lap comparison are untouched. No new
dependency: pyserial already reports the USB numbers.

## Files

```text
src/f1dc/live/link.py                     # identity, detection
src/f1dc/launcher/app.py                  # wheel line
src/f1dc/cli/main.py                      # `f1dc wheel ports`
tests/unit/test_live_link.py
tests/unit/test_launcher_wheel_status.py
README.md, docs/wheel-packets.txt         # connection text
specs/004-live-wheel-feed/                # notes pointing here
```
