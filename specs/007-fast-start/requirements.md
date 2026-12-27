# Fast Start: Requirements

> Status: approved 2026-12-27
> Branch: `007-fast-start` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
Opening the library takes too long, above all after driving. The app reads every new recording before it shows anything, so the more you drove, the longer you wait. The library should appear at once, and new sessions should join it when they are ready.

### Measured today
On Enzo's PC, 2026-12-27, on a copy of the real library (47 sessions). Files were already in the disk cache, so the first start after switching on the PC is slower.

| What | Time |
|---|---|
| Processing 4 new recordings (456 MB) before anything opens | 11.6 s |
| Opening with nothing new, until the session list is ready (median of 6) | 3.57 s |
| … of which: until the browser is told to open | 3.0 s |
| … of which: checking whether something is new | 0.9 s |
| Loading Python and the libraries the server needs | 1.4 s |
| Answer for "Compare laps" (median of 5) | 0.6 s, 3.7 MB |
| Answer for one session's laps (median of 5) | 0.1 s |

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| Opening the library from the desktop shortcut | Opening the recorder window (decision 3) |
| Showing sessions while new ones are processed | New pages, charts and the mirrored map: next spec, `008` |
| Answer times of the existing pages | Assetto Corsa: `Implementation.md` |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | Performance is improved through a spec, before any code | 2026-12-27 |
| 2 | Where a time can't be improved, the reason is proven with a measurement | 2026-12-27 |
| 3 | Only the library is in this spec; it is the part that feels slow | 2026-12-27 |
| 4 | A recording in a data format the app doesn't know gives no message on the page. R2.4 is about recordings that fail while they are read | 2026-12-27 |

## 4. Glossary
| Term | Meaning |
|---|---|
| New recording | A raw log that isn't in the library yet |
| List ready | The answer with the session list has arrived completely |
| Warm start | The app's files are in the disk cache because it ran since the PC started |

## 5. Requirements

### R1. The library opens at once
**User story:** As the driver, I want the library to open right after I drive, so that I don't wait for recordings to be processed.

| ID | Acceptance criterion |
|---|---|
| R1.1 | WHEN the library is opened, the app SHALL have the list ready in ≤ 2.3 s (median of 6 warm starts), with or without new recordings |
| R1.2 | WHEN the library is opened, the app SHALL tell the browser to open in ≤ 0.5 s, and the browser SHALL NOT show a connection error |
| R1.3 | WHEN the library is opened while it is already running, the app SHALL open the running one in ≤ 1 s and SHALL NOT show an error |

### R2. New sessions appear by themselves
**User story:** As the driver, I want my new sessions to appear without reloading, so that I know they were saved.

| ID | Acceptance criterion |
|---|---|
| R2.1 | WHILE new recordings are processed, the app SHALL show the existing sessions and answer requests |
| R2.2 | WHEN a new session has been processed, the app SHALL show it in the list in ≤ 5 s, without a reload |
| R2.3 | WHILE recordings are processed, the app SHALL say so on the page |
| R2.4 | IF a recording can't be read, the app SHALL still process the others and SHALL name the one that failed |

### R3. Pages answer quickly
| ID | Acceptance criterion |
|---|---|
| R3.1 | "Compare laps" SHALL be answered in ≤ 0.35 s (median of 5) |
| R3.2 | One session's laps, stints and details SHALL each be answered in ≤ 0.03 s (median of 5) |

### R4. Nothing else changes
| ID | Acceptance criterion |
|---|---|
| R4.1 | Every existing answer of the app SHALL contain the same data as before |
| R4.2 | The processed files of every session SHALL be the same as before, apart from the time they were processed |
| R4.3 | IF the app is closed while recordings are processed, no recording SHALL be lost, and the next start SHALL finish the work |
| R4.4 | The recorder SHALL NOT change |

## 6. Quality limits
| ID | Limit |
|---|---|
| Q1 | No new dependency |
| Q2 | The app SHALL leave nothing running after it is closed |

## 7. Risks and open points
| Point | Impact | Action |
|---|---|---|
| About 1.4 s goes to loading Python and the server's libraries | The list can hardly be ready in under about 1.5 s without another server library or a program that always runs | Accepted limit, unless Enzo wants one of the two |
| R2.3 needs the page to know that processing is running | Small change to the HTTP API | Vault proposal before code |
| A session that is replaced while it is being read | The page could show an error for a moment | Design must exclude it |
| Closing the app while a recording is compressed | An incomplete copy can stay next to the original; the original is kept | Covered by R4.3; design must clean it up |
| The first start after switching on the PC wasn't measured | It is slower than R1.1 | Enzo opens the library once after a restart; record the time in `verification.md` |
