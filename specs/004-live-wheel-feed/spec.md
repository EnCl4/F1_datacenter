# Feature Specification: Live Wheel Feed

**Feature Branch**: `004-live-wheel-feed`

**Created**: 2026-12-10

**Status**: Implemented

**Input**: The owner is building a sim-racing steering wheel, an ESP32 driving a TFT screen
and connected to the PC by USB cable, and wants live data on its screen while driving. The
firmware will be written later by the owner; this feature only has to **stream the data
over the serial port**. The screen should show the basics (gear, speed, revs, position,
lap), a live delta to the best lap with a predicted lap time, tyres, fuel and battery,
and race gaps. Decided with the owner: the recorder forwards the game's packets to the
live service (rather than the game's broadcast mode).

**Context**: This is the first feature that works **while driving**. Every earlier feature
analyses sessions afterwards. A planned AI race engineer would later consume the same live
data; it is deferred by the owner and out of scope here.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The Basics on the Wheel (Priority: P1)

With the wheel plugged in and the recorder started, the wheel receives a continuous stream
of the essentials: gear, speed, engine revs and shift-light level, DRS and pit-limiter
state, position, current lap and lap count, and current lap time. It starts when the
recorder starts, with no extra step, and it survives the wheel being unplugged and plugged
back in.

**Why this priority**: Without a dependable stream of the basics there is nothing to build
the rest on, and it is what the firmware will be written against first.

**Independent Test**: With the recorder running and a session in progress (or a recording
being replayed), connect a serial reader to the wheel's port and confirm frames arrive at
the stated rate with values matching the game.

**Acceptance Scenarios**:

1. **Given** the wheel is connected, **When** the recorder starts and a session begins,
   **Then** basic frames arrive on the wheel's serial port at a steady high rate.
2. **Given** frames are flowing, **When** the driver changes gear, **Then** the new gear
   reaches the wheel quickly enough to be imperceptible.
3. **Given** the wheel is unplugged mid-session, **When** it is plugged back in, **Then**
   the stream resumes by itself within a couple of seconds.
4. **Given** no wheel is connected, **When** the recorder runs, **Then** recording is
   unaffected and the launcher says the wheel is not connected.
5. **Given** the driver is in the menus, **When** no session is active, **Then** the wheel
   receives a clear "no session" state rather than stale numbers.

---

### User Story 2 - Live Delta and Predicted Lap Time (Priority: P2)

While driving, the wheel shows how far ahead or behind the driver is against a reference
lap at this exact point of the track, and the lap time that delta predicts. The reference
is the best lap of the current session once one exists, and before that the driver's best
comparable lap at this circuit from earlier sessions. The wheel is told which reference is
in use.

**Why this priority**: This is the one thing the game cannot provide and only this system
can, because it holds per-metre traces of the driver's past laps (feature 002).

**Independent Test**: Replay the reference Interlagos race and confirm that, as each lap
ends, the live delta equals the difference between that lap's time and the reference lap's
time, and the predicted lap time equals the actual lap time.

**Acceptance Scenarios**:

1. **Given** a session with a completed counting lap, **When** the driver is on a later
   lap, **Then** the delta to that best lap is shown continuously around the lap.
2. **Given** a new session at a circuit the driver has raced before, **When** no lap of
   this session has counted yet, **Then** the delta uses the best comparable lap from past
   sessions, and the wheel is told so.
3. **Given** no reference exists at all, **When** the driver laps, **Then** the delta is
   reported as unavailable, never as zero.
4. **Given** a lap that will not count (pit lane, invalidated, off track), **When** it is
   driven, **Then** the delta still shows, marked as a non-counting lap.
5. **Given** the driver sets a new best lap, **When** the next lap starts, **Then** the
   delta switches to that new lap as reference.

---

### User Story 3 - Tyres, Fuel and Battery (Priority: P3)

The wheel shows tyre temperatures for each wheel (inner first, the one that matters for
grip, then surface) with a simple status
(cold, in range or hot), tyre wear, fuel remaining in laps, battery charge, and the
current ERS mode.

**Why this priority**: These decide how the driver manages the race. They change slowly,
so they need far less bandwidth than the basics.

**Independent Test**: Replay the reference race and confirm the front inner temperatures
reach 105–107 °C on lap 3 and the battery falls from about 3.9 MJ to under 0.2 MJ, as
measured in feature 003.

**Acceptance Scenarios**:

1. **Given** a session, **When** the wheel receives car-state frames, **Then** each wheel's
   temperatures, wear and status are labelled by wheel.
2. **Given** a tyre outside its configured range, **When** it is reported, **Then** its
   status says cold or hot.
3. **Given** fuel and battery are being used, **When** frames arrive, **Then** fuel laps
   remaining, battery charge and ERS mode are current.

---

### User Story 4 - Race Gaps (Priority: P4)

In a race, the wheel shows the gap to the car ahead and to the car behind, and whether
each gap is shrinking or growing.

**Why this priority**: It is the information a driver asks the pit wall for most, but it
only matters in races, so it comes after the data every session uses.

**Independent Test**: Replay the reference race and confirm the gap ahead at the end of
lap 2 is about 0.55 s and that position changes after the pit stop are reflected.

**Acceptance Scenarios**:

1. **Given** a race, **When** cars are ahead and behind, **Then** both gaps are sent.
2. **Given** a gap is changing, **When** frames arrive, **Then** its trend (closing or
   growing) is sent.
3. **Given** the driver leads or runs last, **When** frames arrive, **Then** the missing
   gap is marked unavailable, never as zero.
4. **Given** the driver is in the pit lane, **When** frames arrive, **Then** gaps are marked
   unavailable rather than misleading.

---

### User Story 5 - Build the Firmware Without the Game (Priority: P5)

The owner will write the ESP32 firmware later, on their own. They get a complete written
description of the serial format, a way to stream any past recording into the wheel's
port exactly as it happened, and a way to see on the PC what is being sent.

**Why this priority**: The owner's firmware work depends on it, but it is built on top of
the stream the earlier stories produce.

**Independent Test**: Following only the written format description, decode a captured
stream and get the same values the PC tool reports.

**Acceptance Scenarios**:

1. **Given** the format description alone, **When** a developer implements a decoder,
   **Then** they can decode every frame type without reading this project's code.
2. **Given** a past recording, **When** it is replayed to the wheel's port, **Then** the
   frames match what would have been sent live, at the original pace.
3. **Given** replay or live streaming, **When** the owner runs the inspector, **Then** they
   see the decoded frames as they are sent.
4. **Given** the format changes in future, **When** old firmware receives new frames,
   **Then** it can tell from a version number that it does not understand them.
5. **Given** the wheel sends something back (such as a button press), **When** it arrives,
   **Then** it is received and logged; acting on it is left to future features.

---

### Edge Cases

- **Opening the port resets the ESP32.** Many ESP32 boards reboot when a program opens
  their serial port. The stream must not depend on the wheel being ready at the instant
  the port opens.
- **Another program holds the port** (for example the firmware tool's serial monitor).
  Report it clearly and keep retrying; never affect recording.
- **The wheel is slower than the stream.** Frames must be dropped, never queued without
  limit: an old frame is worth nothing.
- **The live service crashes or is not running.** Recording must continue unaffected; the
  recorder's forwarding must never wait for anyone.
- **Session restart, flashback, a new session.** The delta, lap and reference must follow
  the session the driver is actually in.
- **Lap 1 from the grid** starts before the line; the delta must not show nonsense there.
- **The pit lap** leaves the racing line; its delta is shown but marked non-counting.
- **A circuit never driven before** has no reference until a lap counts.
- **A reference from different conditions** (other assists, wet tyres). The past reference
  must be comparable (constitution principle VI); otherwise there is no past reference.
- **Corrupt or partial bytes on the line.** The wheel must be able to detect them and
  resynchronise at the next frame.
- **Packet loss** from the game: values hold their last known state, and the frame says
  how fresh they are.

## Requirements *(mandatory)*

### Functional Requirements

#### Feed and lifecycle

- **FR-001**: The recorder MUST forward every packet it receives to the live service on
  the same PC, without ever slowing or blocking capture, and MUST keep recording if the
  live service is absent or fails.
- **FR-002**: The live service MUST start and stop with the recorder from the same single
  action, with no extra step for the driver.
- **FR-003**: The launcher MUST show whether the wheel is connected and receiving.
- **FR-004**: The live service MUST find the wheel's port by configuration or
  automatically, reconnect after the wheel is unplugged and replugged, and report a port
  held by another program. *(Detection: replaced by feature 005, 2026-12-22.)*

#### Frames

- **FR-005**: Basic driving data MUST be sent at least 30 times per second, and car state
  (tyres, fuel, battery, gaps) at least 4 times per second.
- **FR-006**: Every frame MUST carry a start marker, a format version, its type, its
  length and an integrity check, so a receiver can detect corruption and resynchronise.
- **FR-007**: Every frame MUST say whether a session is active and how fresh its data is.
- **FR-008**: Values that are not available MUST be sent as explicitly unavailable,
  never as a plausible number such as zero.
- **FR-009**: Per-wheel values MUST be labelled by wheel, in a documented fixed order.
- **FR-010**: When the wheel cannot keep up, frames MUST be dropped rather than queued.

#### Content

- **FR-011**: Basic frames MUST carry gear, speed, engine revs, shift-light level, DRS
  state, pit-limiter state, position, current lap, total laps and current lap time.
- **FR-012**: The live delta MUST be computed against the reference at the same track
  distance, using the per-metre traces from feature 002.
- **FR-013**: The reference MUST be the best counting lap of the current session; until
  one exists, the best comparable counting lap at this circuit from past sessions; and
  otherwise none. Frames MUST say which.
- **FR-014**: The predicted lap time MUST be the reference lap time plus the current delta.
- **FR-015**: Car-state frames MUST carry, per wheel, tyre inner and surface temperature,
  wear and a temperature status; plus fuel laps remaining, battery charge and ERS mode.
- **FR-016**: Tyre temperature ranges used for the status MUST be configurable.
- **FR-017**: In races, frames MUST carry the gap to the car ahead and behind and the trend
  of each.
- **FR-022** *(added 2026-12-11 at the owner's request)*: Basic frames MUST carry the race
  flag the game shows the driver's car (green, blue, yellow), the safety-car state (safety
  car, virtual safety car, formation lap) and, when a marshal zone ahead is yellow, the
  distance to it. Red flags are out of scope until a recording contains one.
- **FR-023** *(added 2026-12-18 at the owner's request)*: Frames MUST carry the front brake
  bias (at the basics rate, so a change shows at once), the engine temperature, and the
  driver's race-control counters: warnings, corner-cutting warnings, time penalties in
  seconds, and unserved drive-through and stop-go penalties. Counters only: the reason
  for a penalty is not sent.

#### Firmware support

- **FR-018**: The serial format MUST be fully described in a document a firmware developer
  can implement from without reading this project's code, including a worked example
  frame.
- **FR-019**: Users MUST be able to replay any past recording to the wheel's port at its
  original pace.
- **FR-020**: Users MUST be able to see decoded outgoing frames on the PC.
- **FR-021**: The format MUST reserve messages from the wheel to the PC; received messages
  MUST be logged.

### Key Entities

- **Live State**: the current picture of the driver's car and session, updated as packets
  arrive.
- **Reference Lap**: the lap the delta is measured against, with its origin (this session
  or a past one).
- **Frame**: one serial message to the wheel. Basic frames are frequent; car-state frames
  are slower.
- **Wheel Link**: the connection to the wheel: which port, whether connected, frames sent
  and dropped.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: From the game's packet arriving to its frame being written to the serial
  port takes under 20 ms for 95% of frames.
- **SC-002**: Basic frames arrive at 30 per second or more, sustained over a whole race.
- **SC-003**: Running the live service, or crashing it, changes the recorder's measured
  packet loss by nothing.
- **SC-004**: When replaying the reference race, the live delta at the end of each lap
  matches the official lap-time difference to the reference within 50 ms.
- **SC-005**: After the wheel is replugged, frames resume within 2 seconds.
- **SC-006**: Replaying the same recording twice produces the same frame contents.
- **SC-007**: A decoder written only from the format document decodes 100% of the frames
  in a captured stream.

## Assumptions

- **Wheel hardware**: an ESP32 with a TFT on USB serial. Firmware is out of scope and will
  be written by the owner.
  *Clarified 2026-12-18:* in the owner's F1 Steering Wheel the PC opens the **Wheelbase's**
  USB CDC port (STM32F446, `WB-MCU`), and the Wheelbase relays every frame unchanged over
  its ESP-NOW radio to the ESP32 + TFT in the Wheel (the Wheel has no USB to the PC: its
  quick release carries 12 V only). Nothing changes on the PC side, but the Wheel receives
  only the newest frame of each type at 30–60 per second, which still meets SC-002.
- **One wheel, one PC.** The live service and recorder run on the gaming PC.
- **The player's car only**, except for the gaps to the cars directly ahead and behind.
- **"Comparable" past reference** means the same circuit, the same assists and the same
  tyre type (dry against wet); principle VI.
- **Tyre temperature ranges** default to sensible values per compound and can be changed;
  F1 23 does not publish its exact windows.
- **No race engineer and no live web page.** A live-data API for the deferred engineer is
  out of scope; messages from the wheel are only logged.
- **The recorder forwards packets**, as the owner chose over the game's broadcast mode.
  This needs a narrow amendment to constitution principle II, approved by the owner on
  2026-12-10 (see plan.md).
