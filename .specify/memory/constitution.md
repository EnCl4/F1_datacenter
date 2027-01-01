<!--
SYNC IMPACT REPORT
Version change: 1.6.0 -> 1.7.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2027-01-01
Trigger: feature 013 (Assetto Corsa, races and live): the wheel and the live page get this
game too, and an add-on inside the game gives the other cars.
Modified principles:
  - I (NON-NEGOTIABLE): what the project's own add-on shows is raw data too, and the forward
    may come before the append.
  - II (NON-NEGOTIABLE): records of a game's shared memory are forwarded like datagrams. An
    add-on may be installed or removed only by a separate command that the owner starts.
  Owner approval, required for NON-NEGOTIABLE principles: given 2027-01-01, on the exact
  text in specs/013-assetto-corsa-live/design.md section 8.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.6.0, 2026-12-31):
Version change: 1.5.1 -> 1.6.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-12-31
Trigger: feature 012 (Assetto Corsa): the first game that is read from shared memory.
Modified principles:
  - I (NON-NEGOTIABLE): copies of a game's memory and its settings files are raw data too.
  - II (NON-NEGOTIABLE): the recorder may read a game's memory and settings files, never
    write to them, and a thread that reads from a game never writes to the disk.
  - III: data without a header gets one from the recorder.
  - VI (NON-NEGOTIABLE): game, car model and track grip join the comparability context;
    laps of different games are never compared.
  Owner approval, required for NON-NEGOTIABLE principles: given 2026-12-31, on the exact
  text in specs/012-assetto-corsa/design.md section 7.
Modified sections:
  - Technology Constraints: Assetto Corsa 1.16.4 is a target platform, and a type of session
    is shown only after a real recording of it was checked.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.5.1, 2026-12-30):
Version change: 1.5.0 -> 1.5.1 (PATCH: the title only; no rule changed)
Date: 2026-12-30
Trigger: feature 011 (rename): the project is called Racing Data Center everywhere.

Previous report (1.5.0, 2026-12-28):
Version change: 1.4.0 -> 1.5.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-12-28
Trigger: feature 010 (live page): the owner wants to plan the next stop during a race.
Modified principles: none
Modified sections:
  - Development Workflow: Strategists decides the strategy, the engineer may overwrite it on
    the live page, and the page may show forecasts from fixed formulas.
  - Technology Constraints: where the live page gets its data, and where a plan is kept.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.4.0, 2026-12-28):
Version change: 1.3.0 -> 1.4.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-12-28
Trigger: feature 009 (record button): the owner wants to use the live data without filling
the library, and to see all driving in the calendar.
Modified principles:
  - I. Raw Capture Is Immutable and Authoritative (NON-NEGOTIABLE): removing a session may
    leave a note of it. Owner approval, required for NON-NEGOTIABLE principles: given
    2026-12-28, on the exact text in specs/009-record-button/design.md section 8.
Modified sections:
  - Technology Constraints: removing a note is the second write of the UI; the recorder
    window may delete sessions that it recorded itself.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.3.0, 2026-12-27):
Version change: 1.2.0 -> 1.3.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-12-27
Trigger: feature 008 (new pages): the library holds laps of three car types, and the car
setup is shown before race analysis is built.
Modified principles:
  - VI. Never Present Incomparable Laps Side by Side (NON-NEGOTIABLE): the car type joins
    the comparability context. Owner approval, required for NON-NEGOTIABLE principles:
    given 2026-12-27, on the exact text in specs/008-new-pages/design.md section 8.
Modified sections:
  - Development Workflow: the car setup comes second, race and strategy analysis third.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.2.0, 2026-12-10):
Version change: 1.1.0 -> 1.2.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-12-10
Trigger: feature 004 (live wheel feed): the recorder forwards packets to the live service.
Modified principles:
  - II. The Capture Path Never Blocks (NON-NEGOTIABLE): one permitted addition -- a
    non-blocking forward of each datagram to one loopback port, from the writer thread,
    never the receive loop. Owner approval, required for NON-NEGOTIABLE principles: given
    2026-12-10, choosing this over the game's UDP broadcast mode after the trade-off was
    explained. Measured first: 9.2 us per forwarded datagram, zero errors with no
    listener, and the capture socket unaffected.
Added / removed sections: none
Deferred TODOs: none

Previous report (1.1.0, 2026-10-24):
Version change: 1.0.0 -> 1.1.0 (MINOR: materially expanded guidance; no principle removed)
Date: 2026-10-24
Trigger: feature 003, User Story 7: the owner asked to delete sessions permanently.
Modified principles:
  - I. Raw Capture Is Immutable and Authoritative (NON-NEGOTIABLE): clarified, not
    weakened. "Append-only" is defined as "never modified once written"; removing a whole
    recording is allowed only through an explicit owner action (pruning, or deleting a
    session). Owner approval, required for NON-NEGOTIABLE principles: given 2026-10-24,
    after being told that deletion removes the raw recording and is irreversible, the
    owner chose permanent deletion over a recoverable trash.
Modified sections:
  - Technology Constraints: the UI is read-only EXCEPT for one confirmed, server-verified,
    ingest-serialised action: deleting a session.
