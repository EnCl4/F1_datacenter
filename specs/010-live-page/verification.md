# Live Page: Verification

> Status: every check run on 2026-12-29. Enzo accepted three exceptions on 2026-12-30 (3)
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
| R1.1 | T | Real recorder, live service and library; saving on, then off | The page shows the drive both times | ✅ | Enzo's own drive with the real recorder, and `test_live_service.py`. The recorder passes packets on in both cases (009, R2.3) | 2026-12-29 |
| R1.2, R1.7 | T | Send a race, then a time trial, with the page open | The second one shows without a reload; the first one's last state stays until then | ✅ | `test_hub.py`, `stream.test.ts` | 2026-12-29 |
| R1.3 | T | No recorder; then a recorder without a drive | The two sentences | ✅ | `tools/check_pages.mjs live` | 2026-12-29 |
| R1.4 | T | Stop sending for 30 s, then go on | Greyed within 3 s, seconds counted, live again within 1 s | ✅ | `tools/check_pages.mjs live`, and the Bahrain race paused by hand | 2026-12-29 |
| R1.5 | T | End the live service, then the recorder, then the library, each during a drive | The right name each time within 11 s; no value looks live | ✅ | Live service 2.1 s (ended) and 4.8 s (killed); recorder and library each named; `test_live_page.py` | 2026-12-29 |
| R1.6 | T | Open the page on lap 30 of the Bahrain race while it is recorded | Live values in ≤ 2 s; laps, tyres, stops and events equal to a page open from the start, in ≤ 15 s | ✅ | Two races opened at lap 30: equal. Not equal: the drawn line comes from another lap, brakes by 1 °C. 99 minutes are read in 11 to 15 s | 2026-12-29 |

### While driving
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R2.1, R2.3, R2.4 | T | Page check at 1920 × 1080 and 1920 × 940 through a whole race, every 5 s | Every value there; no box moves by more than 1 px; no scrolling | ✅ | `tools/check_pages.mjs live` over 30 laps, both sizes: at most 1 px | 2026-12-29 |
| R2.2 | T | Measure the text sizes | Main numbers ≥ 70 px, explaining text ≥ 40 px, names ≥ 30 px | ✅ | `tools/check_pages.mjs live`, at 1920 wide | 2026-12-29 |
| R2.2 | D | Enzo looks at it from his seat | He can read every main value at a glance | ✅ | Enzo's drive | 2026-12-29 |

### Everything
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R3.1, R7.1, R7.3, R7.4 | T | Every lap of 3 races and the time trial, live against the library | Lap and sector times equal, "counts" equal, gap at the line within 50 ms of the lap time difference | ✅ | `tools/check_live.py`: 56, 52, 71 and 21 laps all equal; gap at the line within 28 ms | 2026-12-29 |
| R3.2, R3.7 | T | Gaps live against the library's race page at each line of 3 races | Position equal; gap within 0.1 s for 95 % and 0.3 s for all, without cars in the pits | ✅ | Position 3,322 of 3,322; gaps within 0.1 s for 99.1 to 99.3 %, largest 0.17 s | 2026-12-29 |
| R3.3 | T | Page check: cars against the position in the packets; a yellow part from a real recording | Within 3 px; the yellow part at the right metres | ✅ | Interlagos, 970 places on the page: within 0.12 px, 0.06 s behind. Yellow parts: `test_live_messages.py`, seen in the same race | 2026-12-29 |
| R3.4 to R3.6 | T | Values against the packets of the same moment | Equal | ✅ | `test_live_messages.py`; wear of every lap within 0.1 of the library | 2026-12-29 |
| R3.8 | T | `decode_forecast` on bytes of a real recording; the two races with rain | Bytes right; the forecast of rain right within 1 minute | ✅ | `test_codecs.py`; warned 30.0 and 30.3 min before the rain began | 2026-12-29 |
| R3.9, R3.10 | T | Laps and events of 2 races against the library | Equal; newest first | ✅ | `tools/check_live.py`: laps, overtakes, fastest laps, penalties, warnings and retirements equal in 3 races | 2026-12-29 |
| R3.11 | T | Page check at 1920 × 940 | The named parts are visible without scrolling | ✅ | `tools/check_pages.mjs live` | 2026-12-29 |

