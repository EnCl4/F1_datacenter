# Fast Start: Design

> Status: approved 2026-12-27 (D13 and section 5.5 added and approved later the same day)
> Requirements: `requirements.md` · Verification: `verification.md` · Tasks: `tasks.md`

## 1. Overview
Today `f1dc open` processes recordings, then loads the server, then opens the browser. The new order is the reverse, and processing moves to its own process.

```mermaid
sequenceDiagram
  participant O as f1dc open
  participant B as Browser
  participant I as f1dc ingest (child process)
  O->>O: take the port (before loading the server)
  O->>B: open the page
  Note over B: waits, no error
  O->>O: load the server
  O->>B: page and session list
  O->>I: start, low priority
  I-->>O: progress lines
  B->>O: status, every 2 s while processing
  O-->>B: "Processing 1 of 4", library_revision
  B->>O: session list, when library_revision changed
```

### Measured before writing this
On copies of the real library, 2026-12-27.

| What | Today | Design | Limit |
|---|---|---|---|
| Browser told to open | 3.0 s | 0.1 s | 0.5 s (R1.2) |
| List ready, nothing to process (median of 6) | 3.57 s | 2.07 s | 2.3 s (R1.1) |
| List ready, a 219 MB recording processed meanwhile | not measured | 2.07 s | 2.3 s (R1.1) |
| "Compare laps", over HTTP (median of 5) | 0.78 s | 0.27 s, same data | 0.35 s (R3.1) |
| Details / laps / stints of the longest session | laps: 0.046 s | 0.003 / 0.005 / 0.002 s | 0.03 s (R3.2) |
| Child process ends after the app is killed | n/a | 0.13 s | nothing left (Q2) |
| Reads while a session was replaced 462 times | n/a | 3,564 reads, none failed or incomplete | R2.1 |

The "Compare laps" row was measured again with the check tool while building. The "Details" row doesn't include HTTP; `verification.md` measures it over HTTP.

## 2. Key decisions
| # | Decision | Alternatives | Why | Req |
|---|---|---|---|---|
| D1 | Take the port first, then open the browser, then load the server | Show a loading page; open the browser when the server is ready | The system holds the browser's request until the server answers, so there is no error and no extra page | R1.1, R1.2 |
| D2 | Process recordings in a child process with lower priority | A thread in the server | Python runs one thread at a time, so a thread would slow every answer. A child can also be ended at any moment | R1.1, R2.1, Q2 |
| D3 | The child watches its standard input and ends when it closes | Only end it when the app closes normally | It also works when the console window is closed or the app crashes | Q2 |
| D4 | If the port is taken by this same library, open that one | Show an error, as today | Double-clicking the shortcut twice is normal | R1.3 |
| D5 | The running app looks for new recordings every 5 s, only while the recorder is stopped | Only process when the library opens | With D4, a library left open would otherwise never process the new drive. While the recorder is open you may be about to drive, so nothing starts then | R2.2 |
| D6 | The write lock is held by the operating system, not by the existence of a file | Keep today's lock file | Today a killed process blocks processing for up to 1 hour. The system frees the new lock at once | R4.3 |
| D7 | A session is replaced by renaming the old folder, renaming the new one into place, then deleting the old | Delete, then rename, as today | One complete copy exists at every moment | R2.1, R4.3 |
| D8 | Compress into `<name>.zst.part` and rename it once verified | Write `<name>.zst` directly, as today | An interrupted copy can't be mistaken for a complete one | R4.3 |
| D9 | One session's data is read from its own files with pyarrow | DuckDB views over all sessions, as today | 5 to 10 times faster, and the same data in all 47 sessions. DuckDB stays for the questions that cover several sessions | R3.1, R3.2, R4.1 |
| D10 | **Dropped while building.** The routes return the plain data, as today | Return a `JSONResponse` directly, to skip a conversion | The installed FastAPI doesn't do that conversion. The shortcut was slower (0.35 s against 0.27 s) and wrote small numbers differently | R3.1, R4.1 |
| D11 | The page learns about the processing from the status it already asks for | A new address; a permanent connection | One field is the smallest change, and 2 s between questions is well inside the 5 s limit | R2.2, R2.3 |
| D12 | Use only what is already installed: pyarrow, numpy, uvicorn and Python's own library | A library for file locks or for starting processes | None is needed | Q1 |
| D13 | Recordings that are too small to hold a session are read first, without a message, and an empty one is skipped | Treat them like the others | Found in the real library: 22 recordings hold no session, so they are read again at every start. One of them is empty and would show an error every time | R2.3, R2.4 |
| D14 | A recording in a data format the app doesn't know gives no message on the page. It is counted with `skipped`, and `stderr` names the format | Show it as a problem | Enzo's choice, 2026-12-27 | R2.4 |
| D15 | The server's process acts as if pandas weren't installed (`_WithoutPandas` in `api/main.py`) | Rewrite every query without parameters | Found while building: DuckDB and pyarrow load pandas on the first query if it happens to be on the PC. That took 0.8 s, and nothing here uses it | R1.1 |
| D16 | On Windows, ask for the default browser directly (`os.startfile`), unless the `BROWSER` variable is set | Always use Python's `webbrowser` | Found while building: `webbrowser` first searches for all browsers it knows, which takes 0.16 s | R1.2 |

