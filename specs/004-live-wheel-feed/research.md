# Phase 0 Research: Live Wheel Feed

**Feature**: `004-live-wheel-feed` | **Date**: 2026-12-10

## R1. Forwarding from the recorder: measured safe

**Decision**: the recorder's **writer thread** (never the receive loop) sends each datagram
to `127.0.0.1:20778` through a separate, non-blocking UDP socket. Any `OSError` is counted
and ignored. A forward port of 0 disables it.

**Evidence** (this PC, 2026-12-10): 20 000 sends of a 1 349-byte datagram with nobody
listening took **9.2 µs each** with **zero errors**. A separate capture socket received
normally afterwards. Windows reports the "port unreachable" condition only on the sending
socket's own receive calls, and the forwarding socket never receives. At ~360 packets/s the
cost is about 0.3% of one core.

This needs a narrow amendment to constitution principle II (NON-NEGOTIABLE). The owner
approved it on 2026-12-10, choosing it over the game's broadcast mode.

## R2. The live service is its own process

`f1dc live` listens on 20778, keeps the live state, and drives the serial port. The
launcher starts it with the recorder (FR-002) and stops it with the recorder. It reads the
derived store (past reference laps) **read-only** and never writes it (principle VII).

## R3. Live state reuses ingest's rules

Codecs, lap validity (`ingest.validity.evaluate`) and per-metre resampling
(`ingest.traces.TraceBuilder`) are reused, so a lap counts live by exactly the rule it
counts by afterwards (principle VI). The service decodes only what it needs: LapData,
CarTelemetry, CarStatus, CarDamage, Session and Event.

## R4. References and the delta

- **This session's best**: when a lap closes and counts, and is faster than the current
  reference, its live-built per-metre time trace becomes the reference.
- **Past best** (before any lap counts): the fastest counting lap in the derived store at
  the same `track_id`, with the same `assists_summary` and the same tyre type (dry or wet),
  whose trace exists.
- **Delta**: `current_lap_time − reference_time(lap_distance)`, with the reference
  interpolated at the exact distance. Unavailable when the distance is negative (before the
  line), when there is no reference, or when the reference has a gap at that point.
- **Predicted** = reference lap time + delta.

Verified at implementation by replaying the reference race (SC-004): at each lap's end the
delta must equal the official lap-time difference within 50 ms.

## R5. Serial link

- **pyserial**. Opened with `dtr=False, rts=False` *before* `open()`, so CH340/CP210x boards
  wired for auto-reset are not rebooted by the PC opening the port (spec edge case).
- **Detection**: the configured port, otherwise the single port whose USB vendor is a
  common ESP32 bridge: CH340 `1A86`, CP210x `10C4`, FTDI `0403`, Espressif native `303A`.
  This PC has a **CH340 on COM5**; COM2 is a legacy ACPI port and is ignored.
  *Note (2026-12-18):* the F1 Steering Wheel connects through the Wheelbase's STM32 native
  CDC, vendor `0483`, which this list does not include. The owner sets that port in the
  configuration; auto-detect is unchanged.
  *Replaced (2026-12-22):* [feature 005](../005-wheelbase-port-detection/spec.md) detects
  only the Wheelbase, by USB ID `0483:F1DC`.
- **Never queue**: `write_timeout=0`; if the OS output buffer already holds more than two
  frames, the new frame is dropped and counted (FR-010).
- **Reconnect**: any serial error closes the port; it is retried every second (SC-005).
- **Wheel → PC**: a reader thread decodes incoming frames and logs them.

## R6. Rates

FAST frames are emitted on each CarTelemetry packet, so their rate is the game's send-rate
setting: ~60/s at 60 Hz, ~110/s at 120 Hz (109/s median on the reference race, which was
recorded at 120 Hz). CAR frames go at 5/s, SESSION frames on change and every 2 s. At
120 Hz: 41 B x 109 + 62 B x 5 + 38 B x 0.5 = ~4.8 KB/s, about 42% of 115200 baud; at 60 Hz
about 2.8 KB/s.

## R7. Gaps and trends

- Gap ahead: the player's `deltaToCarInFront`. Gap behind: the `deltaToCarInFront` of the
  car at position + 1, which LapData carries for every car.
- Trend: the slope over the last 5 s; ±0.05 s/5 s is "stable".
- Unavailable when leading or last, when the gap is 0 (the pit lane, found in feature
  003), and outside races.

## R8. Tyre status windows

F1 23 does not publish its tyre windows. Defaults judge the **core** temperature: dry
compounds 85–110 °C, intermediate 60–95 °C, wet 45–80 °C. These are starting points,
editable in `C:\F1Data\wheel.json` (FR-016). The owner's real race ran its soft cores at
95–107 °C.

## R9. Replay

`f1dc wheel replay <recording>` feeds a raw log through the same live engine at the
original pace, using each record's receive timestamp, to a serial port or to the
inspector. Since it reuses the live code path, replay *is* the live behaviour (SC-006).

## R10. Model assignment

| Model | Work |
|---|---|
| Haiku (H1) | Frame codec and CRC from the contract; `f1dc wheel example`; codec tests |
| Sonnet (S1) | Inspector view, launcher wheel status, README section |
| Opus | Amendment, recorder forwarding, live engine, delta, serial link, replay, verification |