### The plan
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R4.1, R4.2, R4.13, R4.14 | T | Page check: mouse, arrow keys, boxes, tyre; reload | The plan changes each time in ≤ 0.1 s and is there after the reload | ✅ | `tools/check_pages.mjs live` | 2026-12-29 |
| R4.3, R4.6 | T | Forecast of the wear at every lap for 5 and 10 laps later, 3 dry races | Middle of the error ≤ 3 points, 95 % ≤ 8 points | ✅ | Seven races: middle 0.4 to 1.3 points; 95 % within 3.2 to 8.0 | 2026-12-29 |
| R4.4 | T | Every stop of the real races: time lost against the forecast at the moment of entering | Middle of the error ≤ 1 s for the driver's stops; the source is named | ⚠️ | 14 stops: middle 1.3 s. Worst 8.9 s (new front wing) and 4.3 s (published value too high). See 3 | 2026-12-29 |
| R4.4 | T | A circuit without a published value and without earlier races, before any stop | "Not known", and the game's position | ✅ | `forecast.test.ts`, `test_earlier.py` | 2026-12-29 |
| R4.5, R4.7, R4.15 | T | The driver's 10 stops of the real races: forecast at the moment of entering | Position right in ≥ 8 of 10, and the ring shows the same neighbours as the forecast | ⚠️ | 10 of 14 (71 %). The ring uses the same forecast (`forecast.test.ts`). See 3 | 2026-12-29 |
| R4.8 | T | `forecast.test.ts`: one type, two types, rain tyre used | Warns only in the first case | ✅ | `forecast.test.ts` | 2026-12-29 |
| R4.9 | T | Position with penalties in the wet Interlagos race, on the last lap (Bahrain has no final result) | Equal to the final result of the game | ✅ | On track P2, page P3, final result P3. Silverstone also equal | 2026-12-29 |
| R4.10 | T | A real recording with a safety car | "Not known" while it is out, in both views | ⚠️ | Virtual safety car at Interlagos: "not known". No recording has a real safety car; the code treats both the same (`forecast.test.ts`). See 3 | 2026-12-29 |
| R4.11, R4.12 | T | Bahrain race: plan lap 16, stop there; plan lap 10, stop on 16 | The comparison and an empty plan; "passed" from lap 11, never in the pits | ✅ | Bahrain race with both plans: comparison after the stop and an empty plan; "passed" from lap 11, not in the pits | 2026-12-29 |

### Warnings
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R5.1, R5.4, R5.5 | T | `warnings.test.ts`: every row of design 5.5, at both limits, and two at once | Starts, ends and order as written; no change more often than once in 2 s at a limit | ✅ | `warnings.test.ts`; 53 limits changed on purpose: 50 were caught, and three checks were added for the others | 2026-12-29 |
| R5.1 | T | All warnings of 5 real races in a list | Each one has its reason in the recording; rain warned 30 min before it began | ✅ | Eight races listed; rain as in R3.8 | 2026-12-29 |
| R5.2, R5.6 | I | Every text, and the page without colour | Words and number in each; no sound in the code | ✅ | `live_words.test.ts`; every warning has an icon and words; no sound in the code | 2026-12-29 |
| R5.3 | T | All real races, and one with +12 °C added | No warning in a normal race; one in the changed race | ✅ | Eight races: none. With +12 °C: a warning in all four races that had earlier drives to compare with | 2026-12-29 |
| R5.7 | T | The five races with penalties | "Next gives 3 s" before every one of the 14 penalties | ✅ | Eight races: before 29 of 29 penalties | 2026-12-29 |

