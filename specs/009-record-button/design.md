# Record Button: Design

> Status: approved 2026-12-28
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
The recorder keeps writing everything. The button only changes a mark that the recorder window keeps for each drive. Closing the window ends the recorder, lists its drives, asks, deletes, and then starts the library as today.

```mermaid
sequenceDiagram
  participant D as Driver
  participant W as Recorder window
  participant R as Recorder
  participant S as Status file
  participant C as f1dc window (child process)
  participant L as Library
  D->>W: turns saving off, drives, closes the window
  W->>R: end
  W->>S: "choosing", again every 2 s
  Note over L: sees that the recorder isn't stopped, so it waits
  W->>C: list the drives since the window opened
  C-->>W: circuit, type, time, minutes, laps
  W->>D: the question
  D->>W: confirms
  W->>C: delete these drives
  C-->>W: result of each drive
  W->>S: "stopped"
  W->>L: start, as today
  L->>D: summary of the newest drive that was kept
```

### Measured before writing this
On a copy of the real library, 2026-12-28.

| What | Result | Used for |
|---|---|---|
| Finished laps in the game's own lap list (Session History), read from the last 8 MB of a recording | equal to the library for 47 of 47 drives | D3, R7.1 |
| Lap counter minus one | equal for 44 of 47: one short when a race is finished | rejected |
| Length from the first and last session time | within 1 s for 47 of 47 | D3, R3.2 |
| Circuit and type from the same 8 MB | right for 47 of 47 | D3, R3.2 |
| Time to read those 8 MB | ≤ 11 ms | R3.1 |
| Packets per second while driving, 16 recordings | about 350 (600 at the 120 Hz setting) | D2 |
| Packets per second in menus; while paused | ≤ 23; none | D2 |

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | The mark of each drive lives in the recorder window. The recorder isn't told | Tell the recorder not to write | A wrong press loses nothing, and the capture code doesn't change | R2.3, Q1, Q2 |
| D2 | The button marks a drive only while its data arrives (≥ 100 packets per second). Turning saving **on** also marks the last drive while nothing arrives | The button always marks the last session seen | In the menu, the status still names the finished drive. Turning saving off there means the next drive, not the good one just finished. In doubt, a drive starts on "Keep" | R1.4, R2.1, R2.2 |
| D3 | What the question shows is read from the recordings, not from the window's memory | Collect it from the status every 0.5 s | The recordings are complete and give the exact number of laps. The window can miss a short drive | R3.2, R7.1 |
| D4 | While the driver chooses, the window writes the state `choosing` in the status file | A new signal to the library | An open library already waits while the state isn't "stopped". If the window dies, the state gets old after 10 s and everything is processed: nothing is lost | R4.1, R5.2 |
| D5 | Processing leaves out unwanted drives while the window is open, and all drives of the window while the state is `choosing`. The window writes them in `window.json` | Leave out every drive of an open window | Opening the library between two drives still shows the finished ones, as today | R5.1 |
| D6 | Listing and deleting run in a child process, `f1dc window` | Do it inside the window | The window stays quick and keeps writing its state. A mistake there can't close it | R3.1, Q3 |
| D7 | Deleting uses the code of `delete_session`: rename everything first, undo if one fails, then remove | New code | It is tested, and it never leaves a drive half deleted | R3.6, R4.2 |
| D8 | Notes are in `deleted_drives.json`, in the data folder and outside `derived/` | In `derived/` | `derived/` may be removed and built again | R7.10 |
| D9 | The note is saved before the drive is deleted, and taken back if deleting fails | After | A drive never disappears without its note | R7.3 |
| D11 | The start of a drive is the time in the name of its first recording, everywhere. Ingest 1.4.0 corrects the library, which processes all drives once more | Correct only the notes | The library added the time since the recorder was opened: 47 of 47 drives were late, 12 of them by over an hour. A note would have shown another time than its drive. Approved by Enzo on 2026-12-28 | R3.2, R7.1 |
| D10 | A drive that is partly in the library from an earlier window isn't deleted if its new part was already processed | Rebuild the session from what is left | Very rare. Keeping it is safe, and it can be deleted in the library | R2.5, R4.2 |

