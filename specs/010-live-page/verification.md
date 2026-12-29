# Live Page: Verification

> Status: plan approved 2026-12-28
> Requirements: `requirements.md` · Design: `design.md` · Tasks: `tasks.md`

## 1. Setup
| Item | Value |
|---|---|
| PC | Enzo's, Windows 10, Python 3.13, Node 22, Edge. Nothing heavy running while times are measured |
| Library | A copy of `C:\F1Data` in a temporary folder. **The real folder is only read** |
| Drives | Copies of real recordings, sent again at their real speed over UDP. **Enzo's recorder and wheel are closed**, or other ports are used |
| Races | Bahrain 57 laps (2 stops, 3 penalties), Suzuka 53, Abu Dhabi 58, Interlagos 71 wet, Interlagos 36 and 31 (rain begins), Losail or Austria (short), a time trial |
| Truth | What the library says after the drive, and what happened later in the same recording |
| Tools | `pytest`, `npm test`, `tools/check_live.py` (new: sends a recording and compares), `tools/check_pages.mjs live` (new part) |

## 2. Checks
Method: **I** inspection · **A** analysis · **D** demonstration · **T** test.
Result: ⬜ not run · ✅ pass · ❌ fail · ⚠️ exception accepted by Enzo.

### The page and its states
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R1.1 | T | Real recorder, live service and library; saving on, then off | The page shows the drive both times | ⬜ | | |
| R1.2, R1.7 | T | Send a race, then a time trial, with the page open | The second one shows without a reload; the first one's last state stays until then | ⬜ | | |
| R1.3 | T | No recorder; then a recorder without a drive | The two sentences | ⬜ | | |
| R1.4 | T | Stop sending for 30 s, then go on | Greyed within 3 s, seconds counted, live again within 1 s | ⬜ | | |
| R1.5 | T | End the live service, then the recorder, then the library, each during a drive | The right name each time within 11 s; no value looks live | ⬜ | | |
| R1.6 | T | Open the page on lap 30 of the Bahrain race while it is recorded | Live values in ≤ 2 s; laps, tyres, stops and events equal to a page open from the start, in ≤ 15 s | ⬜ | | |

### While driving
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R2.1, R2.3, R2.4 | T | Page check at 1920 × 1080 and 1920 × 940 through a whole race, every 5 s | Every value there; no box moves by more than 1 px; no scrolling | ⬜ | | |
| R2.2 | T | Measure the text sizes | Main numbers ≥ 70 px, explaining text ≥ 40 px, names ≥ 30 px | ⬜ | | |
| R2.2 | D | Enzo looks at it from his seat | He can read every main value at a glance | ⬜ | | |

### Everything
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1, R7.1, R7.3, R7.4 | T | Every lap of 3 races and the time trial, live against the library | Lap and sector times equal, "counts" equal, gap at the line within 50 ms of the lap time difference | ⬜ | | |
| R3.2, R3.7 | T | Gaps live against the library's race page at each line of 3 races | Position equal; gap within 0.1 s for 95 % and 0.3 s for all, without cars in the pits | ⬜ | | |
| R3.3 | T | Page check: cars against the position in the packets; a yellow part from a real recording | Within 3 px; the yellow part at the right metres | ⬜ | | |
| R3.4 to R3.6 | T | Values against the packets of the same moment | Equal | ⬜ | | |
| R3.8 | T | `decode_forecast` on bytes of a real recording; the two races with rain | Bytes right; the forecast of rain right within 1 minute | ⬜ | | |
| R3.9, R3.10 | T | Laps and events of 2 races against the library | Equal; newest first | ⬜ | | |
| R3.11 | T | Page check at 1920 × 940 | The named parts are visible without scrolling | ⬜ | | |

