# Record Button: Requirements

> Status: approved 2026-12-28 (R5.1 corrected with the design)
> Branch: `009-record-button` · Design: `design.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Goal
Today every drive is saved while the recorder window is open. To use the wheel's live data without filling the library with test drives, the driver has to delete each of them afterwards, in the library, by typing the circuit name.

The result wanted: one button in the recorder window says whether a drive will be saved, and closing the window lets the driver check that choice for every drive. The wheel works the same in both cases. A wrong press, or a forgotten one, never loses a drive.

Deleting also removes the drive from the Month page, so the month shows what was kept and not what was driven. A small note of each deleted drive corrects that.

## 2. Scope
| In | Out (and where it is logged) |
|---|---|
| A button "Saving on / Saving off" in the recorder window | Pressing it from the wheel (`Implementation.md` #14) |
| Choosing, when the window is closed, which of its drives to keep and which to delete | A keyboard shortcut that works inside the game (decision 7) |
| A note of each deleted drive, shown on the Month page | Notes of drives deleted before this feature: nothing is left of them |
| The summary after a drive leaves deleted drives out | Saving only part of a drive (decision 4) |
| | The Live page (its own spec) |

## 3. Decisions
| # | Decision | Date |
|---|---|---|
| 1 | Saving is on each time the window opens, because a drive that isn't recorded can't be recovered. The button turns it off | 2026-12-27 |
| 2 | With saving off, the drive is still written to disk, and deleted afterwards. The recorder itself doesn't change | 2026-12-28 |
| 3 | Closing the window asks what to delete, and each drive can be kept or deleted by itself | 2026-12-28 |
| 4 | The button's position at the end of a drive decides for the whole drive | 2026-12-28 |
| 5 | The summary still opens only when the window is closed, for the newest saved drive with a lap that counts | 2026-12-28 |
| 6 | The question lists every drive of the window, also those with saving on. The button only decides whether a drive starts on "Keep" or on "Delete" | 2026-12-28 |
| 7 | No keyboard shortcut for now | 2026-12-28 |
| 8 | A deleted drive leaves a note for the Month page, whether it is deleted in the question or in the library | 2026-12-28 |
| 9 | Notes count in the totals of the month | 2026-12-28 |
| 10 | A note doesn't hold the best lap time, because without the recording the lap can't be opened, compared or checked | 2026-12-28 |
| 11 | A note can be removed too | 2026-12-28 |

## 4. Glossary
| Term | Meaning |
|---|---|
| Drive | One session of the game: a practice, a qualifying, a race or a time trial. A race weekend has several |
| End of a drive | The game starts another session, or the recorder window is closed |
| Saved drive | A drive that ended with saving on. It starts on "Keep" in the question |
| Unwanted drive | A drive that ended with saving off. It starts on "Delete" in the question |
| The question | What the window asks when it is closed: which of its drives to keep |
| Full lap | A lap with a lap time, as in spec 008 |
| Note | What stays of a deleted drive: start time, circuit, type, length in minutes and number of full laps |

## 5. Requirements
### R1. The button
**User story:** As the driver, I want to turn saving off with one click, so that test drives don't end up in my library.

| ID | Acceptance criterion |
|---|---|
| R1.1 | WHEN the recorder window opens, saving SHALL be on |
| R1.2 | WHEN the button is pressed, saving SHALL change between on and off, and the window SHALL show it in ≤ 0.5 s |
| R1.3 | The window SHALL always say whether the current drive will be saved, in words and not only by colour |
| R1.4 | WHILE no drive is running, the button SHALL work, and its position SHALL count for the next drive |
| R1.5 | WHEN a drive ends, the button SHALL keep its position for the next drive |
| R1.6 | IF the recorder stops unexpectedly and the window starts it again, the button SHALL keep its position |
| R1.7 | The button SHALL be usable with the mouse and with the keyboard while the window has the focus |

### R2. Which drives are unwanted
**User story:** As the driver, I want to decide until the last moment, so that I can still save a drive that turned out well.

| ID | Acceptance criterion |
|---|---|
| R2.1 | WHEN a drive ends with saving off, the whole drive SHALL be unwanted, also the part driven with saving on |
| R2.2 | WHEN a drive ends with saving on, the whole drive SHALL be saved, also the part driven with saving off |
| R2.3 | WHILE saving is off, every packet SHALL still be written as today |
| R2.4 | IF a drive has several recordings because the recorder was started again in the same window, they SHALL be one drive |
| R2.5 | IF a part of the same session was recorded in an earlier window, that part SHALL NOT be deleted |

### R3. The question
**User story:** As the driver, I want to choose for each drive, so that I can keep one race and delete the other.

| ID | Acceptance criterion |
|---|---|
| R3.1 | WHEN the window is closed and it recorded at least one drive, the app SHALL ask in ≤ 2 s which drives to keep |
| R3.2 | The question SHALL show for each drive of this window its circuit, type, start time, length in minutes and last lap reached |
| R3.3 | Each drive SHALL have its own choice between "Keep" and "Delete". A saved drive SHALL start on "Keep", an unwanted one on "Delete" |
| R3.4 | The button that confirms SHALL say how many drives will be deleted and kept, for example "Delete 1, keep 1", or "Keep all" when none is deleted |
| R3.5 | WHILE at least one drive is on "Delete", the question SHALL say that deleting can't be undone |
| R3.6 | WHEN the driver confirms, exactly the drives on "Delete" SHALL be deleted, with their original recordings |
| R3.7 | IF the question is closed without confirming, every drive SHALL be kept |
| R3.8 | IF the window recorded no drive, it SHALL close without a question. Recordings of the game's menus aren't drives |
| R3.9 | WHILE the question is open, nothing SHALL be deleted, for as long as the driver takes |
| R3.10 | WHILE every drive is on "Keep", Enter SHALL confirm, so keeping everything takes one key. WHILE one is on "Delete", Enter alone SHALL NOT delete it: the driver has to choose the button |

### R4. Nothing is lost by mistake
**User story:** As the driver, I want every doubt to end with the drive being kept, because it can't be recorded again.

| ID | Acceptance criterion |
|---|---|
| R4.1 | IF the window ends in another way than being closed, such as a crash or a PC restart, every drive SHALL be kept and appear in the library |
| R4.2 | IF a recording can't be deleted, the app SHALL name the drive and the reason, and SHALL keep what is left readable |
| R4.3 | Drives that weren't recorded by this window SHALL NOT be shown or deleted |
| R4.4 | IF a drive is marked as kept permanently, it SHALL NOT be deleted |

### R5. The library and the summary
**User story:** As the driver, I want the library to show only what I chose to keep.

| ID | Acceptance criterion |
|---|---|
| R5.1 | A deleted drive SHALL NOT appear in the library, apart from its note (R7). IF the library was opened before the window was closed, a saved drive may show there until it is deleted; an unwanted drive SHALL NOT |
| R5.2 | WHILE the question is open, the library SHALL NOT process the drives of this window |
| R5.3 | WHEN the question is answered, the summary SHALL open as today, for the newest drive that was kept and has a lap that counts |
| R5.4 | IF no such drive was kept, no page SHALL open |

### R6. The wheel
| ID | Acceptance criterion |
|---|---|
| R6.1 | The wheel SHALL get the same data with saving on and off |
| R6.2 | WHEN the button is pressed, the data sent to the wheel SHALL NOT be interrupted |

### R7. The note of a deleted drive
**User story:** As the driver, I want the Month page to show all my driving, so that deleting a test drive doesn't change how much I drove.

| ID | Acceptance criterion |
|---|---|
| R7.1 | WHEN a drive with at least one full lap is deleted, the app SHALL keep a note of it, from the question, the library and the `f1dc delete` command alike |
| R7.2 | The note SHALL hold only what the glossary lists: no lap times, no setup and no driving data |
| R7.3 | IF the note can't be saved, the drive SHALL NOT be deleted, and the app SHALL show the reason |
| R7.4 | The Month page SHALL show the note on its day with the circuit, the laps and the word "deleted", told apart from the other drives not only by colour |
| R7.5 | The totals of the month SHALL count the time, drives, full laps, circuits and days of the notes |
| R7.6 | A note SHALL NOT count as a new best lap, and SHALL NOT appear on any other page |
| R7.7 | WHEN a note is chosen, the page SHALL show what it holds and a button "Remove from the month", and SHALL NOT try to open a summary |
| R7.8 | WHEN that button is pressed, the app SHALL ask once, and then remove the note for good |
| R7.9 | IF the same drive is in the library, for example because a part of it was kept, only the drive SHALL be shown and counted |
| R7.10 | Processing all sessions again SHALL NOT remove or change a note |
| R7.11 | The warnings before deleting SHALL say that only the note stays |

## 6. Quality limits
| ID | Limit |
|---|---|
| Q1 | `src/f1dc/capture/` and `src/f1dc/live/` don't change |
| Q2 | Packet loss with saving off is the same as with saving on |
| Q3 | Deleting takes ≤ 3 s for a drive of 99 minutes |
| Q4 | The summary times of spec 008 (R4.6) hold, counted from the answer |
| Q5 | No new package |
| Q6 | The Month page keeps its limits of spec 008 with 1,000 notes |

## 7. Risks and open points
| # | Point | Impact | Action |
|---|---|---|---|
| 1 | An unwanted drive uses about 1.3 GB per hour until the window is closed | A full disk stops the recorder | The window already warns below 15 GB. The question frees the space |
| 2 | Saving is left off by mistake | A good drive is on the list of unwanted ones | The window says so all the time, and the question lists it before anything is deleted |
| 3 | The library treats the recorder as stopped 10 s after it ends | It could process an unwanted drive while the question is open | The design must solve it (R5.2) |
| 4 | In full screen, the driver has to leave the game to press the button | Less practical while driving | The end of the drive decides, and the question lets every choice be changed. No shortcut for now (decision 7) |
| 5 | The summary waits for the answer, also when every drive is kept | One more key than today after each drive | Accepted by asking about every drive (decision 6); R3.10 keeps it to one key |
| 6 | A saved drive can be deleted without typing the circuit name, unlike in the library | A wrong click could lose a good drive | It starts on "Keep", so it takes a change and a confirmation; the button says how many will be deleted (R3.4) |
| 7 | A note can't be rebuilt from the recordings, unlike everything else in the library | It could go against principle I of the constitution, and it is lost if its file is lost | The design checks the rule, and asks Enzo if it has to change |
| 8 | In the question the drive isn't processed yet, so its number of full laps comes from the recorder's lap counter | The note could be wrong by a lap | The design says how the number is found, and it is compared with real drives |
