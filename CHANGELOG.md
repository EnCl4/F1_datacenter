# Changelog

All notable changes to this project. Format based on [Keep a Changelog](https://keepachangelog.com/); versions follow the rules in [`VersionControl.md`](VersionControl.md).

## [Unreleased]

### Added
- The library shows races of Assetto Corsa: the place at the start, after each lap and at the finish, and each pit stop with its time in the box and its tyres. Races that were recorded before appear by themselves. Races limited by time still wait (013).
- The live page supports Assetto Corsa: the difference to your reference lap, the expected lap, sectors, tyres, fuel, conditions, your laps, and your car on a map with the names of the corners from the installed game (013).
- A coach on the live page of Assetto Corsa: after each lap, the corners that cost the most time and what was different there, with the numbers of the Lap page. It also shows the pace, and the tyre pressures against your own best laps (013).
- The wheel gets the live values of Assetto Corsa. The serial protocol has the game's number and more values for it; F1 23 is sent as before (013).

### Changed
- The library processes all drives of Assetto Corsa once more, in the background, at the first start after this change. Drives of F1 23 stay as they are (013).

### Fixed
- Some practices of Assetto Corsa showed a tyre change on lap 1 that never happened. So the tyre temperatures and pressures of that lap were wrong, and the next lap was a new stint (013).
- The Lap page says so if a lap has no point on the track, instead of showing empty charts (013).

## [0.3.0] - 2027-01-01

Third version: features 011 and 012. The app records two games.

### Added
- **Assetto Corsa** (012): the recorder finds out by itself which game runs, and records Assetto Corsa too. It needs no setting in the game.
- The library shows practice drives of Assetto Corsa: laps, sectors, charts, braking zones, tyres, fuel, conditions and assists. Laps with all four wheels off the track don't count (012).
- Every page and the recorder window say which game a drive is from. Home has a choice of the game if the library has both (012).
- Races and other types of session of Assetto Corsa are recorded and wait: Home says how many. They appear once a version has been checked with a real recording of that type (012).

### Changed
- Laps of different games, circuits or layouts can't be compared (012).
- On Home, each circuit's map fills its card. Before, all circuits had the same scale (012).
- A circuit where no lap counts yet shows its map too, drawn from the fastest full lap (012).
- The library processes all sessions once more, in the background, at the first start after this change (ingest 1.6.1). The values of F1 23 stay the same.
- The live page says so if Assetto Corsa is recorded: it doesn't support that game yet (012).
- The project is called Racing Data Center everywhere (011): the command and the package are `rdc`, the folder and the repository `Racing_data_center`. Recordings, the library and the wheel's data stay as they are. The few places that keep the old name are in [`docs/old-names.md`](docs/old-names.md).
- The settings `F1DC_DATA_DIR` and `F1DC_ALLOW_SYNC_ROOT` are now `RDC_DATA_DIR` and `RDC_ALLOW_SYNC_ROOT`. The app stops if only the old one is set (011).

### Fixed
- When the recorder can't start, for example because of the data folder, its shortcut opens a window with the reason. Before, a click did nothing (011).

## [0.2.0] - 2026-12-30

Second version: features 007 to 010.

### Added
- **Fast start** (007): the library opens at once and processes new recordings in the background. New sessions appear by themselves, and the page shows the progress and names a recording it couldn't process.
- A library that stays open also picks up new recordings once the recorder is closed.
- **New pages** (008): Home, After the drive, Lap, Car, Race and Month, in light and dark mode. They start with the answer: where the time went and what to work on.
- **Braking zones** (008): found from your own laps, with the loss, the usual loss and how much the braking point varies.
- **Replay** of a lap, alone or against another (008).
- **Car setup** of every lap, compared between drives (008).
- The summary of a drive opens by itself when the recorder is closed (008).
- **Record button** (009): choose in the recorder window whether a drive will be saved. When you close the window, it asks which drives to keep. Everything is recorded until then, and in doubt a drive is kept.
- **Live page** (010): the race while you drive, on a second monitor. One view for driving, and one with everything: gaps, all cars, tyres, energy, engine, weather, warnings, and a ring with your place after a stop. Choose the lap and the tyre of the next stop to see what follows.
- The recorder window has a button "Live page", and `f1dc open --page live` does the same (010).
- **Notes of deleted drives** (009): the Month page still shows when and where you drove, and for how many laps. A note can be removed.
- `tools/check_pages.mjs`: opens every page with every drive of a copy of the library, uses every action and measures the times.
- `tools/check_fast_start.py`: measures the start and the answers, and compares all data before and after a change.

### Changed
- The app is called Racing Data Center in everything it shows, and `tools/install_shortcut.ps1` gives the shortcuts the new name (008). The project keeps its name for now.
- Laps with another session type or car type say so when they are compared (008, constitution 1.3.0).
- Race laps that the game marks as "in lap" count unless the car was really in the pit lane (008).
- The first normal lap after a lap out of the pits counts again. One late packet had marked it as a lap out of the pits.
- The library processes all sessions once more, in the background, at the first start after this change (ingest 1.5.0).
- The gap on the wheel is measured against a lap of the same car type, and on lap 1 never against one with other assists (010).
- Comparing two laps and opening a session are 2 to 5 times faster (007).
- Opening the library twice shows the one that is already running instead of an error (007).

### Removed
- The old pages, with their G-G diagram, and the package `uplot` (008).

### Fixed
- A drive shows the time it really started. It was late by the time the recorder had been open, up to 4 hours, and could be on the next day in the Month page (009).
- Deleting a drive can no longer leave half of it when it is interrupted (009).
- The time gap of two laps is taken at the same metre. It was up to 85 ms wrong at the line when a lap lacked its last metres (008).
- A restarted lap keeps only the values since its last restart (008).
- The formation lap no longer counts as a safety car lap (008).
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
