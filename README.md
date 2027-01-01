# Racing Data Center

Capture the telemetry of F1 23 and Assetto Corsa, keep it forever, and browse what you have driven —
with the context needed to know whether two lap times are actually comparable.

Windows · Python 3.13+ · fully local, no accounts, no cloud.

---

## Why it works the way it does

F1 23 broadcasts telemetry over UDP **once**. There is no replay and no backfill: a session
you do not capture is gone permanently. Nearly every design decision follows from that.

- **Raw capture is the system of record.** Every datagram is written to disk verbatim
  before anything interprets it, including packet types this software cannot yet decode.
  Everything else is regenerable by re-running ingest.
- **The recorder does nothing but receive and write.** No parsing, no database, no
  compression, no UI. Those all happen in other processes, so the one component whose
  failure is unrecoverable stays as simple as possible.
- **Lap times are never shown without their context.** Assists, tyre, fuel, weather and
  difficulty travel with every lap time, because a 1:11 with traction control is not the
  same achievement as a 1:11 without it.

The full reasoning lives in [the project constitution](.specify/memory/constitution.md).

## Setup

### 1. Turn on telemetry in the game

**Settings → Telemetry Settings:**

| Setting | Value |
|---|---|
| UDP Telemetry | On |
| UDP Broadcast Mode | Off |
| UDP IP Address | 127.0.0.1 |
| UDP Port | 20777 |
| UDP Send Rate | **60 Hz** |
| UDP Format | 2023 |

> **Why 60 and not 120?** Measured on a real capture: at the 120 Hz setting the game
> actually emits ~108 packets/second, and **36% of them are byte-identical repeats** — the
> underlying values only change about 69 times a second. 60 Hz gives you a sample every
> 0.4–0.9 m through the braking zones, finer than the 1 m grid analysis uses, for 36% less
> disk.

**Assetto Corsa** needs no setting: the recorder reads what the game shows in its shared memory,
only while it runs. Practice drives and races with a number of laps appear in the library. Other
types of session are recorded and wait for a later version. The live page and the steering wheel
show the game in which you drive.