## 3. Structure
| File | Change |
|---|---|
| `src/f1dc/cli/main.py` | `open` and `serve` take the port before importing the server; `ingest` gets the hidden option `--child` |
| `src/f1dc/cli/port.py` | **New.** Take the port, or recognise the library that has it. Standard library only |
| `src/f1dc/api/main.py` | `serve()` receives the open socket and starts and stops the processing |
| `src/f1dc/api/processing.py` | **New.** Starts the child, reads its progress, looks for new recordings |
| `src/f1dc/api/routes/sessions.py` | `/api/status` gets `processing` |
| `src/f1dc/ingest/pipeline.py` | Progress events, safe replacement, unfinished compression |
| `src/f1dc/ingest/compress.py` | D8 |
| `src/f1dc/store/lock.py` | D6 |
| `src/f1dc/store/layout.py` | Find the readable folder of each session; clean up after an interrupted run |
| `src/f1dc/store/catalog.py` | D9 |
| `src/f1dc/store/delete.py` | Clean up after an interrupted run before deleting |
| `src/f1dc/analysis/car.py`, `src/f1dc/analysis/compare.py` | Read through the readable folders |
| `frontend/src/api.ts`, `App.tsx`, `SessionLibrary.tsx`, `styles.css` | Show the processing and reload the list |

`src/f1dc/capture/`, `src/f1dc/launcher/` and `src/f1dc/live/` aren't touched (R4.4). The live feed calls `catalog.connect`, whose signature and views stay the same.

## 4. Interfaces and data

### 4.1 Taking the port: `cli/port.py`
```python
def take_port(host: str, port: int) -> socket.socket | None:
    """A listening socket, or None if the port is taken."""

def is_our_library(host: str, port: int, data_dir: Path, timeout_s: float = 5.0) -> bool:
    """True if GET /api/health answers with status "ok" and the same data_dir."""
```
- `take_port`: on Windows set `SO_EXCLUSIVEADDRUSE` before `bind`; elsewhere set nothing. Then `listen(128)`. Without that option, Windows may let two programs share the port.
- `is_our_library`: `urllib.request`. Compare the folders with `Path.resolve()`. Any error or timeout is `False`.
- The timeout is 5 s because a library that is still starting holds the port for about 2 s before it answers.

### 4.2 `serve()`: `api/main.py`
```python
def serve(paths: Paths, sock: socket.socket, *, process_new: bool = False,
          allow_sync_root: bool = False) -> int
```
- Runs `uvicorn.Server(uvicorn.Config(create_app(paths), log_level="warning")).run(sockets=[sock])`.
- With `process_new`, it creates a `Processing`, stores it in `app.state.processing`, and starts it. It calls `stop()` in a `finally`.
- `create_app` sets `app.state.processing = None`, so the tests and `serve` work without it.
- `f1dc open` uses `process_new=True`. `f1dc serve` uses `False` and still processes nothing.

### 4.3 The child process
Command: `[sys.executable, "-m", "f1dc.cli.main", "ingest", "--child", "--data-dir", <data_dir>]`, plus `--allow-sync-root` if the app was started with it.

| Setting | Value |
|---|---|
| `stdin` | `PIPE`, kept open by the app for the child's whole life |
| `stdout` | `PIPE`, UTF-8, one JSON object per line |
| `stderr` | Inherited, so problems still show in the console |
| `creationflags` | `BELOW_NORMAL_PRIORITY_CLASS` on Windows, 0 elsewhere |

