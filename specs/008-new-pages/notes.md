# 008 New pages: notes before the requirements

Not a spec. This records what Enzo decided and what is still open, as input for `requirements.md`.
No application code changes until the requirements, design and tasks are approved.

## Decided by Enzo

- The design must work for F1 23, Assetto Corsa and iRacing. Panels that need data from one game appear only for that game.
- Dark and light mode.
- The map is drawn north up. Today all 10 circuits are drawn mirrored; the fix belongs to this feature.
- The map stays visible next to the charts, and the car setup is shown.
- Atlas and Ghost lap are the directions he liked. The other pages needed a much better design.

| # | Idea | Answer |
|---|---|---|
| 1 | Perfect lap | Yes |
| 2 | Corners ranked by time lost | Yes |
| 3 | Consistency of the braking point | Yes |
| 4 | Goals | Maybe |
| 5 | Summary after a drive | Yes: it opens by itself when a session ends and has been processed |
| 6 | Setup history | Yes |
| 7 | Tyre life | Maybe; possibly in Strategists (open question 1) |
| 8 | Own notes | No |
| 9 | Calendar | Yes, by month |
| 10 | Same circuit across games | No |
| 11 | Live page for a second screen | Yes |
| 12 | Strategist's log | Yes |

Decided on 27 December 2026, after seeing `prototype.html`:

- The design direction of the prototype is approved.
- Name: **Racing Data Center**, with a logo (`logo-light.svg`, `logo-dark.svg`, `logo-icon.svg`; approved).
- Strategist's log: text only.
- The new name is used only in what the app shows for now. The repository, the `f1dc` command and the vault are renamed later (`Implementation.md` #16).
- Every page must let him choose which drive to see.
- The best lap can be seen alone, and the comparison with it can be switched on and off.
- On the Lap page, selecting part of the lap in a chart also zooms the circuit to that part.
- The Car page needed a big improvement (rebuilt in the prototype, not approved yet).
- The first Live page had too little information. Enzo sent a Splunk racing dashboard as inspiration.

## Proposed, not approved

- Pages: Home, After the drive, Lap (whole lap, braking zones, replay), Car, Month, Live. See `prototype.html`.
- Perfect lap joins the best **braking zones**, not the best sectors.
- The numbered places on the map are braking zones, not the official turn numbers. One zone can hold several turns.
- `designs.html` is the first round (five separate designs); `prototype.html` replaces it.
- Drive picker on After the drive, Lap and Car: filters by type and circuit, and it can also be opened from Home and Month. Drives without a full lap are hidden at first.
- Car page with three views: tyres and brakes (car, lap by lap, around the lap), fuel and battery, and setup (compare two setups).
- Live page with two views: **Everything** (one screen) and **While driving** (a few large numbers).
- Ideas taken from the Splunk example: the car with each tyre's values around it, a race feed, pedals along the lap, weather, battery and damage. Not taken: the photo of a real car, sponsor logos, and one gauge per number.
- Live panels that only F1 23 fills for now: position, other cars, race feed, battery, DRS, damage.

## Found in the recordings

- Bahrain time trial, 19 December 2026: the three best sectors all belong to lap 19, so joining sectors gains nothing. Joining the best zones of the laps that count gives 1:29.714 against 1:29.982.
- That figure is an estimate: a fast exit from one zone can cost time in the next, so the joined lap may not be drivable.
- Bahrain (3 sessions) and Interlagos (8): every setup value is the same in all sessions, except fuel load. Corrected in the design: in the Bahrain time trial of 19 December the front wing went from 25 to 24 at lap 18. Over all circuits there are 4 different setups in 24 drives, so comparing setups is more useful than a history per circuit.
- Ingest decodes the setup but does not store it. Setup history needs it stored.
- The traces have one sample every metre; the prototype uses one every 8 m, except for the braking points, which are read at 1 m.
- Bahrain race, 17 December 2026: the recording has everything the Live page shows, for all 20 cars.
- In the F1 time trials checked (Catalunya, Interlagos, Bahrain) the recording shows every tyre at 100 °C all the time, no wear, no fuel use and a full battery. Only brakes and pressure change.
- The 47 drives use three car types (`formula` in the session data): 14 drives with 0, 32 with 8 and 1 with 5 (Monza time trial). The current app does not use this when it compares laps or shows the best lap. The requirements must decide whether it is part of the comparability context.
- Car type 5 is a supercar: the Monza drive has team number 98, the Ferrari F8 Tributo in the public F1 23 team list (https://github.com/MacManley/f1-23-udp), with 8 gears, 8,000 rpm and no battery.
- Car type 8 is an F1 car (9 gears in the data, 13,000 rpm, 4 MJ battery). All 20 cars have team number 41. In the drives with type 0 the field has the 10 real teams.
- The clutch, engine temperature, tyre surface temperature and pit window are recorded too, but are not on the page.

## Open questions

1. Does tyre life split into measured wear here and prediction in Strategists?
2. Strategist's log: which fields are saved?
3. The live page needs live data to reach the browser. The capture path must not block, so this needs its own design and a vault proposal.
4. Is car type 8 the car of the F1 World mode?
