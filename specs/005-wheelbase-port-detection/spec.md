# Feature Specification: Wheelbase Port Detection

**Feature Branch**: `005-wheelbase-port-detection`

**Created**: 2026-12-22

**Status**: Approved (owner, 2026-12-22)

**Input**: Vault proposal `wheelbase-port-detection`, plus the owner's answers of 2026-12-22:
the PC connects to the STM32 Wheelbase and no longer to an ESP32; the launcher says when a
port must be chosen.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Plug in and drive (Priority: P1)

The driver plugs in the Wheelbase and starts recording. The live feed finds the Wheelbase
without any port being configured.

**Why this priority**: today the Wheelbase is never found, so its port is set by hand and
must be changed whenever Windows gives it another number.

**Independent Test**: with no port configured and the Wheelbase plugged in, start the live
feed and see it connect to the Wheelbase.

**Acceptance Scenarios**:

1. **Given** no configured port and one Wheelbase, **When** the live feed starts, **Then** it
   connects to the Wheelbase.
2. **Given** a Wheelbase and an ESP32 board, **When** the live feed starts, **Then** it
   connects to the Wheelbase.
3. **Given** only an ESP32 board or an ST-Link, **When** the live feed starts, **Then** it
   opens neither and reports that no Wheelbase was found.
4. **Given** a configured port, **When** the live feed starts, **Then** it uses that port,
   whatever else is plugged in.

---

### User Story 2 - Be told when a choice is needed (Priority: P2)

If two Wheelbases are plugged in, the launcher names their ports and says to set one.

**Why this priority**: rare, but the launcher would otherwise say "no wheel found", which
is wrong.

**Independent Test**: give the launcher a status with two Wheelbases and read its wheel line.

**Acceptance Scenarios**:

1. **Given** no configured port and two Wheelbases, **When** the live feed starts, **Then**
   it opens neither, and the launcher names both ports and the file to set.

### Edge Cases

- The Wheelbase resets or is replugged while an ESP32 is plugged in: the feed waits for the
  Wheelbase and never moves to the ESP32.
- The Wheelbase comes back under another port number: it is found again by its identity.
- Another ST device with the same vendor number is plugged in: it is ignored.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A configured port MUST always be used, without detection.
- **FR-002**: Without a configured port, the live feed MUST recognise the Wheelbase by its
  full USB identity, vendor `0483` **and** product `F1DC`.
- **FR-003**: No other device, ESP32 boards included, may be selected automatically.
- **FR-004**: With more than one Wheelbase and no configured port, the live feed MUST open
  none and report the ports found and where to set one.
- **FR-005**: The launcher MUST show the FR-004 report instead of "no wheel found".
- **FR-006**: The port listing MUST mark the Wheelbase and show what detection would choose.

This replaces the detection part of feature 004's FR-004 and research R5. Reconnection and
busy-port reporting there are unchanged.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With only the real Wheelbase plugged in and nothing configured, the feed
  connects on the first attempt.
- **SC-002**: In all acceptance scenarios, the feed never opens a device that is not the
  Wheelbase or the configured port.
- **SC-003**: Frames sent to the real Wheelbase through a detected port are accepted by it
  with no errors.

## Assumptions

- The Wheelbase firmware keeps the identity `0483:F1DC` (steering-wheel spec `wb-fw-v1`, D8).
  Changing it breaks detection. Measured on the real board on 2026-12-22.
- An ESP32 can still be used for bench work by configuring its port.
- The frame format, the baud setting and the Wheelbase firmware do not change.