Added / removed sections: none
Deferred TODOs: none
Templates requiring review: none (templates read the constitution at runtime)

Previous report (1.0.0, 2026-09-04): initial ratification.
Version change: none -> 1.0.0 (initial ratification)
Modified principles: none (new document)
Added sections:
  - Core Principles (I-VIII)
  - Technology Constraints
  - Development Workflow
  - Governance
Removed sections: none
Template placeholders resolved: all
Deferred TODOs: none
Templates requiring review: .specify/templates/plan-template.md,
  .specify/templates/spec-template.md, .specify/templates/tasks-template.md
  (read constitution at runtime; no edits made here)
-->

# Racing Data Center Constitution

## Core Principles

### I. Raw Capture Is Immutable and Authoritative (NON-NEGOTIABLE)

Every UDP datagram received, and every copy taken of a game's shared memory or of the shared
memory of this project's own add-on, MUST be appended to a raw log before any parsing,
filtering, or interpretation occurs. The forward of principle II may come before the append,
because it doesn't interpret anything. A copy is stored exactly as it was read. For a game
that keeps its settings in files, the recording of a drive MUST also hold those files as they
were when the drive started. The raw log is the single source of truth and MUST be treated as
append-only: once written, its bytes are never modified. A whole recording MAY be removed, but
only by an explicit owner action (pruning by age, or deleting a session), and never as a side
effect of any other operation. Removing a session MAY leave a note of it: when it was driven,
where, its type, its length and its number of full laps. A note is the only information that
can't be rebuilt from raw logs, so nothing but the calendar of what was driven may use it.
Every derived artifact — parsed tables, resampled laps, aggregates, charts — MUST be fully
reproducible from raw logs alone. No feature may depend on data that was not first captured
raw.

Rationale: F1 23 broadcasts one-way UDP with no replay and no backfill; a session not
captured is gone permanently. Parsers and schemas will change repeatedly, and raw logs make
every past session re-analysable under future code. Verified 2026-09-04: a single capture
contained all 13 packet types, including four the project cannot yet parse.

### II. The Capture Path Never Blocks (NON-NEGOTIABLE)

The recorder MUST perform only socket reads, reads of a game's shared memory, reads of its
settings files at the start of a drive, and byte appends -- plus, from the writer thread and
never from the receive loop, one non-blocking forward of each datagram and of each record of a
game's shared memory to a single loopback port for the live service. That forward MUST NOT
wait, retry or raise into the capture path: if nothing is listening, or the send fails, the
datagram is simply not forwarded. Parsing, database access, compression, aggregation, and UI
updates are FORBIDDEN inside the capture path. Every session MUST record and report its own
measured packet loss. A thread that reads from a game MUST NOT write to the disk. The recorder
MUST NOT write to a game's memory, files or settings. An add-on for a game MAY be installed or
removed only by a separate command that the owner starts. It MUST touch only the add-on's own
folder. The add-on MUST only read from the game, and MUST NOT send anything outside this PC.

Rationale: measured baseline on 2026-09-04 was 82 lost frames (0.205%) at ~108 Hz,
including one 79-frame gap attributed to a filesystem stall. Any work added to the socket
loop increases silent, unrecoverable data loss. Measured 2026-12-30: a test reader that also
wrote to the disk missed 1.1 % of the values, with gaps of up to 0.5 s.

### III. Parsers Are Selected by Wire Contract, Never Assumed

Every parser MUST be dispatched on the tuple (packetFormat, packetId, packetVersion) read
from the packet header. Hardcoding the 2023 format is FORBIDDEN. Unknown tuples MUST be
logged and skipped — never guessed at, never coerced into a neighbouring parser. Data that
has no such header, like copies of shared memory, gets one from the recorder, with a
packetFormat that no game uses.

Rationale: keeps F1 24/25/26 support additive rather than a rewrite, and prevents a future
game patch from silently corrupting historical analysis.

### IV. Parsers Are Validated Against Real Captured Bytes (NON-NEGOTIABLE)

No parser may be accepted as correct on the basis of a specification document alone. Every
packet parser MUST carry a regression test asserting against bytes from a real capture
fixture, and its field sizes MUST sum exactly to the documented wire size.

Rationale: binary offset errors fail silently, producing plausible but wrong numbers. Two
real defects were caught this way before any code was written: sector times split across
separate millisecond and minute fields, and `m_lastLapTimeInMS` being reported against the
following lap number.

### V. Distance Is the Comparison Axis

Lap comparison MUST be performed on a fixed lap-distance grid, never on elapsed time. The
canonical derived artifact for each lap is its channel set resampled onto that grid, keyed
by (trackId, lapDistance).

Rationale: two laps of the same corner occur at different clock times but the same distance;
time-axis comparison is meaningless. At 60 Hz this grid is satisfied to better than 0.5 m
everywhere braking and cornering occur.

### VI. Never Present Incomparable Laps Side by Side (NON-NEGOTIABLE)