### 2. Install

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
```

### 3. Make the desktop shortcut

```powershell
powershell -ExecutionPolicy Bypass -File tools\install_shortcut.ps1
```

## Daily use

1. **Double-click "Racing Data Center - Record"** before you start playing. A small window appears
   showing **Listening**, then **Recording — Interlagos, Race** once you are on track.
   It captures every session until you close it.
2. Play. The wheel gets its live data in either case, and the button says whether the drive
   will be saved. Saving is on when the window opens.
3. **Close the recorder window** and choose which drives to keep. Drives with saving on start
   on **Keep**, the others on **Delete**. The library then processes what you kept and opens the
   summary of the newest drive by itself, about a minute later for a long race.

The recorder always writes everything, so a wrong press loses nothing: a drive is only deleted
when you confirm it in that question. If the window closes in any other way, every drive is kept.

To look at your drives at any other time, **double-click "Racing Data Center - Library"**. The
page opens at once, and new recordings appear by themselves.

You can leave the library open: once you close the recorder, it processes what you drove.
Opening it twice shows the one that is already running, and closing it halfway loses nothing.

> ⚠️ Recording is **started by hand**, by design. Nothing runs in the background. The
> trade-off is real: a session driven before you start the recorder cannot be recovered.
> The window makes its state obvious, and warns you if you started mid-session.

## The pages

The app is called **Racing Data Center**. Every page starts with the answer, works in light
and dark mode, and keeps the drive you chose while you move between pages.

| Page | What it tells you |
|---|---|
| **Home** | Where you usually lose time, and your progress at every circuit |
| **After the drive** | The summary that opens by itself after a drive: best lap, what your best zones joined would give, and what to work on next |
| **Lap** | One lap, alone or against another: where time is lost and gained on the circuit, each braking zone up close, and a replay of both cars |
| **Car** | Tyres, brakes, fuel, battery and damage per lap, and the setup of each drive compared with another |
| **Race** | Positions, gaps, pace, tyres, weather and events, against the rival you pick |
| **Month** | What you drove on each day, with the drives you deleted, and your new best laps |
| **Live** | The drive that is running, for a second monitor |

- **Select a part** of a lap by dragging over a chart: the circuit, the charts and the list
  of braking zones narrow to that part.
- **Any two laps at the same circuit** can be compared, across drives. The page says which
  conditions differ (session type, car, assists, tyres, fuel, weather, track temperature,
  AI difficulty). Laps from different games or circuits can't be compared, because metre 2,300 at
  Monza isn't metre 2,300 at Interlagos.
- **Gaps in a recording show as gaps**; nothing is drawn across missing data.
- A setup is shown next to a drive, never as the reason for a lap time.

### The live page

Press **Live page** in the recorder window. It has two views:

- **While driving**: a few big numbers, and one warning at a time.
- **Everything**: for a pause, or for someone who watches. Choose the lap and the tyre of your
  next stop, and the page shows where you would come back and how long the tyres last.

The page only shows: choose the stop in the game too. Each forecast says what it is based on. The
time that a stop costs starts with the value of real F1, which can be a few seconds off, until
other cars have stopped in your race. Your plan stays in the browser.

In Assetto Corsa, the page shows your own car, and a map with the corner names of the installed game.
After each lap, a coach shows the corners that cost the most time against your reference lap, and
what was different there. It has no other cars and no plan for a stop yet.

You can open the page in the middle of a race; it reads what happened so far. While the recorder is
open, a library that was started with this button doesn't process recordings.

### Deleting a drive

**Delete** in the list of drives, or on After the drive, removes a drive **permanently**: its
laps, charts *and its original recording*. It cannot be undone, and re-processing will not
bring it back. You confirm by typing the circuit name. From a terminal:
`rdc delete <session_uid> --confirm <circuit name>`.

A deleted drive with at least one full lap leaves a **note** in the Month page: when, where, its
type, its length and its number of laps. It counts in the totals of the month, and you can
remove it there.

## Steering wheel (live feed)

While you drive, a second process (`rdc live`) turns the game's telemetry into compact
frames and sends them over USB to the Wheelbase (STM32), which relays them by radio to the
wheel's ESP32 + TFT. The wheel receives:

- **Driving data**: gear, speed, revs and shift LEDs, position, lap and sector, lap time,
  live delta to the reference lap and the predicted lap time.
- **Race control**: the flag shown to your car (green, blue, yellow), safety car / virtual
  safety car / formation lap, the distance to a yellow flag ahead, and your warnings,
  time penalties and unserved drive-through / stop-go penalties.
- **Car state**: brake bias, engine temperature, tyre inner and surface temperatures, brake temperatures, wear and pressure
  per wheel (FL FR RL RR), fuel in laps, battery, ERS mode, gaps to the cars ahead and behind.
- **Session**: circuit and session type.
- **Link health**: how fresh the data is; anything unknown is sent as "unavailable", never zero.

The **Record shortcut starts the live service automatically** (and stops it with the
recorder); the window shows a "Wheel: …" line. Recording never depends on it.

The Wheelbase is found by itself, by its USB ID (`0483:F1DC`). Nothing else is picked: to use
an ESP32 on the bench, or to choose between two Wheelbases, add for example `"port": "COM5"`.

Settings are optional, in `C:\F1Data\wheel.json`:

```json
{
  "baud": 115200,
  "tyre_windows": {"dry": [85, 110], "inter": [60, 95], "wet": [45, 80]}
}
```

`tyre_windows` are the tyre **inner** temperatures (°C) judged as in-window per tyre family. The
defaults shown are **starting points**, not values published by the game; tune them.

**Firmware workflow.** [docs/wheel-protocol.md](docs/wheel-protocol.md) is the contract.
`rdc wheel replay <session uid>` sends a past race to the wheel at real pace, so you can
develop without the game running. `rdc wheel inspect --replay <session uid>` shows what
would be sent (no serial port involved), and `rdc wheel ports` lists serial ports.

> Opening the port does **not** reset the ESP32 (DTR/RTS are held low). Only one program
> can hold a COM port, so close the Arduino serial monitor before running the live feed.

## Where your data lives

```
C:\F1Data\
├── raw\        the untouched wire stream, one file per session
└── derived\    interpreted sessions, laps and stints (Parquet)
```

**Never put this inside OneDrive, Dropbox or Google Drive.** Capture writes about
1.3 GB/hour; a sync client will fight the recorder for the open file and upload every byte.
The app refuses a synced folder unless you explicitly override it.

Raw logs are large but they are the reason a future version can re-analyse sessions you
recorded today. `rdc prune` deletes old ones, and is **never run automatically**.

## Commands

| Command | What it does |
|---|---|
| `rdc record` | The headless recorder (the shortcut runs this for you) |
| `rdc launch` | The recorder window |
| `rdc ingest [--all] [--force]` | Interpret raw logs. Safe to re-run: identical input gives identical output. All recordings of a session are joined |
| `rdc serve [--open]` | Local web app on 127.0.0.1:8420 |
| `rdc live [--port COMx]` | The wheel feed service (the shortcut starts it for you) |
| `rdc wheel ports\|replay\|inspect\|example` | Wheel tools: list ports, replay a session to the wheel, show the frames, print the protocol example |
| `rdc doctor` | "Why isn't it recording?" — checks disk, port, folder, and live packet rates |
| `rdc prune --older-than 90d` | Delete old raw logs, only of sessions whose recordings are all old and in the library. Never automatic |
| `rdc star <session_uid>` | Keep a session's raw log permanently |
| `rdc delete <session_uid> --confirm <circuit>` | **Permanently** delete a session and its recording |

## Development

```bash
pytest                       # unit + contract + integration
pytest --raw C:/F1Data/raw/<capture>.f1raw   # also the full-capture end-to-end tests
cd frontend && npm install && npm test && npm run build
node tools/check_pages.mjs views --data <copy of the library>   # opens every page with every drive
```

Tests run against `tests/fixtures/calibration_slice.f1raw` — a 9.5 MB slice of a real
five-lap race at Interlagos, subsampled to preserve every lap transition and the pit stop.
No parser is accepted on the strength of a specification alone; they are all checked
against those bytes.

Its measured packet loss is high on purpose — it *is* missing frames — so tests assert on
lap content rather than loss figures.

## Status

v0.3.0: features 001 to 012.

| Question | File |
|---|---|
| What comes next? | [Implementation.md](Implementation.md) |
| What changed? | [CHANGELOG.md](CHANGELOG.md) |
| What does each feature do? | [specs/README.md](specs/README.md) |
| Which rules apply? | [CLAUDE.md](CLAUDE.md), [VersionControl.md](VersionControl.md) and the [constitution](.specify/memory/constitution.md) |
