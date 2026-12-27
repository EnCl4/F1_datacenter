# Changelog

All notable changes to this project. Format based on [Keep a Changelog](https://keepachangelog.com/); versions follow the rules in [`VersionControl.md`](VersionControl.md).

## [Unreleased]

### Added
- **Fast start** (007): the library opens at once and processes new recordings in the background. New sessions appear by themselves, and the page shows the progress and names a recording it couldn't process.
- A library that stays open also picks up new recordings once the recorder is closed.
- `tools/check_fast_start.py`: measures the start and the answers, and compares all data before and after a change.

### Changed
- Comparing two laps and opening a session are 2 to 5 times faster (007).
- Opening the library twice shows the one that is already running instead of an error (007).

### Fixed
- Closing the library, or a crash, while recordings are processed can no longer block the next processing for an hour, nor leave a session half replaced (007).
- An empty recording no longer gives an error at every start (007).

## [0.1.0] - 2026-12-27

First version: features 001 to 006.

### Added
- **Capture and library** (001): every F1 23 datagram is recorded untouched, and sessions, laps and stints are browsable with their conditions.
- **Lap analysis** (002): time gap, circuit map and traces of two laps, aligned by distance.
- **Car and race data** (003): tyres, brakes, energy, damage, field, timeline and G-G diagram. A session can be deleted permanently, after confirming.
- **Live wheel feed** (004): driving data, race flags and car state sent to the steering wheel over USB.
- **Wheelbase detection** (005): the Wheelbase is found by its USB ID, with no port to set.
- **Split recordings** (006): all recordings of a session are joined, and the session page says how many parts it has.
- Repo organised with the shared standards of the SysDev vault: `Implementation.md`, `specs/README.md`, `Interaction.md`, `VersionControl.md` and this changelog.

### Fixed
- Pruning and re-ingesting never lose laps of a session recorded in several files (006).
