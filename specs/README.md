# Specs

One folder per feature. From 007 on, each has `requirements.md`, `design.md`, `verification.md` and `tasks.md`, following `C:\Projects\SysDev\Standards\Spec Template.md`.

001 to 006 were made with spec-kit and stay as they are: `spec.md` is what and why, `plan.md` is how, and `tasks.md` is the steps with the measured results.

| # | Feature | What it gives you | Status |
|---|---|---|---|
| [001](001-session-capture-library/spec.md) | Session capture and library | Every session recorded and browsable | Implemented, 2 checks pending |
| [002](002-lap-telemetry-analysis/spec.md) | Lap telemetry analysis | Two laps compared metre by metre | Implemented |
| [003](003-car-and-race-data/spec.md) | Car and race data | Tyres, energy, damage, field, timeline, session deletion | Implemented |
| [004](004-live-wheel-feed/spec.md) | Live wheel feed | Live data on the steering wheel | Implemented |
| [005](005-wheelbase-port-detection/spec.md) | Wheelbase port detection | The Wheelbase is found by its USB ID | Implemented |
| [006](006-split-session-recordings/spec.md) | Split session recordings | A session recorded in several files is one session | Implemented |
| [007](007-fast-start/requirements.md) | Fast start | The library opens at once, and new sessions appear when ready | Implemented |
| [008](008-new-pages/requirements.md) | New pages | Pages that start with the answer: where the time went and what to work on | Implemented |
| [009](009-record-button/requirements.md) | Record button | Choose which drives are saved, without risk of losing one | Implemented |
| [010](010-live-page/requirements.md) | Live page | A race engineer's screen beside the game, with a plan for the next stop | Implemented |
| [011](011-rename/requirements.md) | Rename | One name everywhere: Racing Data Center | Implemented, Strategists pending |
| [012](012-assetto-corsa/requirements.md) | Assetto Corsa | A second game in the recorder and the library | Implemented, checks with normal drives pending |

`f1dc` in specs 001 to 010 is called `rdc` today ([old names](../docs/old-names.md)).

Pending checks and what comes next: [`Implementation.md`](../Implementation.md).
