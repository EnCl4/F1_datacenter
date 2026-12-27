# F1 Data Center

Capture the telemetry F1 23 broadcasts, keep it forever, and browse what you have driven —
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

1. **Double-click "F1 Data Center"** before you start playing. A small window appears
   showing **Listening**, then **Recording — Interlagos, Race** once you are on track.
   It captures every session until you close it.
2. Play.
3. **Double-click "F1 Data Center - Library"** to look at the data. The page opens at once.
   New recordings are processed in the background, and their sessions appear by themselves.

You can leave the library open: once you close the recorder, it processes what you drove.
Opening it twice shows the one that is already running, and closing it halfway loses nothing.

> ⚠️ Recording is **started by hand**, by design. Nothing runs in the background. The
> trade-off is real: a session driven before you start the recorder cannot be recovered.
> The window makes its state obvious, and warns you if you started mid-session.

## Analysing laps

Open a session and click **Compare laps**. You get:

- **Session pace**: every lap time in order, tyre stints shaded, and laps that don't count
  shown hollow with the reason. Click a lap to compare it.
- **Time gap**: how far ahead or behind the reference lap you are, metre by metre. Where
  the line climbs, you're losing time. The reference defaults to the session's best
  counting lap.
- **Circuit map**: drawn from your own car's positions, coloured by speed, throttle or
  brake. Wherever you point on a chart, the map marks the same spot.
- **Traces**: speed, throttle, brake, steering, gear, revs and g-forces for both laps,
  aligned by distance. Point anywhere and every chart follows; drag to zoom them all.

Any two laps at the **same circuit** can be compared, across sessions. Their conditions
are shown side by side, with anything that changes lap time highlighted (assists, tyres,
fuel, weather). Laps from different circuits can't be compared, because metre 2,300 at
Monza isn't metre 2,300 at Interlagos.

Gaps in a recording show as gaps; nothing is drawn across missing data. Sessions recorded
before charts existed gain them by re-running `f1dc ingest`, with no re-driving.

## Car and race data

On a session's page, next to **Laps**:

- **Car data**: tyre surface and core temperatures, brake temperatures, pressures and wear
  for each wheel; battery charge, energy deployed and harvested, and fuel per lap; brake
  bias, ERS mode and fuel mix (changes highlighted); damage per part; track-limit
  excursions, warnings and penalties.
- **Field**: every driver, named and ranked by best lap, with your own rank stated.
- **Timeline**: weather and temperatures, overtakes, penalties, fastest laps and speed
  traps, and your tyre sets with the game's own estimate of each set's lap time.

**Compare laps** also shows a G-G diagram (cornering against braking/acceleration force),
tyre temperature and gap-to-car-ahead traces, and where you left the track on the map.

### Deleting a session

**Delete session** on a session page (or on its card) removes it **permanently**: its
laps, charts *and its original recording*. It cannot be undone, and re-processing will not
bring it back. You confirm by typing the circuit name. From a terminal:
`f1dc delete <session_uid> --confirm <circuit name>`.

## Steering wheel (live feed)

While you drive, a second process (`f1dc live`) turns the game's telemetry into compact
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
`f1dc wheel replay <session uid>` sends a past race to the wheel at real pace, so you can
develop without the game running. `f1dc wheel inspect --replay <session uid>` shows what
would be sent (no serial port involved), and `f1dc wheel ports` lists serial ports.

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
recorded today. `f1dc prune` deletes old ones, and is **never run automatically**.

## Commands

| Command | What it does |
|---|---|
| `f1dc record` | The headless recorder (the shortcut runs this for you) |
| `f1dc launch` | The recorder window |
| `f1dc ingest [--all] [--force]` | Interpret raw logs. Safe to re-run: identical input gives identical output. All recordings of a session are joined |
| `f1dc serve [--open]` | Local web app on 127.0.0.1:8420 |
| `f1dc live [--port COMx]` | The wheel feed service (the shortcut starts it for you) |
| `f1dc wheel ports\|replay\|inspect\|example` | Wheel tools: list ports, replay a session to the wheel, show the frames, print the protocol example |
| `f1dc doctor` | "Why isn't it recording?" — checks disk, port, folder, and live packet rates |
| `f1dc prune --older-than 90d` | Delete old raw logs, only of sessions whose recordings are all old and in the library. Never automatic |
| `f1dc star <session_uid>` | Keep a session's raw log permanently |
| `f1dc delete <session_uid> --confirm <circuit>` | **Permanently** delete a session and its recording |

## Development

```bash
pytest                       # unit + contract + integration
pytest --raw C:/F1Data/raw/<capture>.f1raw   # also the full-capture end-to-end tests
cd frontend && npm install && npm run build
```

Tests run against `tests/fixtures/calibration_slice.f1raw` — a 9.5 MB slice of a real
five-lap race at Interlagos, subsampled to preserve every lap transition and the pit stop.
No parser is accepted on the strength of a specification alone; they are all checked
against those bytes.

Its measured packet loss is high on purpose — it *is* missing frames — so tests assert on
lap content rather than loss figures.

## Status

v0.1.0: features 001 to 006 are implemented.

| Question | File |
|---|---|
| What comes next? | [Implementation.md](Implementation.md) |
| What changed? | [CHANGELOG.md](CHANGELOG.md) |
| What does each feature do? | [specs/README.md](specs/README.md) |
| Which rules apply? | [CLAUDE.md](CLAUDE.md), [VersionControl.md](VersionControl.md) and the [constitution](.specify/memory/constitution.md) |
