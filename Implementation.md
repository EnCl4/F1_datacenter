# Implementation: What Comes Next

The only place in this repo that says what comes next. Finished work is in [`CHANGELOG.md`](CHANGELOG.md) and [`specs/`](specs/README.md).

## Next version (v0.2)

1. **009 Record button** (#17): all documents approved on 2026-12-28, being built.
2. **Live page**: its own spec, after 009.
3. **Time difference on the wheel**: `live/reference.py` picks the best past lap at the circuit without looking at the car type, so it can compare with a lap of another car. It also takes the row of a trace for its metre. Found while building 008, which doesn't change `live/`.

## Pending checks (v0.1)

| Check | Needs | From |
|---|---|---|
| Quickstart scenarios 1–4, then all 9 | the game running | 001 T043, T087 |
| Frame loss below 0.1 % (the vault map lists 0.205 % as the baseline) | a new recording | 001 SC-002 |

## Moved to other projects

| Idea | Now in |
|---|---|
| AI race engineer (voice both ways) | **Strategists** (`C:\Projects\Strategists`), its own project since 2026-12-21. This repo stays the recorder and data source (#1) |

---

# Backlog: Deferred Ideas

This part is a **living backlog of ideas we deliberately deferred**. It is not a TODO list of bugs or polish. Each entry describes a capability we chose *not* to build in the current version, and it exists so that future work can be done without losing the original design intent.

**How to use this file**

- Each entry captures three things:
    1. **What** the feature is.
    2. **Why** we deferred it (the reasoning at the time of the first design).
    3. **How it integrates** - The exact seam / hook in the *current* code where the feature will attach when we build it. This is the important part: it lets a future reader understand how the first version was designed to accept this feature later.
- When a feature is actually implemented, **delete its entry** from the backlog.
    The backlog should only ever contain things that are *not yet built*. It shrinks over time.
- Keep entries concrete. Name the module, function, data field, or endpoint the feature plugs into, not an abstract description.

> Status marker: The scope of version 0.1 (features 001–006, 2026-09-04 to 2026-12-27) was: record every F1 23 session losslessly, analyse the driver's own laps against comparable laps, and feed the steering wheel live over USB serial.

Everything below is out of the scope of v0.1:

| # | Feature | Area | Deferred in |
|---|---|---|---|
| 1 | Live data API / live web page | live | spec 004 assumptions |
| 3 | Race and strategy analysis | analysis | README roadmap; overlaps with Strategists |
| 4 | Setup notebook: own names and notes | data + analysis | README roadmap; the setups themselves are in 008 |
| 5 | Rivals' telemetry and analysis | data + analysis | specs 001, 002, 003 |
| 6 | Joining the sessions of a race weekend | data | spec 006 |
| 7 | Saved comparisons | analysis | spec 002 |
| 8 | Vertical forces and elevation | analysis | spec 002 |
| 9 | Automatic raw-log pruning | data | plan 001 *Deferred by design* |
| 10 | Other game titles (F1 24, F1 25) | wire | spec 001 |
| 11 | Red flag on the wheel | live | spec 004 FR-022 |
| 12 | Penalty reasons on the wheel | live | owner, 2026-12-18 |
| 13 | More wheel data (damage, fuel mix, lap/sector times, pit window, rain) | live | owner, 2026-12-18 |
| 14 | Acting on wheel → PC messages | live | spec 004 FR-021 |
| 15 | Chip temperatures of the wheel | live + data | F1 Steering Wheel, 2026-12-26 |
| 16 | Rename the project to Racing Data Center | all | owner, 2026-12-27 |
| 17 | Record button in the recorder window | capture | owner, 2026-12-27 |
| 18 | Safer check before an original recording is removed | data | spec 007 |
| 19 | **Bug:** closing the window can lose the last seconds of a recording | capture | spec 009; owner, 2026-12-28: later, separately |

---

## 1. Live data API / live web page

- **What**: the live state over a local API or a browser page, for Strategists, a second screen or overlays. Strategists needs the rivals included.
- **Why deferred**: spec 004 kept the live service to the wheel only. Strategists, its main consumer, is still at its speed test and needs live data only from its live-race step on.
- **How it integrates**: `FrameScheduler` (`live/service.py`) takes any `sink`, and `LiveService.status()` already writes `live-status.json` once a second. A live endpoint would be a read-only route next to `api/routes/`, reading from the live service rather than the derived store. The UI stays read-only (constitution, *Technology Constraints*).

## 3. Race and strategy analysis

- **What**: tyre degradation per stint, pit-stop timing and undercut / overcut checks, and the game's pit window against what the driver did.
- **Why deferred**: out of v0.1; it builds on stints and wear, which landed in 003. Strategists now plans a strategy engine, so decide first what stays here: looking back at a finished race, or nothing.
- **How it integrates**: stints (`STINTS_FILE`), per-lap wear and compound (`LAPS_FILE`: `tyre_wear_*`, `tyre_visual_compound`), rivals' lap history (`FIELD_LAPS_FILE`) and tyre sets (`TYRE_SETS_FILE`). The pit window is already decoded and unused: `SessionData.pit_stop_window_ideal_lap` / `pit_stop_window_latest_lap` (`wire/f1_2023/session.py`).

## 4. Setup notebook

- **What**: your own notes and names for setups, and setups of other games. The setup of each lap is stored and compared since 008.
- **Why deferred**: 008 shows what the game sends; writing notes needs a place for the driver's own text, which the library doesn't have.
- **How it integrates**: `analysis/library.py` lists the setups with the `setup_id` made from their values, and `frontend/src/pages/car/setups.ts` names them A, B, C. A note would be kept by `setup_id`, outside `derived/`, because that folder can be rebuilt.

## 5. Rivals' telemetry and analysis

- **What**: other cars' traces (speed, lines) compared with the driver's, not just their lap times.
- **Why deferred**: v0.1 covers the driver's own car (specs 001, 002, 003); rivals get lap history only.
- **How it integrates**: raw logs keep all 22 cars. Every per-car codec has `decode_car(buf, index)`, so `TraceBuilder` (`ingest/traces.py`) can run once per car index instead of only `session.player_index`. Store under a new file in `store/layout.py`, next to `FIELD_LAPS_FILE`.

## 6. Joining the sessions of a race weekend

- **What**: practice, qualifying and race of one weekend shown together.
- **Why deferred**: spec 006 joined the parts of one session only.
- **How it integrates**: `SessionData.weekend_link_identifier` and `session_link_identifier` are decoded but not stored. Add them to `SESSION_FILE`, then group by them in `store/catalog.py` `list_sessions()`.

## 7. Saved comparisons

- **What**: bookmark a lap comparison and reopen it later.
- **Why deferred**: spec 002, comparisons are viewed, not saved.
- **How it integrates**: a comparison is fully described by its URL (`compare(paths, lap_text, reference_text)` in `analysis/compare.py`), so a bookmark list can live in the browser. Saving on the server would need a constitution amendment, because the UI is read-only except for one confirmed delete.

## 8. Vertical forces and elevation

- **What**: vertical g (kerbs, bumps) on the charts and elevation on the circuit map.
- **Why deferred**: spec 002 charts cornering and braking forces only, with a flat top-down map.
- **How it integrates**: the Motion packet already gives `g_force_vertical` and `world_position_y` (`wire/f1_2023/motion.py`). Add them to `EXTRA_CONTINUOUS` in `ingest/traces.py` so they land on the one-metre grid.

## 9. Automatic raw-log pruning

- **What**: delete raw logs older than the retention window (90 days) automatically.
- **Why deferred**: plan 001 shipped pruning disabled so that features 002 and 003 could re-ingest old recordings. Both have landed, so this now only needs the owner's decision.
- **How it integrates**: `run_prune()` in `cli/prune.py` (`f1dc prune --older-than 90d`) already does it and keeps starred sessions; it only needs calling after ingest, e.g. from the launcher.

## 10. Other game titles (F1 24, F1 25)

- **What**: record and analyse newer games.
- **Why deferred**: v0.1 targets F1 23 only (spec 001); the design must not prevent other titles (constitution III).
- **How it integrates**: add a `wire/f1_2024/` package of codecs registered with `@register` (`wire/registry.py`), which dispatches on (packetFormat, packetId, packetVersion). Each codec must be tested against real bytes (constitution IV).

## 11. Red flag on the wheel

- **What**: show a red flag on the wheel.
- **Why deferred**: F1 23 signals it only through the `RDFL` event, and no recording has one to verify against (spec 004 FR-022).
- **How it integrates**: add `elif pid == 3` to `LiveEngine.feed()` (it ignores events today) and append a field to `FastFrame` (`live/frames.py`): fields are only ever appended (protocol rule 6). Verify on a recording that contains a red flag first.

## 12. Penalty reasons on the wheel

- **What**: show why a penalty was given ("corner cutting", "pit lane speeding"), as a pop-up.
- **Why deferred**: the owner wants counters only (2026-12-18). Also, only two penalty codes are confirmed so far (`PENALTY_TYPES`, `INFRINGEMENTS` in `ingest/car.py`).
- **How it integrates**: the `PENA` event is already decoded by `EventData.parsed()` (`wire/f1_2023/event.py`). Handle it in `LiveEngine.feed()` and send a new frame type 0x04; unknown types are skipped by receivers.

## 13. More wheel data

- **What**: car damage (wings, floor, faults), fuel mix, last / best lap and sector times, pit window, rain forecast.
- **Why deferred**: offered on 2026-12-18; the owner chose engine temperature only.
- **How it integrates**: append fields to `CarFrame` or `FastFrame` (`live/frames.py`). Damage is already decoded in `LiveEngine` (`self.damage`); fuel mix is `CarStatusData.fuel_mix`; lap times are in `LapData` and `LiveEngine.laps_completed`; the pit window is in `SessionData`. The forecast is skipped as `448x` in `SessionCodec.BODY` and needs a decoder like `decode_marshal_zones()`.

## 14. Acting on wheel → PC messages

- **What**: wheel buttons that do something on the PC (push-to-talk, mark a lap), and a message type for the wheel to send plot variables (vault open point).
- **Why deferred**: spec 004 FR-021 reserved types 0x80–0xFF and only logs them.
- **How it integrates**: `SerialLink.on_message` (`live/link.py`) receives every decoded wheel frame; `StreamDecoder` (`live/frames.py`) already decodes them. Give the live service a handler instead of the logging default.

## 15. Chip temperatures of the wheel

- **What**: the recorder window shows the temperatures of the wheel's four processors as a live graph, saves them with the race, and the library shows them on the session page. Planned there as `007-chip-temperatures`; the number is not reserved.
- **Why deferred**: the firmware part was put aside by the owner on 2026-12-26 (F1 Steering Wheel, `Specs/chip-temps-v1/`), and nothing arrives without it.
- **How it integrates**: the Wheelbase sends a text line such as `temp wb=41.2 rf=36.4 whl=58.9 io=--` every 5 s in a LOG frame (0x82), which already reaches `SerialLink.on_message` (`live/link.py`).

## 16. Rename the project to Racing Data Center

- **What**: use the new name everywhere: the repository and its folder, the `f1dc` package and command, the documents and the SysDev vault.
- **Why deferred**: the owner decided on 2026-12-27 that only what the app shows changes for now (spec 008), and asked to be reminded of the rest.
- **How it integrates**: best done before Assetto Corsa support, because the current name says F1. The vault part needs an approved proposal, and F1 Steering Wheel and Strategists refer to this project by its current name. The library in `C:\F1Data` can stay where it is.

## 17. Record button in the recorder window

- **What**: a button that stops and starts saving while the wheel keeps getting its live data. Today opening the window starts the recording and closing it stops both.
- **Why deferred**: it changes the recorder, so it needs its own spec. The owner decided on 2026-12-27 that saving is on when the window opens, because a session that isn't recorded can't be recovered, and the button turns it off.
- **How it integrates**: the recorder already forwards every datagram to the live service (`Recorder._forward_datagram` in `capture/recorder.py`), apart from writing it. Not saving on purpose needs a constitution amendment (principle I, non-negotiable). The summary after a drive (spec 008, R4.6) would then open when the button is pressed.

## 18. Safer check before an original recording is removed

- **What**: before the original of a compressed recording is removed, compare the full content instead of only its size, and make sure the copy is really on the disk.
- **Why deferred**: found while building 007, but it is older. It only matters if the power fails at that moment, or if a copy has the right size and wrong content.
- **How it integrates**: `compress_log` and `_verify` in `ingest/compress.py`: hash both while reading, and `os.fsync` the copy before `os.replace`.

## 19. The last seconds of a recording

- **What**: the recorder writes to the disk in blocks of 1 MB (about 3 s of driving), and the recorder window ends it by force. What is still in memory then is lost: up to 3 s, which can hold the time of the last lap if the window is closed right after the line. A drive that is followed by another one is complete.
- **Why deferred**: found while testing 009 on 2026-12-28, but it is as old as the recorder. The owner chose to fix it separately.
- **How it integrates**: `_stop_process(self._proc)` in `LauncherApp.on_close` (`launcher/app.py`) would first ask: start `f1dc record` with a pipe as stdin, and let `cmd_record` (`cli/main.py`) call `recorder.stop()` when it reads "stop". An end of the pipe must not stop it, so that it goes on recording if the window crashes. Force only after 5 s. `src/f1dc/capture/` needs no change.