## 3. Structure
| File | Change | Responsibility |
|---|---|---|
| `src/f1dc/launcher/app.py` | changed | Button, state in words, ending the recorder, starting the child processes |
| `src/f1dc/launcher/marks.py` | new | Which drive is saved or unwanted (D2). No window code, so it is tested alone |
| `src/f1dc/launcher/question.py` | new | The question, drawn in the same window |
| `src/f1dc/ingest/recorded.py` | new | The drives of a window, read from the end of their recordings |
| `src/f1dc/store/window.py` | new | Reading and writing `window.json` |
| `src/f1dc/store/journal.py` | new | What is being deleted, to undo or finish it after an interruption (4.6) |
| `src/f1dc/store/recorder.py` | new | Reads the status again when Windows refuses it for a moment |
| `src/f1dc/store/notes.py` | new | Reading, adding and removing notes |
| `src/f1dc/store/delete.py` | changed | Common deletion code; deleting drives of a window; notes |
| `src/f1dc/ingest/pipeline.py` | changed | Leaves out the drives of D5 |
| `src/f1dc/ingest/sessionizer.py` | changed | Right start and end of a session (D11) |
| `src/f1dc/api/processing.py` | changed | The first run also waits while the state is `choosing` |
| `src/f1dc/api/routes/car.py` | changed | Routes of the notes |
| `src/f1dc/cli/main.py` | changed | `f1dc window list` and `f1dc window delete`, not shown in the help |
| `frontend/src/api.ts`, `drives.ts`, `pages/Month.tsx`, `pages/month/Notes.tsx` | changed, new | Notes on the Month page |
| `frontend/src/parts/RecordingStatus.tsx`, `DeleteDrive.tsx` | changed | The state `choosing`; the text about the note |

`src/f1dc/capture/` and `src/f1dc/live/` don't change (Q1). The window uses `write_status` and `RecorderStatus`, which exist.

## 4. Interfaces and data
### 4.1 `window.json`, in the data folder
Written by the window when it opens, and when an unwanted drive ends or changes its mark. Removed after the question, and when a new window opens.
```json
{ "opened_at": 1798427864.65, "unwanted": ["4682648233049246942"] }
```
It counts only while the recorder status isn't stopped. If it is missing or damaged, nothing is left out.

### 4.2 `f1dc window list --since TIME`
Prints one JSON object with the drives whose recording started at or after `TIME`, oldest first. Recordings of the same session are one drive (R2.4).
```json
{ "drives": [ { "session_uid": "4682648233049246942", "started_at": "2026-10-24T14:19:04Z",
    "track_id": 16, "track_name": "Interlagos", "session_type": 10, "session_type_name": "Race",
    "duration_s": 5959.1, "full_laps": 71, "last_lap": 71, "bytes": 2200000000,
    "locked": null } ] }
```
- **End of the recording:** find the first place in the last 8 MB where four records in a row fit, then read on. Parsers are chosen by (format, id, version), as everywhere (constitution III). Unknown packets are skipped.
- **Laps:** entries with a time in the last Session History of the driver's car, also laps from before the recording began, because the game still lists them. The library counts the same way.
- **Not a drive (R3.8):** recordings under 100 kB in total (`SMALL_SESSION_BYTES`), and those without a Session packet that are under that size.
- **Unreadable:** a larger recording that can't be read is listed with `null` values and "Unknown circuit", so the driver can still keep or delete it. It leaves no note.
- `locked`: `null`, or the reason why it can't be deleted: `"starred"` (R4.4) or `"earlier_part"` (D10).

### 4.3 `f1dc window delete --since TIME [--listed TIME] UID [UID ...]`
- `--listed`: when the window listed its drives. A drive that was recorded further after that is refused, for example by a second window.
- Refuses any drive that `list` wouldn't give (R4.3) or that is locked.
- Takes the write lock, trying again every 0.2 s for up to 60 s. While it waits, it prints `{"waiting": "<who has the lock>"}` once. With the lock, it prints `{"working": true}` before it changes anything, and the window takes "Keep everything" away.
- Then prints one line per drive: `{"session_uid": "…", "deleted": true}` or `{"session_uid": "…", "deleted": false, "reason": "…"}`. One failure doesn't stop the others.
- Deletes only recordings that started since `TIME` (R2.5), and the session in the library if all its recordings are among them.