### The plan
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1, R4.2, R4.13, R4.14 | T | Page check: mouse, arrow keys, boxes, tyre; reload | The plan changes each time in ≤ 0.1 s and is there after the reload | ⬜ | | |
| R4.3, R4.6 | T | Forecast of the wear at every lap for 5 and 10 laps later, 3 dry races | Middle of the error ≤ 3 points, 95 % ≤ 8 points | ⬜ | | |
| R4.4 | T | Every stop of the real races: time lost against the forecast at the moment of entering | Middle of the error ≤ 1 s for the driver's stops; the source is named | ⬜ | | |
| R4.4 | T | A circuit without a published value and without earlier races, before any stop | "Not known", and the game's position | ⬜ | | |
| R4.5, R4.7, R4.15 | T | The driver's 10 stops of the real races: forecast at the moment of entering | Position right in ≥ 8 of 10, and the ring shows the same neighbours as the forecast | ⬜ | | |
| R4.8 | T | `forecast.test.ts`: one type, two types, rain tyre used | Warns only in the first case | ⬜ | | |
| R4.9 | T | Position with penalties in the wet Interlagos race, on the last lap (Bahrain has no final result) | Equal to the final result of the game | ⬜ | | |
| R4.10 | T | A real recording with a safety car | "Not known" while it is out, in both views | ⬜ | | |
| R4.11, R4.12 | T | Bahrain race: plan lap 16, stop there; plan lap 10, stop on 16 | The comparison and an empty plan; "passed" from lap 11, never in the pits | ⬜ | | |

### Warnings
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.4, R5.5 | T | `warnings.test.ts`: every row of design 5.5, at both limits, and two at once | Starts, ends and order as written; no change more often than once in 2 s at a limit | ⬜ | | |
| R5.1 | T | All warnings of 5 real races in a list | Each one has its reason in the recording; rain warned 30 min before it began | ⬜ | | |
| R5.2, R5.6 | I | Every text, and the page without colour | Words and number in each; no sound in the code | ⬜ | | |
| R5.3 | T | All real races, and one with +12 °C added | No warning in a normal race; one in the changed race | ⬜ | | |
| R5.7 | T | The five races with penalties | "Next gives 3 s" before every one of the 14 penalties | ⬜ | | |

### Kinds of drive
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R6.1, R6.2 | T | Page check in a race and in the time trial | All parts in the same places, with a sentence where there is nothing | ⬜ | | |
| R6.3 | T | A real practice or qualifying | Order by best lap, no plan and no ring | ⬜ | | |
| R6.4 | T | Take each value out of the messages, one at a time | "–", and no error | ⬜ | | |
| R7.2 | T | A lap of another car type that is faster, in a copy of the library | It isn't the reference; the name says date and what differs | ⬜ | | |

### Limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1 | T | 5 minutes at the real speed: packet sent to value on the page | 95 % ≤ 100 ms | ⬜ | | |
| Q2 | T | Page check on this PC, both views | ≥ 30 pictures per second, none longer than 100 ms | ⬜ | | |
| Q3 | T | The same recording with and without the page, with reading the drive so far | Same packets in the file; the wheel's frames equal in number and content; packet to serial ≤ 20 ms for 95 % | ⬜ | | |
| Q4 | T | 10 minutes: library and live service | ≤ 10 % of the processor, ≤ 300 MB | ⬜ | | |
| Q5 | T | Make each new part fail once; port 20779 taken | Recorder and wheel go on; the page says what is wrong | ⬜ | | |
| Q6, Q7 | I | Changed files; `pyproject.toml`, `package.json` | Nothing in `capture/`; no new package | ⬜ | | |
| Q8 | T | The page checks of spec 008, both modes | Contrast ≥ 4.5:1, everything usable with the keyboard | ⬜ | | |
| D13 | T | The wheel's gap on 3 races, before and after | Differs only where the best earlier lap had another car type, or by the metre correction | ⬜ | | |
| D6 | T | `open --page live` with an unprocessed drive, recorder open, then closed | Nothing is processed until the recorder window closes | ⬜ | | |
| All | D | **Enzo drives:** some laps with the page on his second monitor, changing the plan in a pause | It works, the game runs as smoothly as before, and the wheel shows its data | ⬜ | | |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
