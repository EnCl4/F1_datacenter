# Implementation: What Comes Next

The only place in this repo that says what comes next. Finished work is in [`CHANGELOG.md`](CHANGELOG.md) and [`specs/`](specs/README.md).

## Next version (v0.4)

The gaps and places of the other cars, and the live page and the wheel for Assetto Corsa (#10).

Small fix: a drive in which the car never moved shows two empty charts on the Lap page. It should say that the lap has no charts.

## Pending checks

| Check | Needs | From |
|---|---|---|
| The Lap page opens in 1.2 s with 1,000 drives, the limit is 1 s. It takes 0.45 s with 53 drives, and was the same before 012 | a library of several hundred drives | 008 Q1, 012 Q5 |
| A deleted drive takes 1.03 s to disappear in a library with both games, the limit is 1 s. Sometimes it takes 1.3 to 4.9 s, which also happened before 012 | a look at what the server and the PC do at that moment | 008 R12.3 |
| The live page says "not known" behind a real safety car (checked with a virtual one) | a race with a safety car | 010 R4.10 |
| The new name in Strategists: `CLAUDE.md`, `Implementation.md` and the speed test, where the command to record is now `rdc record` | `feature/speed-test` merged there | 011 R5.4 |
| The line of this project in the vault's `Standards/Version Control.md`: the name, and that it has `dev` | the open changes in that file committed | 011 R5.1 |
| The wheel's screen shows the old name while it waits for data | the next update of `WHL-FW` | 011 |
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

Version 0.2 (features 007–010, 2026-12-30) made it fast and gave it new pages, the choice of what is saved, and the live page.

Everything below isn't built yet:

| # | Feature | Area | Deferred in |
|---|---|---|---|
| 1 | Live data for other programs, and the plan of Strategists on the live page | live | specs 004, 010 |
| 3 | Race and strategy analysis | analysis | README roadmap; overlaps with Strategists |
| 4 | Setup notebook: own names and notes | data + analysis | README roadmap; the setups themselves are in 008 |
| 5 | Rivals' telemetry and analysis | data + analysis | specs 001, 002, 003 |
| 6 | Joining the sessions of a race weekend | data | spec 006 |
| 7 | Saved comparisons | analysis | spec 002 |
| 8 | Vertical forces and elevation | analysis | spec 002 |
| 9 | Automatic raw-log pruning | data | plan 001 *Deferred by design* |
| 10 | Other games: the rest of Assetto Corsa, iRacing, F1 24 and 25 | capture + wire + live | spec 001, 012; owner, 2026-12-27 |
| 11 | Red flag on the wheel | live | spec 004 FR-022 |
| 12 | Penalty reasons on the wheel | live | owner, 2026-12-18 |
| 13 | More wheel data (damage, fuel mix, lap/sector times, pit window, rain) | live | owner, 2026-12-18 |
| 14 | Acting on wheel → PC messages | live | spec 004 FR-021 |
| 15 | Chip temperatures of the wheel | live + data | F1 Steering Wheel, 2026-12-26 |
| 18 | Safer check before an original recording is removed | data | spec 007 |
| 19 | **Bug:** closing the window can lose the last seconds of a recording | capture | spec 009; owner, 2026-12-28 and 2026-12-30: later |
| 20 | What a stop costs behind a safety car | live | spec 010 |
| 21 | New style: logo, colors, and a review of every page | app | owner, 2027-01-01 |

---

## 1. Live data for other programs

- **What**: the live state for Strategists and overlays, and the plan of Strategists as the first choice on the live page. The engineer can overwrite it there (constitution 1.5.0).
- **Why deferred**: Strategists has no live advice yet. The live page (010) is for this computer's browser only.
- **How it integrates**: `GET /api/live` (`api/routes/live.py`, `live/hub.py`) already sends every car. It has no promise yet that its messages stay the same. The plan has a field `by`, and `PlanBook.offer()` in `frontend/src/live/plan.ts` takes one from `strategists` without replacing the engineer's.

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
- **How it integrates**: `run_prune()` in `cli/prune.py` (`rdc prune --older-than 90d`) already does it and keeps starred sessions; it only needs calling after ingest, e.g. from the launcher.

## 10. Other games

- **What**: for Assetto Corsa: races, qualifying, hotlaps, time attacks and online sessions in the library, the gaps and places of the other cars, and the live page and the wheel. Then iRacing and newer F1 games.
- **Why deferred**: 012 was built from one recorded practice. Each other type of session needs a real recording first. How iRacing sends its data must be found out first.
- **How it integrates**: a type of session of Assetto Corsa appears once it is in `MEASURED_SESSIONS` (`ingest/ac/sessions.py`); its waiting recordings are then processed by themselves. The live page and the wheel read F1 23 packets in `LiveEngine.feed()`, and `Hub` (`live/hub.py`) says that Assetto Corsa isn't supported. For iRacing, `capture/memory.py` shows how a game without packets is recorded. For a newer F1 game, add a `wire/f1_2024/` package of codecs registered with `@register` (`wire/registry.py`), which dispatches on (packetFormat, packetId, packetVersion). Each codec must be tested against real bytes (constitution IV).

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

## 18. Safer check before an original recording is removed

- **What**: before the original of a compressed recording is removed, compare the full content instead of only its size, and make sure the copy is really on the disk.
- **Why deferred**: found while building 007, but it is older. It only matters if the power fails at that moment, or if a copy has the right size and wrong content.
- **How it integrates**: `compress_log` and `_verify` in `ingest/compress.py`: hash both while reading, and `os.fsync` the copy before `os.replace`.

## 19. The last seconds of a recording

- **What**: the recorder writes to the disk in blocks of 1 MB (about 3 s of driving), and the recorder window ends it by force. What is still in memory then is lost: up to 3 s, which can hold the time of the last lap if the window is closed right after the line. A drive that is followed by another one is complete.
- **Why deferred**: found while testing 009 on 2026-12-28, but it is as old as the recorder. The owner chose to fix it separately.
- **How it integrates**: `_stop_process(self._proc)` in `LauncherApp.on_close` (`launcher/app.py`) would first ask: start `rdc record` with a pipe as stdin, and let `cmd_record` (`cli/main.py`) call `recorder.stop()` when it reads "stop". An end of the pipe must not stop it, so that it goes on recording if the window crashes. Force only after 5 s. `src/rdc/capture/` needs no change.

## 20. What a stop costs behind a safety car

- **What**: the live page says "not known" for the place and the time lost while a safety car is out. A stop is much cheaper then, which is when a forecast would help most.
- **Why deferred**: no recording has a real safety car, so nothing could be measured (spec 010, R4.10).
- **How it integrates**: `stopLoss` and `rejoin` in `frontend/src/live/forecast.ts` return null while `safetyCarOut` is true. `Board` (`live/board.py`) leaves such stops out of the time lost.

## 21. New style

- **What**: a new logo and new colors for the whole app, from the documents and the palette that the owner brings, adapted so that every text stays readable in light and dark mode. Every page is reviewed. One agent builds it and another one reviews it, and the owner sees example pictures of the pages before the code.
- **Given by the owner, 2027-01-01**: two logos (for dark and for light backgrounds, kept outside the repo for now), the colors `#E11D2E`, `#F4F5F7` and `#121518`, and the fonts Chakra Petch and Inter. Changes are allowed, but the owner reviews them.
- **Measured**: `#E11D2E` is too dark for small text on the dark background (3.85:1, the limit is 4.5:1), so small red text needs a lighter red there and a darker one on light. The logos use another red, `#FA1C29`, and hold hidden data about where they come from, which has to be removed before they are in the repo. The fonts aren't on the PC, so they have to come with the app.
- **Example pictures liked by the owner, 2027-01-01**, for the pages and the live page of 013. Colors, dark / light: background `#121518` / `#F4F5F7`, boxes `#1B2025` / `#FFFFFF`, text `#F4F5F7` / `#121518`, quiet text `#9AA4AE` / `#4F5A65`, you `#FF4D5B` / `#D01528`, time gained `#62B5F5` / `#0B62A8`, time lost `#FFB020` / `#8F5400`, a line of `#E11D2E` above the header. Still to solve: the amber looks brown in light mode, the labels of the charts keep the old font, and numbers that change quickly need Inter, because the digits of Chakra Petch have different widths.
- **Why deferred**: only one feature is built at a time.
- **How it integrates**: all colors of the pages are the variables at the top of `frontend/src/theme.css`, and the logo is `frontend/src/parts/Logo.tsx`. The recorder window has its own list of colors in `src/rdc/launcher/question.py`. Pages built before it change with the variables.