### 4.4 `deleted_drives.json`, in the data folder
```json
[ { "session_uid": "4682648233049246942", "started_at": "2026-10-24T14:19:04Z",
    "track_id": 16, "session_type": 10, "duration_s": 5959.1, "full_laps": 71 } ]
```
- `session_uid` is there only to know that it is the same drive (R7.9). Names of circuits and types are added when it is read.
- Written only while holding the write lock, to a temporary file that is then renamed.
- A damaged file is never overwritten: deleting a drive is then refused with the reason (R7.3).
- No note when the drive has no full lap, when a part of it stays, or when the same drive already has one.

### 4.5 Routes
| Route | Answer |
|---|---|
| `GET /api/deleted-drives` | `{ "items": [ { …note, "track_name", "session_type_name" } ] }`, newest first, without drives that are in the library |
| `DELETE /api/deleted-drives/{session_uid}` | `{ "removed": true }`; 404 `note_not_found`; 409 `busy` |
| `DELETE /api/sessions/{uid}` | As today, and it leaves a note |
| `GET /api/status` | `state` can be `choosing` |

### 4.6 `deleting.json`, in the data folder
Several files can't be renamed in one step, so an interruption could leave half a drive. Each deletion is therefore written down first:
1. Write the entry: every file with its hidden name, and whether this deletion adds the note.
2. Add the note, and rename everything.
3. Look once more: a new recording, a star, or being recorded refuses it.
4. Mark the entry as final, by replacing the file. **This one step is the deletion.**
5. Remove the hidden files, then the entry.

The next processing or deletion undoes an entry that isn't final and finishes one that is. A damaged file is never guessed at: processing and deleting then stop with the reason.

## 5. Behaviour
### 5.1 The window while recording
| Situation | Big text | Line below | Button |
|---|---|---|---|
| Driving, saving on | Recording (green) | "Interlagos, Race, lap 12" and "This drive will be saved" | Turn saving off |
| Driving, saving off | Not saving (amber) | "Interlagos, Race, lap 12" and "This drive will not be saved. You choose when you close this window" | Turn saving on |
| No drive | Listening (blue) | "The next drive will be saved", or "will not be saved" | As above |
| Problem | As today | As today | Hidden while the recorder doesn't run |

- `marks.py` gets each status (every 0.5 s) and each press. It keeps the position of the button, the mark of each drive, and the packets per second from two statuses.
- Nothing arrives and the button turns saving **off**: only the position changes. If the same drive goes on, for example after a pause, it is marked at the next status.
- Nothing arrives and the button turns saving **on**: the last drive is marked as saved too.
- A recorder that is started again keeps position and marks (R1.6).
- The button is reached with Tab and pressed with Space or Enter (R1.7).

### 5.2 Closing
1. End the wheel feed and the recorder, as today. If the recorder doesn't end, close without a question: everything is kept.
2. Write the state `choosing`, and again every 2 s until step 6.
3. `f1dc window list`. The window says "Looking at your drives". After 10 s without an answer, or with an error, everything is kept and step 6 follows.
4. No drives: step 6. Otherwise the question.
5. On confirming with at least one "Delete": `f1dc window delete`, and the window says "Deleting". If it has to wait for the library, it says so and offers "Keep everything".
6. Remove `window.json`, write "stopped", start the library as today if at least one drive was kept, and close. If a drive couldn't be deleted, first show which one and why, with "Close".

### 5.3 The question
- One row per drive: circuit and type, start time, minutes, last lap, and two choices, "Keep" and "Delete". A locked drive has only "Keep" and says why.
- Below: "Deleting can't be undone. Only a note stays in the Month page.", only while a drive is on "Delete".
- **Confirm button:** "Keep all", "Delete 1, keep 1", or "Delete all 2".
- **Keys:** the focus starts on the confirm button when all are on "Keep", so Enter confirms. Otherwise it starts on the first choice, and Enter does nothing until the driver moves to the button (R3.10).
- `Esc` and the X keep everything (R3.7).
- More than 6 drives scroll.