With `--child`, `ingest`:
- starts a daemon thread that reads `stdin` until it closes, then calls `os._exit(9)`;
- writes only the events below to `stdout`, each one flushed. The report for people goes to `stderr`.

| Event | Fields | When |
|---|---|---|
| `start` | `total` | Once, after the small recordings (5.5): the number of sessions that need processing |
| `session` | `uid`, `done` | A session is in place, before its recordings are compressed |
| `skipped` | `done` | A session that counts in `total` turned out to hold nothing to show (D14) |
| `problem` | `name`, `message` (without a full stop at the end; the page adds it) | A session's recordings couldn't be read, or couldn't be compressed. `name` is the file name, or the names joined with `, ` |
| `end` | `exit_code` | Last line |

`done` counts finished sessions, including the ones that failed, so it always reaches `total`. If a session fails, its `problem` event also carries `done`.

`run_ingest` gets one new argument, `on_event: Callable[[dict], None] | None = None`. Without it, `ingest` behaves and prints as today.

### 4.4 `Processing`: `api/processing.py`
```python
@dataclass(frozen=True)
class ProcessingState:
    running: bool = False
    done: int = 0
    total: int = 0
    library_revision: int = 0
    problems: tuple[Problem, ...] = ()      # Problem(name: str, message: str)

class Processing:
    def __init__(self, paths: Paths, *, allow_sync_root: bool = False,
                 command: list[str] | None = None, check_every_s: float = 5.0) -> None: ...
    def start(self, ready: Callable[[], bool]) -> None: ...
    def stop(self) -> None: ...
    def state(self) -> ProcessingState: ...
```
- `command` exists only so that tests can replace the child.
- One daemon thread owns the child. The state is replaced as a whole under a `threading.Lock`, so a reader never sees half a change.
- `library_revision` starts at 0 and grows by 1 with each `session` event. It never goes back while the app runs.
- `problems` is emptied when a new run starts.
- `running` is true from `start()` on, also in the 0.3 s before the first run. So the page asks every 2 s from the beginning, and an empty library never says "No sessions recorded yet" too early.

### 4.5 `GET /api/status`
One new field. The others don't change.

```json
{
  "recording": false,
  "state": "stopped",
  "processing": {
    "running": true,
    "done": 1,
    "total": 4,
    "library_revision": 1,
    "problems": [{ "name": "2026-12-26T21-04-10_123.f1raw", "message": "..." }]
  }
}
```
Without a `Processing` (`f1dc serve`), it returns the default `ProcessingState`. This is the only change to the HTTP API, and it needs the vault proposal (section 7).

### 4.6 The write lock: `store/lock.py`
`write_lock(paths, owner)` and `WriteLockBusy` keep their names and meaning.

- Open `.write.lock` with `O_RDWR | O_CREAT`, plus `O_BINARY` on Windows.
- Lock 1 byte at offset 2^30 with `msvcrt.locking(fd, LK_NBLCK, 1)`; on other systems, `fcntl.flock(fd, LOCK_EX | LOCK_NB)`. The byte is far beyond the content because Windows blocks reading a locked byte, and the content must stay readable.
- If it fails, read the owner from the file and raise `WriteLockBusy`.
- If it works, empty the file and write `owner`, `pid` and `since`, as today.
- To release: unlock and close. The file stays, because its existence no longer means anything.
- `STALE_AFTER_SECONDS` and `WriteLock.refresh()` are removed, with their three calls in `pipeline.py` and `delete.py`. The context manager yields nothing.

### 4.7 Folders of a session: `store/layout.py`
| Name in `sessions/` | Meaning |
|---|---|
| `<uid>` | The session |
| `.<uid>.tmp` | New version, being written. Never read |
| `.<uid>.old` | Previous version, being replaced. Read only if `<uid>` doesn't exist |

```python
def old_session_dir(paths: Paths, session_uid: str) -> Path
def readable_session_dirs(paths: Paths) -> dict[str, Path]     # uid -> folder, sorted by uid
def readable_session_dir(paths: Paths, session_uid: str) -> Path | None
def recover(paths: Paths) -> None                              # only while holding the write lock
```
- `readable_session_dirs` scans the folder until two scans in a row are equal. One scan alone can miss a session that is renamed during it. It uses `os.scandir`, because one comparison scans about 12 times.
- `recover`, for each session:

