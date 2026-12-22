# Feature Specification: Split Session Recordings

**Feature Branch**: `006-split-session-recordings`

**Created**: 2026-12-22

**Status**: Draft (awaiting owner review)

**Input**: Vault proposal `split-session-recordings`. Found on 2026-12-22: stopping and
restarting the recorder during a session leaves several recordings of it, and the library
keeps only one. The owner delegated the open choices ("do what you think is better").

**Context**: Measured on the owner's Bahrain time trial of 2026-12-19, uid
`16905404177086638060`, which has three recordings:

| Recording (UTC) | Session time | Laps | In the library |
|---|---|---|---|
| 14:02:53 | 0–663 s | 1–8 | yes |
| 15:00:27 | 664–1062 s | 8–12 | no |
| 18:18:52 | 1063–2151 s | 12–22 | no |

The library shows a best counting lap of 1:30.945 (lap 6). The real one is 1:29.982 (lap 19).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One session, however many recordings (Priority: P1)

The driver stops the recorder during a session, starts it again later and keeps driving. The
library shows one session with every recorded lap.

**Why this priority**: laps that were driven and recorded are missing, and the best lap shown
is wrong.

**Independent Test**: ingest the three Bahrain recordings and see one session with laps 1–22.

**Acceptance Scenarios**:

1. **Given** three recordings of one session, **When** they are ingested, **Then** the library
   shows one session with the laps of all three.
2. **Given** a session already in the library, **When** a new recording of it is ingested
   without any option, **Then** the session is rebuilt from all its recordings.
3. **Given** a lap during which the recorder was stopped, **When** its charts are opened,
   **Then** the part not recorded shows as a gap.
4. **Given** a joined session, **When** its loss is shown, **Then** the time between
   recordings is not counted as loss.
5. **Given** a joined session, **When** it is ingested again, **Then** nothing changes.

---

### User Story 2 - No laps lost to maintenance (Priority: P1)

Pruning old recordings or re-ingesting never removes laps from the library, nor deletes a
recording that was never interpreted.

**Why this priority**: pruning identifies recordings only by session, so today it could delete
the two missing Bahrain recordings once they are 90 days old. A recording cannot be recreated.

**Independent Test**: ingest one recording of a split session, add a second, prune both, and
see that neither is deleted.

**Acceptance Scenarios**:

1. **Given** a session with one recording not yet ingested, **When** old recordings are
   pruned, **Then** none of that session's recordings is deleted.
2. **Given** a session with one recording older than the limit and one newer, **When** old
   recordings are pruned, **Then** both are kept.
3. **Given** a session whose library entry came from a recording no longer on disk, **When**
   it is ingested again, even forced, **Then** the entry is kept and the reason is reported.

---

### User Story 3 - See that a session was joined (Priority: P3)

The session page says "recorded in 3 parts", so the gaps in its charts make sense.

**Independent Test**: open the Bahrain session and read the tag; open another and see none.

**Acceptance Scenarios**:

1. **Given** a session with more than one recording, **When** its page is opened, **Then** it
   shows the number of parts.
2. **Given** a session with one recording, **When** its page is opened, **Then** no such tag
   is shown.

### Edge Cases

- **The same recording exists compressed and uncompressed.** It is read once and counts as
  one part. Real case: `2026-12-12T15-53-59_14061801983629118206`; reading both copies
  doubled its events from 152 to 304. Neither copy is deleted.
- **The session is still being recorded.** Ingest skips it and says so; a later run takes it.
- **One recording is named explicitly.** All recordings of its session are used.
- **One recording cannot be read.** The session is left as it was and the error is reported;
  other sessions are still ingested.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: All recordings with the same session identity MUST produce one session, read in
  the order they were captured.
- **FR-002**: Ingest MUST rebuild a session when a recording of it is on disk but not in its
  library entry. It MUST NOT rebuild sessions whose recordings have not changed.
- **FR-003**: Time between recordings MUST NOT count as loss. A session's loss MUST cover all
  its recordings.
- **FR-004**: A session's start MUST come from its first recording and its end from its last.
- **FR-005**: Copies of the same recording MUST be read once.
- **FR-006**: Ingest MUST NOT replace a session when a recording it was built from is missing
  or unreadable. It MUST report that, also when forced.
- **FR-007**: Ingest MUST skip a session that is being recorded, and report it.
- **FR-008**: Pruning MUST keep or delete all recordings of a session together. It may delete
  them only when all are past the limit and all are in the library entry.
- **FR-009**: The library entry MUST list every recording it was built from, with each one's
  own packet count and loss.
- **FR-010**: The session page MUST show the number of parts when there is more than one.
- **FR-011**: Sessions with a single recording MUST keep exactly the same laps, charts and
  car data.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The Bahrain session shows laps 1–22, best counting lap 1:29.982, and 0 frames
  lost.
- **SC-002**: The 19 laps recorded inside a single file (1–7, 9–11, 13–21) have the same
  charts as when that file is read alone.
- **SC-003**: A second ingest writes no session and leaves the derived results byte-identical.
- **SC-004**: The other sessions' derived results are byte-identical before and after.
- **SC-005**: No raw recording changes in content. The only permitted change is the existing
  compression after ingest.

## Assumptions

- The game keeps the session's identity and clock while it stays open. Seen in one real
  session, across 4 hours; the clock continued with gaps of 1.5 s and 0.7 s.
- Capture times in recording names give the right order.
- Joining different sessions, such as the parts of a race weekend, is out of scope.
- Replaying a session to the wheel by its identity still plays only its first recording. Any
  recording can be replayed by naming its file.
