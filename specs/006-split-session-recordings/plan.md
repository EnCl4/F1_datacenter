# Implementation Plan: Split Session Recordings

**Branch**: `006-split-session-recordings` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

Ingest works per session instead of per file: it groups raw logs by the uid in their name,
drops duplicate copies and feeds a group through one `Sessionizer`. `recordings.parquet` gets
one row per raw log. That list tells ingest when to rebuild and prune what is safe to delete.

## Cause

- `_already_current()` compares only the uid, so later recordings are skipped as current.
- `_write_session()` replaces `sessions/<uid>/`, so with `--force` the last file wins. Lap
  times survive because `SessionHistory` is cumulative; charts, tyres and car data do not.
- `run_prune()` treats a recording as ingested when its uid is in the library.

## Prototype (2026-12-22, in memory, nothing written)

The three Bahrain files through the existing `Sessionizer`, unchanged:

| Check | Result |
|---|---|
| Laps | 1–22, all with traces, 1 stint |
| Laps inside one file | traces identical to reading that file alone |
| Laps 8 and 12, where the recorder stopped | official times present; 127 and 49 null grid points |
| Loss | **wrong**: 128 frames, though each file alone has 0. The meter sees the pause as a burst |
| `ended_at` | **wrong**: 14:21 instead of 18:37 UTC. Offsets are added to the first file's start |
| Same file read twice | **wrong**: events 152 → 304, excursions 6 → 9 |

Reading and building all 22 laps took 20 s.

## Decisions

| # | Decision | Alternative | Why |
|---|---|---|---|
| R1 | Feed all files through one `Sessionizer` | Merge the derived tables | Laps 8 and 12 need samples from two files; merged tables would hold two halves |
| R2 | Rebuild when the recording ids on disk are not all in `recordings.parquet` | Bump `INGEST_VERSION` | A bump re-ingests every session for output that does not change |
| R3 | One `LossMeter` per file, added up for the session | One meter told where files change | The pause never reaches a meter, real loss inside each file still counts, and the capture package stays untouched |
| R4 | One recordings row per file read, even one that adds no lap | Only files with laps | Otherwise that file looks new on every run |
| R5 | Duplicate copies: read the uncompressed file | Read the `.zst` | The original is removed only after its copy is verified, so while it exists the `.zst` may be cut short. Neither copy is removed |
| R6 | `session.recording_id` stays the first recording | Make it a list | Delete and replay read it; its meaning for single-file sessions stays the same |
| R7 | "Being recorded" comes from `read_status()` | File age | It already handles a stale status file |

R5 needs a guard: `compress_log()` would overwrite the existing `.zst` and then delete the
original, so a recording with two copies is not compressed.

## Constitution Check

**PASS.**

| Principle | |
|---|---|
| I. Raw is authoritative | No raw byte changes. Pruning becomes stricter |
| II. Capture never blocks | `src/f1dc/capture/` is untouched |
| III, IV. Parsers | Untouched |
| V. Distance axis | Untouched; a pause is a gap like any other |
| VII. Idempotent ingest | Same group of files, same output; order fixed by capture time |

## Interface changes

- **Parquet**: `recordings.parquet` has one row per raw log. Columns do not change.
- **HTTP API**: `GET /api/sessions/{uid}` gains `recording_parts` (integer, at least 1).

## Files

```text
src/f1dc/ingest/pipeline.py          # grouping, rebuild rule, one row per file, FR-006, FR-007
src/f1dc/ingest/sessionizer.py       # per-file wall clock and loss
src/f1dc/store/catalog.py            # recording ids per session, recording_parts
src/f1dc/cli/prune.py                # FR-008; outdated notes on missing channels
src/f1dc/api/routes/sessions.py      # recording_parts
frontend/src/api.ts, SessionDetail.tsx
tests/                               # new cases, built by cutting the committed fixture in two
README.md, specs/001-*/contracts/    # ingest, prune, API
```