| Found | Action |
|---|---|
| `.<uid>.tmp` | Delete it |
| `.<uid>.old`, and `<uid>` exists | Delete the `.old` |
| `.<uid>.old`, and `<uid>` doesn't exist | Rename it back to `<uid>` |
| `<recording>.f1raw.zst.part` in `raw/`, and its `.f1raw` exists | Delete the `.part` |
| `<recording>.f1raw.zst.part` in `raw/`, and its `.f1raw` doesn't exist | Leave it and log a warning |

- `run_ingest` and `delete_session` call `recover` right after taking the lock. Without it in `delete_session`, a leftover `.old` could bring a deleted session back.

### 4.8 Reading: `store/catalog.py`
```python
def read_retrying(read: Callable[[], T]) -> T
```
- It repeats `read` after 20 ms when a file disappeared or is in use (`FileNotFoundError`, `PermissionError`, or `duckdb.IOException`), up to 20 times, then raises the last error. In the test, 2 repeats were the most needed.
- `read` must ask for the folders again each time; repeating with the same paths would fail again.

| Function | New way of reading |
|---|---|
| `get_session`, `get_laps`, `get_stints` | `pq.read_table` on the session's own file, `sort_by` the same key as today, `to_pylist()` |
| `get_trace` | `pq.read_table` with `filters=[("lap_number", "==", n)]`, `sort_by("distance_m")`, then 4.9 |
| `connect` | The same three views, over an explicit list of files from `readable_session_dirs` |
| `list_sessions`, `list_tracks`, `session_count` | Same SQL as today, inside `read_retrying` |
| `_read` in `analysis/car.py` | Same SQL, on the file in `readable_session_dir` |
| `_laps_with_traces`, `laps_at_track` in `analysis/compare.py` | Same SQL, over the explicit list, inside `read_retrying` |

- All of them return the same types, order and `None` values as today.
- A session without a `stints` or `traces` file still gives an empty list or `None`. Check that the file exists inside the folder; only a folder that disappeared is repeated.
- `layout.session_glob` is removed when nothing uses it.

### 4.9 Turning a trace column into a list
| Column | Conversion |
|---|---|
| Has nulls | `to_pylist()`, then NaN becomes `None` |
| Whole numbers, no nulls | `to_numpy(zero_copy_only=False).tolist()` |
| Decimals, no nulls | The same, then the positions found by `numpy.isnan` become `None` |
| Anything else | `to_pylist()` |

`session_uid` and `lap_number` are left out, as today. This gave the same result as today in 88 laps from the real library.

### 4.10 Frontend
- `RecorderState` in `api.ts` gets `processing: Processing`, with the fields of 4.5.
- `App.tsx` already asks for the status every 5 s. It changes to 2 s while `processing.running`, and stays at 5 s otherwise.
- The first load of the list waits for the first status answer, or its failure. So a session that is finished in between is never missed.
- `App.tsx` passes `processing` to `SessionLibrary`. The session list and the circuits load again when `library_revision` changes. Filters, scroll position and an open delete window stay as they are, and the "loading" state isn't shown for this reload.
- Above the list, `SessionLibrary` shows one line:

| State | Text |
|---|---|
| `running`, `total` = 0 | Nothing. It is only checking |
| `running`, `total` > 0 | "Processing new recordings: 1 of 4 done. They appear here when ready." |
| `problems` not empty | "Couldn't process <name>: <message>. The recording is kept." One line per problem, also after the run |

- With an empty library and `running`, the "No sessions recorded yet" text isn't shown.

## 5. Behaviour

### 5.1 `f1dc open`
1. Read the paths.
2. `take_port`. If it returns `None`: when `is_our_library`, open the browser and return 0; otherwise print `Port 8420 is used by another program. Close it, or use --port.` and return 1.
3. Open the browser. The request waits in the socket.
4. Import `f1dc.api.main` and call `serve(paths, sock, process_new=True)`.

`f1dc serve` follows the same steps, opens the browser only with `--open`, and uses `process_new=False`. Nothing before step 4 may import FastAPI, DuckDB, pyarrow or uvicorn; a test checks this.

