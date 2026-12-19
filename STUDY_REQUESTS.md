# STUDY_REQUESTS

<!--
╔══════════════════════════════════════════════════════════════════════════════╗
║  FOR THE AI WORKING ON THIS PROJECT: READ BEFORE WRITING HERE                ║
╚══════════════════════════════════════════════════════════════════════════════╝
This file is how this project tells Enzo's study vault what knowledge it needs.
A separate intake agent in C:\Studies reads it. You only WRITE here.

<project-slug> = F1DC

RULES
1. Design first. Always choose the solution a strong expert would choose,
   regardless of what Enzo currently knows. NEVER simplify a design because
   it needs knowledge he may not have. Log that knowledge here instead.
2. Do NOT read or use C:\Studies (his knowledge base). Do NOT guess his level.
   Just describe what the PROJECT needs.
3. One request = one piece of knowledge (a concept or technique, not a task).
   Good: "Extended Kalman filter". Bad: "Finish the navigation module".
4. Log three kinds of needs:
   - needed      → the current design uses it
   - alternative → a better option you considered but did not choose
                   (say why it's better and what it would unlock)
   - stretch     → state of the art / where this project could go next
5. Add new requests at the END. Never delete one. Never edit `status`
   (the intake agent sets it). You may add context to an open request.
6. Use the exact format below: one `### REQ-...` heading + the same bullet keys,
   in the same order. Keep each value on one line.

FIELDS (all required unless marked optional)
- id:        REQ-<project-slug>-<3-digit number>, increasing (REQ-gnc-001, REQ-gnc-002…)
- date:      YYYY-MM-DD
- status:    open   (always write "open"; the intake agent changes it)
- topic:     the knowledge, as a short noun phrase in English
- kind:      needed | alternative | stretch
- urgency:   blocking  (work can't continue properly without it)
             growth    (would make the project clearly better)
             curiosity (interesting, no pressure)
- depth:     core    = understand what it is and when to use it
             working = apply it to a standard problem without help
             deep    = derive it, adapt it, handle edge cases
- context:   where it shows up: file / module / decision (path or short reference)
- why:       1–2 sentences: what this knowledge enables in THIS project
- trigger:   what made it come up (a bug, a design review, a datasheet, a paper…)
- goal:      (optional) "At the end I can …": a concrete, checkable capability
- resources: (optional) links or references that would help
-->

## Requests

<!-- Add new requests below this line, using the same format. Delete REQ-example-001 when you add the first real one. -->

### REQ-F1DC-001 · UDP sockets and kernel receive buffers
- id: REQ-F1DC-001
- date: 2026-12-16
- status: received 2026-12-16
- topic: UDP datagram sockets and kernel receive buffers
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/capture/recorder.py · feature 001 R3 "SO_RCVBUF raised to 1 MB"
- why: The game sends each telemetry packet once over UDP; knowing where a datagram can be dropped between the game and recv() is what makes the recorder's loss metric trustworthy.
- trigger: feature 001 design review (a measured 79-frame gap in the calibration capture)
- goal: At the end I can explain every point where the OS drops a UDP datagram and size SO_RCVBUF from a measured packet rate and worst-case stall.

### REQ-F1DC-002 · Bounded producer-consumer queues and backpressure
- id: REQ-F1DC-002
- date: 2026-12-16
- status: received 2026-12-16
- topic: Bounded producer-consumer queues and backpressure
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/capture/recorder.py · feature 001 R3 "receive thread -> bounded queue -> writer thread"
- why: Decoupling socket reads from disk writes means a slow disk shows up as counted loss instead of silently stalling the socket loop.
- trigger: constitution principle II (the capture path never blocks)
- goal: At the end I can predict what happens when the queue fills and explain why the receive thread must never block on put().

### REQ-F1DC-003 · Python GIL: threads versus processes
- id: REQ-F1DC-003
- date: 2026-12-16
- status: received 2026-12-16
- topic: The Python GIL and when to use processes instead of threads
- kind: needed
- urgency: growth
- depth: core
- context: src/f1dc/launcher/app.py, src/f1dc/capture/recorder.py · feature 001 R2 "recorder and UI are separate processes"
- why: The recorder runs in its own process because GUI redraws in the same process can stall the socket loop through the GIL; the same reasoning applies to the live wheel service.
- trigger: feature 001 R2 design decision

### REQ-F1DC-004 · Binary packet layouts with struct
- id: REQ-F1DC-004
- date: 2026-12-16
- status: received 2026-12-16
- topic: Decoding packed binary structs (format strings, sizes, endianness)
- kind: needed
- urgency: growth
- depth: deep
- context: src/f1dc/wire/ · codec field sizes are asserted to sum to the wire size
- why: Every game packet is a packed little-endian C struct; supporting F1 24/25 means writing new codecs from the published spec and proving them against captured bytes.
- trigger: constitution principles III and IV (parsers selected by wire contract, validated on real bytes)
- goal: At the end I can turn a published packet specification into struct format strings, verify them against a capture, and spot packing or byte-order mistakes.

### REQ-F1DC-005 · Append-only length-prefixed logs
- id: REQ-F1DC-005
- date: 2026-12-16
- status: received 2026-12-16
- topic: Append-only, length-prefixed record logs
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/capture/rawlog.py · feature 001 R4 ".f1raw record format"
- why: The raw log is the system of record; framing records, detecting a truncated tail after a crash and replaying with stored timestamps keep every recording recoverable.
- trigger: constitution principle I (raw capture is immutable and authoritative)

### REQ-F1DC-006 · Zstandard compression
- id: REQ-F1DC-006
- date: 2026-12-16
- status: received 2026-12-16
- topic: Zstandard compression (levels, window size, dictionaries)
- kind: needed
- urgency: curiosity
- depth: core
- context: src/f1dc/ingest/compress.py · feature 001 R4 and R14 "compress after the session closes; 90-day raw retention"
- why: Raw logs are about 1.3 GB per hour and highly redundant; knowing what zstd levels and dictionaries buy tells how much retention the disk can afford.
- trigger: feature 001 storage budget

### REQ-F1DC-007 · Apache Parquet columnar format
- id: REQ-F1DC-007
- date: 2026-12-16
- status: received 2026-12-16
- topic: Apache Parquet columnar storage (row groups, encodings, compression)
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/store/, src/f1dc/ingest/ · feature 001 R10 "Parquet per session is the derived store"
- why: All derived data lives in Parquet; row groups, column encodings and float32 versus float64 decide file size and query speed for per-metre traces.
- trigger: feature 002 R6 storage estimate against the 50 MB/hour budget

### REQ-F1DC-008 · DuckDB embedded analytics over files
- id: REQ-F1DC-008
- date: 2026-12-16
- status: received 2026-12-16
- topic: DuckDB as an embedded analytical engine over Parquet files
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/store/catalog.py, src/f1dc/analysis/ · feature 001 R10 "DuckDB views over Parquet"
- why: The API and analysis read everything through DuckDB views; its execution model and single-writer rule explain why ingest writes files and the API only reads.
- trigger: feature 001 R10 storage decision

### REQ-F1DC-009 · Idempotent pipelines with atomic replace
- id: REQ-F1DC-009
- date: 2026-12-16
- status: received 2026-12-16
- topic: Idempotent batch pipelines (write to temp, atomic rename, versioned reprocessing)
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/ingest/pipeline.py · constitution principle VII and INGEST_VERSION re-ingest
- why: Re-running ingest must give identical results and never leave a half-written session, and bumping INGEST_VERSION must upgrade old recordings with no re-driving.
- trigger: constitution principle VII (ingest is idempotent, re-runnable and isolated)

### REQ-F1DC-010 · Crash-safe multi-step file operations
- id: REQ-F1DC-010
- date: 2026-12-16
- status: received 2026-12-16
- topic: Crash-safe multi-step file operations (lock files, stale locks, tombstones, rollback)
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/store/lock.py, src/f1dc/store/delete.py · feature 003 R7 "deleting a session safely"
- why: Session deletion and ingest must never interleave or half-complete, or a deleted session comes back; exclusive lock files and rename-as-tombstone give that, with Windows-specific traps.
- trigger: feature 003 R7 (on Windows, os.kill(pid, 0) terminates the process instead of probing it)

### REQ-F1DC-011 · Resampling irregular signals onto a uniform grid
- id: REQ-F1DC-011
- date: 2026-12-16
- status: received 2026-12-16
- topic: Resampling irregularly sampled signals onto a uniform grid
- kind: needed
- urgency: growth
- depth: deep
- context: src/f1dc/ingest/traces.py · feature 002 R5 "one-metre grid: linear interpolation, last value for discrete channels, 25 m gap rule"
- why: Every comparison chart and the live delta rest on this grid; interpolation error, hold-versus-interpolate and gap handling decide whether the 50 ms accuracy target (SC-002) holds.
- trigger: feature 002 R5 design
- goal: At the end I can quantify the 1 m grid's interpolation error at a given speed and justify the method used for each channel.

### REQ-F1DC-012 · Distance-domain lap comparison and delta curves
- id: REQ-F1DC-012
- date: 2026-12-16
- status: received 2026-12-16
- topic: Distance-domain lap comparison and time-delta curves
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/analysis/compare.py, src/f1dc/live/reference.py · constitution principle V, feature 002 R8, feature 004 R4
- why: Time versus distance is how engineers locate where time is lost; it drives the gap chart, the live delta on the wheel and the predicted lap time.
- trigger: constitution principle V (distance is the comparison axis)
- goal: At the end I can read a delta trace and explain a finding like "411 ms of lap 5's deficit to lap 2 sits at 275-475 m (the Senna S)".

### REQ-F1DC-013 · Friction circle and the G-G diagram
- id: REQ-F1DC-013
- date: 2026-12-16
- status: received 2026-12-16
- topic: Tyre friction circle and the G-G diagram
- kind: needed
- urgency: growth
- depth: core
- context: frontend/src/charts/GGDiagram.tsx · feature 003 G-G diagram
- why: The G-G diagram shows how much of the tyres' grip is used under combined braking and cornering; reading it is what turns the chart into driving advice.
- trigger: feature 003 added the G-G diagram

### REQ-F1DC-014 · Tyre temperatures and operating windows
- id: REQ-F1DC-014
- date: 2026-12-16
- status: received 2026-12-16
- topic: Tyre surface versus core temperature and the operating window
- kind: needed
- urgency: growth
- depth: core
- context: src/f1dc/live/engine.py, C:\F1Data\wheel.json · feature 004 R8 "tyre status judged on core temperature"
- why: The wheel colours tyres against windows the game does not publish (defaults 85-110 °C dry); knowing why core temperature tracks grip and surface temperature is transient makes those defaults defensible.
- trigger: feature 004 R8 (the windows are starting points, not measurements)

### REQ-F1DC-015 · CRC error-detecting codes
- id: REQ-F1DC-015
- date: 2026-12-16
- status: received 2026-12-16
- topic: Cyclic redundancy checks (CRC-16/CCITT-FALSE parameters and implementation)
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/live/frames.py · docs/wheel-protocol.md frame CRC
- why: The wheel firmware must compute exactly the same CRC as the PC to reject corrupted frames; polynomial, initial value and reflection must match on both sides.
- trigger: feature 004 serial protocol contract
- goal: At the end I can implement the CRC table-driven on the ESP32 and check it against the contract's worked example.

### REQ-F1DC-016 · Framing and resynchronising a byte stream
- id: REQ-F1DC-016
- date: 2026-12-16
- status: received 2026-12-16
- topic: Framing a serial byte stream (sync bytes, length field, resynchronisation)
- kind: needed
- urgency: blocking
- depth: working
- context: docs/wheel-protocol.md "Receiving (resynchronisation)", docs/wheel-packets.txt · protocol version 1
- why: The wheel receives a raw byte stream; finding frame starts, rejecting bad lengths and recovering after a lost byte is the core of the firmware's receive loop, and the firmware is the next step for the wheel (task T016).
- trigger: feature 004 contract, which the firmware will be written against
- goal: At the end I can write a receive state machine that recovers from any dropped or corrupted byte within one frame.

### REQ-F1DC-017 · USB-UART bridges and ESP32 auto-reset
- id: REQ-F1DC-017
- date: 2026-12-16
- status: received 2026-12-16
- topic: USB-to-UART bridges (CH340, CP210x), DTR/RTS auto-reset and baud-rate budgets
- kind: needed
- urgency: growth
- depth: core
- context: src/f1dc/live/link.py · feature 004 R5 "DTR/RTS held low; CH340 on COM5" and R6 rates
- why: Opening a COM port can reboot the ESP32 through DTR/RTS, and the baud rate caps how much the wheel can receive (about 42% of 115200 baud at the game's 120 Hz setting).
- trigger: feature 004 R5 edge case (opening the port must not reset the wheel)

### REQ-F1DC-018 · Testing against recorded real data
- id: REQ-F1DC-018
- date: 2026-12-16
- status: received 2026-12-16
- topic: Characterization (golden-master) testing with recorded real-data fixtures
- kind: needed
- urgency: growth
- depth: core
- context: tests/fixtures/, tools/build_fixture.py, tests/conftest.py --raw · constitution principle IV
- why: Every parser and rule is tested against bytes from a real race, in a small committed slice plus a full local capture; curating fixtures well is what keeps those tests meaningful as features grow.
- trigger: constitution principle IV (parsers validated against real captured bytes)

### REQ-F1DC-019 · Canvas rendering for large time series
- id: REQ-F1DC-019
- date: 2026-12-16
- status: received 2026-12-16
- topic: Canvas versus SVG rendering for large interactive time-series charts
- kind: needed
- urgency: curiosity
- depth: core
- context: frontend/src/charts/ · feature 002 R9 "uPlot chosen over SVG libraries"
- why: Comparing two laps draws about 13 channels × 4,300 points each with synced cursors and zoom; canvas rendering is why that stays responsive.
- trigger: feature 002 R9 charting decision

### REQ-F1DC-020 · COBS framing
- id: REQ-F1DC-020
- date: 2026-12-16
- status: received 2026-12-16
- topic: Consistent Overhead Byte Stuffing (COBS) for packet framing
- kind: alternative
- urgency: growth
- depth: working
- context: docs/wheel-protocol.md · protocol version 1 uses a 2-byte sync word, a length field and a CRC
- why: With COBS, 0x00 appears only between frames, so the wheel resyncs at the next zero byte instead of scanning byte by byte and payload bytes can never look like a frame start, for at most 1 byte of overhead per 254. It is cheapest to adopt before the firmware locks in version 1.
- trigger: review of the feature 004 serial contract (2026-12-16)

### REQ-F1DC-021 · Track-limits detection from circuit geometry
- id: REQ-F1DC-021
- date: 2026-12-16
- status: received 2026-12-16
- topic: Track-boundary geometry and point-in-polygon tests
- kind: alternative
- urgency: growth
- depth: working
- context: src/f1dc/ingest/car.py (excursions) · feature 003 R3 "off-track = a wheel on grass, gravel, sand, mud or rock"
- why: Surface types cannot see running wide onto tarmac run-off; track edges built from captured X/Z positions and tested against each car position would catch it and add per-corner track-limit counts.
- trigger: feature 003 R3 known limit

### REQ-F1DC-022 · Estimating tyre windows from data
- id: REQ-F1DC-022
- date: 2026-12-16
- status: received 2026-12-16
- topic: Estimating a tyre's operating window by regressing grip on core temperature
- kind: alternative
- urgency: growth
- depth: working
- context: C:\F1Data\wheel.json defaults · feature 004 R8 hand-set windows
- why: Fitting achieved grip (combined g at the limit) against core temperature from the owner's own laps would find each compound's real window per track instead of relying on guessed defaults.
- trigger: feature 004 R8 (F1 23 does not publish its tyre windows)

### REQ-F1DC-023 · Kalman filtering a noisy trend
- id: REQ-F1DC-023
- date: 2026-12-16
- status: received 2026-12-16
- topic: One-dimensional Kalman filter for trend estimation
- kind: alternative
- urgency: curiosity
- depth: working
- context: src/f1dc/live/engine.py _Trend · feature 004 R7 "trend = slope over the last 5 s"
- why: A constant-velocity Kalman filter gives the gap's rate of change with a known uncertainty and less lag than a fixed 5 s window, so "closing" or "pulling away" shows sooner and flickers less.
- trigger: feature 004 R7 gap-trend design

### REQ-F1DC-024 · Automatic corner segmentation
- id: REQ-F1DC-024
- date: 2026-12-16
- status: received 2026-12-16
- topic: Automatic corner segmentation of a lap (braking point, apex, exit)
- kind: stretch
- urgency: growth
- depth: working
- context: future AI race engineer · per-corner aggregates over traces.parquet
- why: Splitting a lap into corners turns per-metre traces into per-corner numbers (braking point, minimum speed, exit speed) that a human or AI engineer can compare and talk about.
- trigger: the AI race engineer goal (tips on where time is lost)

### REQ-F1DC-025 · Minimum-lap-time simulation
- id: REQ-F1DC-025
- date: 2026-12-16
- status: received 2026-12-16
- topic: Quasi-steady-state lap-time simulation and optimal racing lines
- kind: stretch
- urgency: curiosity
- depth: deep
- context: future analysis feature · reference lap comparison
- why: A theoretical limit per corner from a car model would measure the driver against what the car can do, not only against their own best lap.
- trigger: design review of lap comparison (references are always the driver's own laps)

### REQ-F1DC-026 · Tyre degradation and pit strategy
- id: REQ-F1DC-026
- date: 2026-12-16
- status: received 2026-12-16
- topic: Tyre degradation modelling and pit-stop strategy optimisation
- kind: stretch
- urgency: growth
- depth: working
- context: roadmap "race and strategy analysis" (constitution, development workflow) · tyre_sets.parquet lap-delta estimates
- why: Fitting pace loss against tyre age and fuel load would let the project recommend stint lengths and pit laps, the strategy half of the race engineer.
- trigger: constitution feature order (strategy analysis comes after the session library)

### REQ-F1DC-027 · Language-model tool use over project data
- id: REQ-F1DC-027
- date: 2026-12-16
- status: received 2026-12-16
- topic: Language-model tool use over structured data (MCP servers)
- kind: stretch
- urgency: curiosity
- depth: core
- context: deferred feature 005 race engineer · proposed MCP server over live state and history
- why: Letting a model answer questions by calling the project's own computed comparisons keeps one definition of every rule (principle VI) instead of the model re-deriving them.
- trigger: race engineer discussion (2026-12-10), deferred by the owner

### REQ-F1DC-028 · Local speech recognition and synthesis
- id: REQ-F1DC-028
- date: 2026-12-16
- status: received 2026-12-16
- topic: Local speech-to-text and text-to-speech latency on CPU (Whisper, Piper)
- kind: stretch
- urgency: curiosity
- depth: core
- context: deferred voice race engineer · the GPU is busy running F1 23
- why: Push-to-talk questions and spoken callouts must be fast enough to help mid-session while the game holds the GPU, so CPU-only speech models are the constraint.
- trigger: race engineer discussion (2026-12-10), deferred by the owner

### REQ-F1DC-029 · Forward-compatible binary message evolution
- id: REQ-F1DC-029
- date: 2026-12-18
- status: open
- topic: Evolving binary message formats without breaking old receivers (append-only fields, length-tolerant decoding, version bumps)
- kind: needed
- urgency: growth
- depth: working
- context: src/f1dc/live/frames.py, docs/wheel-protocol.md rule 6 · FR-022/FR-023 appended fields to FAST (31→35 bytes) and CAR (52→59 bytes)
- why: The wheel firmware and the PC will be updated at different times; appending fields and decoding "at least my size" lets each side change without reflashing the other, and knowing when that rule stops being enough tells when to bump the protocol version.
- trigger: owner asked for brake bias, engine temperature and penalty counters on the wheel after the v1 layout was published (2026-12-18)
- goal: At the end I can add a field to a binary message, say whether it needs a version bump, and write a receiver that tolerates both older and newer senders.
