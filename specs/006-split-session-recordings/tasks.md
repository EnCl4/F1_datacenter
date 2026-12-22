---
description: "Task list for feature 006 — Split Session Recordings"
---

# Tasks: Split Session Recordings

**Input**: [plan.md](./plan.md) · [spec.md](./spec.md)

**Tests**: mandatory, written first. Test files are made by cutting the committed fixture
(real bytes) in two.

## Phase 1: Join (US1)

- [x] T001 [US1] {opus} Failing tests: a cut fixture gives the same laps as the whole one; no loss at the cut, real loss inside each file still counted; end time from the last file; second ingest writes nothing; duplicate copy read once
- [x] T002 [US1] {opus} `ingest/sessionizer.py`: wall clock and loss per file (FR-003, FR-004)
- [x] T003 [US1] {opus} `ingest/pipeline.py`, `store/catalog.py`: group by uid, read copies once, one row per file, rebuild rule, explicit path (FR-001, FR-002, FR-005, FR-009)

## Phase 2: Safety (US2)

- [x] T004 [US2] {opus} Tests and code: never shrink a session, also forced (FR-006); skip a session being recorded (FR-007)
- [x] T005 [US2] {sonnet} Tests and `cli/prune.py`: a session's recordings are kept or deleted together, never one that is not ingested (FR-008)

## Phase 3: Tag (US3)

- [ ] T006 [US3] {sonnet} `recording_parts` in the API and the session page tag (FR-010)

## Phase 4: Verification

- [ ] T007 {opus} In a scratch data directory with copies of the real recordings: SC-001 to SC-005, including the 45 current sessions unchanged
- [ ] T008 {haiku} README and feature 001 contracts
- [ ] T009 {opus} Real library, only with the owner's go-ahead: `f1dc ingest`, then check the Bahrain session in the app

**Order**: T001 → T002 → T003 → T004. T005 and T006 need T003. T007 needs all code tasks.