### Kinds of drive
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| R6.1, R6.2 | T | Page check in a race and in the time trial | All parts in the same places, with a sentence where there is nothing | ✅ | `tools/check_pages.mjs live`, and a real time trial | 2026-12-29 |
| R6.3 | T | A real practice or qualifying | Order by best lap, no plan and no ring | ✅ | One real one-shot qualifying in the right order; practice with made-up data (`tools/check_pages.mjs live`) | 2026-12-29 |
| R6.4 | T | Take each value out of the messages, one at a time | "–", and no error | ✅ | `tools/check_pages.mjs live`: 878 values taken away | 2026-12-29 |
| R7.2 | T | A lap of another car type that is faster, in a copy of the library | It isn't the reference; the name says date and what differs | ✅ | `test_reference.py`, `test_live_feed.py` | 2026-12-29 |

### Limits
| Req | Method | How to check | Pass when | Result | Evidence | Date |
|---|---|---|---|---|---|---|
| Q1 | T | 5 minutes at the real speed: packet sent to value on the page | 95 % ≤ 100 ms | ✅ | 10 minutes: 2.9 ms for 95 % (car), 41.6 ms (place and gaps). To the message at the page, not to the pixel | 2026-12-29 |
| Q2 | T | Page check on this PC, both views | ≥ 30 pictures per second, none longer than 100 ms | ✅ | 60 per second in both views, longest 17 to 83 ms | 2026-12-29 |
| Q3 | T | The same recording with and without the page, with reading the drive so far | Same packets in the file; the wheel's frames equal in number and content; packet to serial ≤ 20 ms for 95 % | ✅ | Two races, 300,000 packets each: the same frames, byte for byte. Packet to serial 0.5 ms for 95 %. The recorder isn't changed | 2026-12-29 |
| Q4 | T | 10 minutes: library and live service | ≤ 10 % of the processor, ≤ 300 MB | ✅ | 4.1 % of one core; 169 MB after setting aside less memory for numpy | 2026-12-29 |
| Q5 | T | Make each new part fail once; port 20779 taken | Recorder and wheel go on; the page says what is wrong | ✅ | Seven failures made on purpose in the running library; `test_hub.py` | 2026-12-29 |
| Q6, Q7 | I | Changed files; `pyproject.toml`, `package.json` | Nothing in `capture/`; no new package | ✅ | Neither `src/f1dc/capture/`, `pyproject.toml` nor `package.json` changed | 2026-12-29 |
| Q8 | T | The page checks of spec 008, both modes | Contrast ≥ 4.5:1, everything usable with the keyboard | ✅ | `tools/check_pages.mjs live`, both modes | 2026-12-29 |
| D13 | T | The wheel's gap on 3 races, before and after | Differs only where the best earlier lap had another car type, or by the metre correction | ✅ | Two races, not three: 4,613 frames on lap 2 of one race (other car type before), one frame by the metre correction. Later also the assists on lap 1 (Enzo, 2026-12-28) | 2026-12-29 |
| D6 | T | `open --page live` with an unprocessed drive, recorder open, then closed | Nothing is processed until the recorder window closes | ✅ | `test_after_drive.py`, `test_open.py`, `test_processing.py` | 2026-12-29 |
| All | D | **Enzo drives:** some laps with the page on his second monitor, changing the plan in a pause | It works, the game runs as smoothly as before, and the wheel shows its data | ✅ | Enzo: it worked | 2026-12-29 |

## 3. Failures and accepted exceptions
| Req | What happened | Action, or why accepted | Accepted by Enzo (date) |
|---|---|---|---|
| R4.4 | The time lost was off by 1.3 s in the middle; the target is 1 s | The first stop uses the value of real F1 (decision 14), and a new front wing isn't known in advance. The page names the source, and says so when the wing is damaged | 2026-12-30 |
| R4.5 | The place was right in 10 of 14 stops; the target is 8 of 10 | Of the 4 misses, two had other cars stopping at the same time, one a new front wing, and one a published value that is 1.8 s too high for the game (Bahrain). The page says "if the others stay out" | 2026-12-30 |
| R4.10 | No recording has a real safety car | Checked with a virtual one; to be repeated with the first real one | 2026-12-30 |