### 5.2 The processing thread
```mermaid
stateDiagram-v2
  [*] --> Waiting: server started, plus 0.3 s
  Waiting --> Running: first time, or D5 says so
  Running --> Waiting: child ended
  Running --> [*]: stop()
  Waiting --> [*]: stop()
```
- The first run always starts, as opening the library does today.
- After that, every 5 s: if the recorder's `state` is `stopped` **and** `raw/` holds a recording id that wasn't there when the last run started, start a run. A deleted recording starts none. The recorder status comes from `read_status`.
- If the first run started while the recorder was open, forget the set it saw. The session being recorded was left out, so one more run is needed when the recorder stops.
- If the child ends with exit code 8 (another writer is busy), also forget the set, so it tries again after 5 s.
- Any other end keeps the set, so a broken recording isn't tried every 5 s. It is tried again at the next start.
- `stop()`: close the child's `stdin`, wait up to 2 s, then `kill()` and `wait()`.

### 5.3 Processing one session
1. Write `.<uid>.tmp`, as today.
2. If `<uid>` exists, rename it to `.<uid>.old`.
3. Rename `.<uid>.tmp` to `<uid>`.
4. Delete `.<uid>.old`. If that fails, `recover` does it in the next run.
5. Send `session`, then compress its recordings.

Renames in steps 2 and 3 fail on Windows while a file in the folder is being read. Try again every 10 ms, for up to 5 s. If step 3 still fails, rename `.old` back and report the session as failed.

### 5.4 Compression
1. Compress into `<name>.f1raw.zst.part` and verify it, as today.
2. `os.replace` it to `<name>.f1raw.zst`.
3. Delete the original.

A session that is already current but still has uncompressed recordings is compressed too, unless `--no-compress` is used or it is being recorded. Otherwise a compression that was interrupted would never be finished. These sessions don't count in `total` and send no `session` event.

If the process ends between steps 2 and 3, both files stay. Both are complete, and the existing rule applies: neither is removed.

### 5.5 Recordings without a session
A recording made in the game's menus holds no session. In the real library, 21 of them take at most 4 KB each and one has 0 bytes. The smallest recording with a session takes 459 KB.

1. A recording of 0 bytes is skipped: no event and no `problem`. The file stays.
2. Sessions whose recordings together take less than 100 KB on disk are processed first, before the `start` event. They don't count in `total` and send no `done`.
3. If one of them does hold a session, it still sends `session`, without `done`, so it appears on the page. If it can't be read, it still sends `problem`.

So with nothing really new, `total` is 0 and the page shows nothing.

## 6. Errors and limits
| Case | Detection | Response | Req |
|---|---|---|---|
| The library is already open | Port taken, `/api/health` answers with the same folder | Open it in the browser, exit code 0 | R1.3 |
| Another program uses the port | Port taken, no valid answer in 5 s | Message with what to do, exit code 1 | R1.3 |
| A recording can't be read | Exception while processing its session | `problem` event, for a damaged file "the file is damaged or isn't a recording"; the others continue; the raw file isn't touched | R2.4 |
| The child ends without `end` | `stdout` closed and no `end` seen | Problem with the name "new recordings": "Processing stopped unexpectedly (code N)"; the library keeps working | R2.1, R2.4 |
| The child can't be started | `Popen` fails | Problem with the name "new recordings": "Processing couldn't be started (<reason>)"; it isn't tried again until something new is recorded | R2.4 |
| A line from the child isn't valid JSON | `json.loads` fails | Ignore the line and log it | R2.1 |
| The app is closed or killed while processing | The child's `stdin` closes | The child ends; the next start runs `recover` and finishes the work | R4.3, Q2 |
| Two programs want to write | The lock is taken | Processing tries again after 5 s; deleting answers "busy", as today | R4.3 |
| Deleting while recordings are processed | The lock is taken | "Busy" message, as today. It can now be seen in the first moments after opening | R4.1 |
| A session is replaced while it is read | The file disappeared or is in use | `read_retrying` | R2.1 |

Nothing in this design changes how the content of the processed files is made, so only `ingested_at` in `recordings.parquet` may differ (R4.2).

**What can't be improved:** about 1.4 s of the 2.07 s is loading Python and the server's libraries. Only another server library or a program that always runs would remove it (requirements, section 7).

## 7. Before code
| Step | Who |
|---|---|
| Vault branch `proposal/007-fast-start`: `Ingest control` is new (the library starts Ingest and hears its progress); `F1DC HTTP API`, `Analysis and API`, `Web app`, `Ingest` and `Launcher and CLI` change | Claude wrote it on 2026-12-27; Enzo approves |
| `http-api.md` and `cli.md` in `specs/001-session-capture-library/contracts/` stay as they are; 4.3 and 4.5 are the contract of the change | n/a |