Any lap time displayed alongside another MUST carry its comparability context: game, session
type, car model or car type, assist settings, tyre compound and age, fuel load, weather,
track temperature, track grip where the game gives it, and AI difficulty. Laps of different
games MUST NOT be compared. "Clean lap" MUST be defined once, MUST branch on session type,
and MUST be applied uniformly by every statistic in the system.

Rationale: assists alone change lap time fundamentally, so an unlabelled improvement may be
a settings change rather than driver progress. Measured 2026-09-04: a Race session recorded
zero invalidated laps across all 22 cars while the player accumulated two corner-cutting
warnings — race sessions penalise rather than invalidate, so a single validity rule across
session types would be silently wrong. Measured 2026-12-27: the library holds laps of three
car types. At Interlagos, the best race laps are 71.4 s with the 2023 F1 cars and 73.6 s with
car type 8, so without the car type a change of car would look like progress.

### VII. Ingest Is Idempotent, Re-Runnable, and Isolated

Re-running ingest over an unchanged raw log MUST produce identical derived output. Ingest
MUST NOT execute inside the capture process. Records carrying `sessionUID == 0` MUST be
discarded as menu-state noise.

Rationale: idempotence is what makes Principle I usable — reprocessing history must be
routine, not risky. Isolation keeps the single-writer storage engine free of lock contention
with the recorder.

### VIII. Data Never Lives in a Cloud-Sync Root

Raw logs and derived stores MUST default to a location outside any cloud-sync directory
(OneDrive, Dropbox, Google Drive). Source code MAY live under sync; data MAY NOT.

Rationale: raw capture runs at roughly 1.3 GB/hour at 60 Hz. Sync clients contend for open
file handles on actively-written captures and will upload every byte.

## Technology Constraints

- Capture, parsing, and ingest are Python 3.13+; the capture path uses the standard library
  only, with no third-party dependency in the socket loop.
- Storage is an append-only raw log plus a columnar derived store (Parquet with DuckDB for
  query). The derived store has exactly one writer.
- The user interface is a local web application and is READ-ONLY against the derived store,
  with exactly two exceptions: (1) permanently deleting a session; (2) removing the note of
  a deleted session, which the page asks about once. Deleting a session MUST be
  confirmed by the owner typing the circuit name, MUST be verified by the server rather
  than trusted from the page, MUST NOT run concurrently with ingest, and MUST remove the
  derived data and the raw recording together, so that the session cannot be resurrected
  by re-ingest. No other write may be added to the UI without amending this constraint.
- The live page shows the current drive from the live service's packets and from the
  recording that is being written, which it only reads. What is planned there is kept in the
  browser and is never written to the data folder.
- When the recorder window is closed, it MAY delete sessions that it recorded itself. Each
  one MUST be listed with its own choice, sessions recorded with saving on MUST start as
  kept, the owner MUST confirm with a button that says how many are deleted, and every other
  way of ending the window MUST keep them all. The circuit name isn't typed there.
- Recording scope is the player car at full rate. Whole-field information is sourced only
  from SessionHistory, FinalClassification, Participants, Session, and TyreSets packets.
  Full-rate telemetry for non-player cars is explicitly out of scope, and remains
  recoverable from raw logs should that decision be revisited.
- Target platforms are F1 23, packet format 2023, at a 60 Hz send rate, and Assetto Corsa
  1.16.4 through its shared memory at 62.5 copies per second, on Windows. A type of session is
  shown only after a real recording of it was checked.

## Development Workflow

- Feature order is fixed: session library and progression tracking first, the car setup
  second, race and strategy analysis third. Each builds additively on the same derived store.
- Showing what a race recording holds (positions, gaps, events) belongs to the session
  library. Predicting tyre life or strategy belongs to the Strategists project, which
  decides the strategy of a race. On the live page, the engineer (whoever uses the page) MAY
  overwrite that decision, and what the engineer chose stays until the next stop.
- The live page MAY show what follows from the numbers of the current drive by a fixed
  formula: the place after a stop on a chosen lap, the wear on that lap, and the fuel at the
  end. Each one MUST say that it is a forecast and what it is based on. The live page MUST
  NOT recommend a strategy of its own.
- Every change touching a parser MUST run the capture-fixture regression suite before merge.
- Storage and throughput budgets are tracked explicitly and reviewed when the capture
  scope changes.
- Claims about game behaviour MUST be supported by a measurement from a real capture.
  Assumptions about the wire format, packet rates, or in-game semantics are not acceptable
  evidence in a spec, plan, or review.

## Governance

This constitution supersedes all other development practices for this project. Amendments
require a version bump, a written rationale, and a Sync Impact Report recorded in this file.
Principles marked NON-NEGOTIABLE additionally require explicit owner approval to amend or
remove.

Versioning follows semantic rules: MAJOR for backward-incompatible principle removals or
redefinitions, MINOR for a new principle or materially expanded guidance, PATCH for
clarifications and non-semantic refinements.

Compliance is verified during `/speckit-analyze` before `/speckit-implement`. Any plan or
task that violates a principle MUST either be revised or accompanied by a documented,
approved exception recorded in the relevant plan file.

**Version**: 1.7.0 | **Ratified**: 2026-09-04 | **Last Amended**: 2027-01-01
