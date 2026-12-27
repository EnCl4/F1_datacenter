# Changelog

All notable changes to this project. Format based on [Keep a Changelog](https://keepachangelog.com/); versions follow the rules in [`VersionControl.md`](VersionControl.md).

## [Unreleased]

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