### 5.4 The library
- `pipeline._ingest_all` leaves out a session if the status isn't stopped and either it is in `unwanted`, or the state is `choosing` and one of its recordings started at or after `opened_at`.
- `Processing._first_run` waits while the state is `choosing`. Later runs already wait until the recorder is stopped.
- The summary needs no change: deleted recordings are gone before the recorder counts as stopped (R5.3, R5.4).
- The line at the top of the pages says "Waiting for your choice in the recorder window." while the state is `choosing`.

### 5.5 The Month page
- `monthTotals`, `monthsWithDrives` and the calendar also get the notes. `newBests` doesn't (R7.6).
- A note is its own button on its day: dashed border, quiet text, "Monza, 7 laps, deleted". Several notes of a day and circuit are one button with "3 drives, deleted".
- Choosing it opens the box below the calendar, as for several drives today, with type, time, minutes and laps, and "Remove from the month". That asks "Remove this note? It can't be brought back." with "Remove" and "Keep it".
- The delete window says: "The drive and its original recording are removed for good. Only a note stays in the Month page: circuit, type, time and number of laps." Without a full lap, the second sentence is left out.

## 6. Errors and limits
| Case | Detection | Response | Req |
|---|---|---|---|
| The window crashes, or the PC restarts | The status gets old after 10 s | Everything is processed and kept | R4.1 |
| A recording is open in another program | The rename fails | Undone for that drive; its name and the reason are shown; the others go on | R4.2 |
| The library is processing at that moment | The lock is taken | Wait up to 60 s, with "Keep everything" | R4.2 |
| Some files can't be removed after the rename | As today | They stay hidden and can't come back; the window names them, and the next processing tries again | R4.2 |
| The delete command is ended at any moment | `deleting.json` is there | Undone or finished at the next processing or deletion (4.6) | R4.2 |
| The PC sleeps during the question | The status gets old | The drives may be processed and shown until the answer comes; it still counts | R5.1 |
| The recorder is ended by force, so up to 1 MB at the end may be missing | As before this feature | None here: #19 of `Implementation.md` | R3.2 |
| The note can't be saved | Error while writing | The drive isn't deleted | R7.3 |
| The recording ends in the middle of a packet | Always possible: the recorder is ended from outside | Read up to the last complete one, as today | R3.2 |
| The library was opened in the middle and shows a saved drive that is then deleted | It is in `derived/` | Both are deleted, and the list on the page changes at its next look (≤ 5 s) | R5.1 |

**A limit of R5.1:** a drive with saving **on** is visible if the library is opened before the window is closed, as today. If the driver then chooses "Delete", it disappears. An unwanted drive is never visible.

## 7. Before code
| Step | Who |
|---|---|
| Amendment of the constitution (section 8) | Enzo approves the text together with this design |
| Vault branch `proposal/009-record-button`: `Launcher and CLI`, `Recorder status`, `Process control`, `Raw capture files`, `F1DC HTTP API`, `Ingest`, `Data store`, `Analysis and API` and `Web app` change | Claude writes it after Enzo agrees to the branch; Enzo approves it before any code |

## 8. Amendment of the constitution, version 1.4.0
Principle I is marked non-negotiable, so it needs Enzo's explicit approval.

**Principle I**, after the sentence about removing a whole recording:

> Removing a session MAY leave a note of it: when it was driven, where, its type, its length and its number of full laps. A note is the only information that can't be rebuilt from raw logs, so nothing but the calendar of what was driven may use it.

**Technology Constraints**, the user interface is read-only "with exactly one exception" becomes "with exactly two exceptions":

> (1) permanently deleting a session, with the conditions it has today; (2) removing the note of a deleted session, which the page asks about once.

Added after it:

> When the recorder window is closed, it MAY delete sessions that it recorded itself. Each one MUST be listed with its own choice, sessions recorded with saving on MUST start as kept, the owner MUST confirm with a button that says how many are deleted, and every other way of ending the window MUST keep them all. The circuit name isn't typed there.

**Why:** the owner wants to use the live data without filling the library, and to see all driving in the calendar (requirements, decisions 2, 3, 6, 8 and 11).
