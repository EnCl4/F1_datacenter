"""Checks for feature 007 (verification.md, section 1).

The app is driven from outside only: it is started as its own process and asked over HTTP,
so the same checks run on the code before and after the change. ``--data`` is always a copy
of the library; the real one is refused.

    python tools/check_fast_start.py save FILE     --data LIB
    python tools/check_fast_start.py same FILE     --data LIB
    python tools/check_fast_start.py start         --data LIB [--new --recordings DIR]
    python tools/check_fast_start.py answers       --data LIB
    python tools/check_fast_start.py rebuild       --data LIB [--only UID,UID]
"""

# Only light imports here: the BROWSER helper is this file and its start time is measured.
# pyarrow and f1dc are imported where they are used.
import argparse
import contextlib
import gzip
import http.client
import json
import math
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REAL_LIBRARY = Path("C:/F1Data")
HOST = "127.0.0.1"

STARTS = 6
LIST_LIMIT_S = 2.3
BROWSER_LIMIT_S = 0.5
COMPARE_LIMIT_S = 0.35
READ_LIMIT_S = 0.03
MAX_PRINTED = 20
LIST_URL = "/api/sessions?limit=200"
ADDED_FILES = {"setup.parquet"}  # not in libraries made before ingest 1.3.0


# ---------------------------------------------------------------------------- the app


def refuse_real_library(path: Path) -> Path:
    """The resolved path, unless it is the real library or inside it."""
    resolved = path.expanduser().resolve()
    real = Path(os.path.normcase(REAL_LIBRARY.resolve()))
    here = Path(os.path.normcase(resolved))
    if here == real or real in here.parents:
        sys.exit(f"refused: {resolved} is the real library ({REAL_LIBRARY}). Use a copy.")
    return resolved


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def app(command: str, data: Path, port: int, env: dict | None = None):
    """Run ``f1dc <command>`` and always end it, with its child processes."""
    args = [
        sys.executable,
        "-m",
        "f1dc.cli.main",
        command,
        "--data-dir",
        str(data),
        "--port",
        str(port),
    ]
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT, env=env)
        try:
            yield process
        except BaseException:
            output.seek(0)
            print(f"--- output of f1dc {command} ---", file=sys.stderr)
            print(output.read().decode(errors="replace")[-3000:], file=sys.stderr)
            raise
        finally:
            end(process)


def end(process: subprocess.Popen) -> None:
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False
            )
        else:
            process.kill()
        process.wait(timeout=30)


def request(port: int, url: str, connect_s: float = 5.0) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(HOST, port, timeout=connect_s)
    try:
        conn.connect()
        conn.sock.settimeout(120)
        conn.request("GET", url)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def first_answer(process: subprocess.Popen, port: int, url: str) -> tuple[int, bytes]:
    """Ask until the app answers.

    The connect timeout is short because Windows takes about 2 s to report a closed port,
    which would hide when the app started to listen.
    """
    deadline = time.monotonic() + 180
    while True:
        try:
            return request(port, url, connect_s=0.05)
        except OSError:
            if process.poll() is not None:
                raise RuntimeError(f"the app ended with code {process.returncode}") from None
            if time.monotonic() > deadline:
                raise
            time.sleep(0.01)


@contextlib.contextmanager
def served(data: Path):
    """``f1dc serve``, ready to answer. Yields ``get(url) -> (status, parsed body)``."""
    port = free_port()
    with app("serve", data, port) as process:
        first_answer(process, port, "/api/health")

        def get(url: str):
            status, body = request(port, url)
            try:
                return status, json.loads(body)
            except ValueError:
                return status, body.decode(errors="replace")

        yield get


# ---------------------------------------------------------------------------- save, same


def items_of(body) -> list:
    return body.get("items", []) if isinstance(body, dict) else []


def comparison_url(uid: str, laps: list) -> str | None:
    """The last completed lap against the default reference."""
    done = [lap["lap_number"] for lap in laps if lap["lap_time_ms"]]
    return f"/api/compare?lap={uid}:{done[-1]}" if done else None


def collect(get) -> dict:
    """Every answer of the app: url -> [status, body]."""
    answers: dict = {}

    def ask(url: str):
        status, body = get(url)
        answers[url] = [status, body]
        return body

    for url in ("/api/health", "/api/status"):
        ask(url)
    tracks = items_of(ask("/api/tracks"))
    sessions = items_of(ask("/api/sessions?limit=500"))

    filters = ["limit=5&offset=5", "include_abandoned=false&limit=500", "track_id=999"]
    filters += [f"track_id={t['track_id']}&limit=500" for t in tracks[:3]]
    filters += [
        f"session_category={c}&limit=500" for c in sorted({s["session_category"] for s in sessions})
    ]
    filters += [
        f"session_type={n}&limit=500" for n in sorted({s["session_type"] for s in sessions})[:3]
    ]
    days = sorted(s["started_at"][:10] for s in sessions)
    if days:
        middle = days[len(days) // 2]
        filters += [
            f"from={middle}&limit=500",
            f"to={middle}&limit=500",
            f"from={middle}&to={middle}&limit=500",
        ]
    for query in filters:
        ask(f"/api/sessions?{query}")

    for track in tracks:
        ask(f"/api/laps?track_id={track['track_id']}")

    for session in sessions:
        uid = session["session_uid"]
        base = f"/api/sessions/{uid}"
        details = ask(base)
        laps = items_of(ask(f"{base}/laps"))
        for part in ("stints", "pace", "car", "excursions", "field", "timeline", "tyre-sets"):
            ask(f"{base}/{part}")
        if laps:
            picked = {laps[0]["lap_number"], laps[-1]["lap_number"]}
            if details.get("best_lap_number") is not None:
                picked.add(details["best_lap_number"])
            for number in sorted(picked):
                ask(f"{base}/laps/{number}/trace")
        if url := comparison_url(uid, laps):
            ask(url)
    print(f"{len(sessions)} sessions, {len(tracks)} circuits, {len(answers)} answers")
    return answers


def differences(old, new, path: str = "$"):
    """Yield (JSON path, old, new) for every difference. Types must match too."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key in [*old, *(k for k in new if k not in old)]:
            if key not in old:
                yield f"{path}.{key}", "<absent>", new[key]
            elif key not in new:
                yield f"{path}.{key}", old[key], "<absent>"
            else:
                yield from differences(old[key], new[key], f"{path}.{key}")
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            yield f"{path}.length", len(old), len(new)
        for index, (a, b) in enumerate(zip(old, new, strict=False)):
            yield from differences(a, b, f"{path}[{index}]")
    elif type(old) is not type(new) or (old != new and not (old != old and new != new)):
        yield path, old, new


def short(value) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def report(found: list[str]) -> int:
    for line in found[:MAX_PRINTED]:
        print(f"  {line}")
    print(f"{len(found)} difference(s)")
    return 1 if found else 0


def cmd_save(args) -> int:
    target = refuse_real_library(args.file)
    with served(args.data) as get:
        answers = collect(get)
    target.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(target, "wt", encoding="utf-8") as handle:
        json.dump(answers, handle)
    codes = [status for status, _ in answers.values()]
    print("status codes: " + ", ".join(f"{c}: {codes.count(c)}" for c in sorted(set(codes))))
    print(f"saved {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return 1 if any(c >= 500 for c in codes) else 0


def cmd_same(args) -> int:
    with gzip.open(refuse_real_library(args.file), "rt", encoding="utf-8") as handle:
        saved = json.load(handle)
    found: list[str] = []
    with served(args.data) as get:
        for url, (old_status, old) in saved.items():
            status, new = get(url)
            if url == "/api/health" and isinstance(new, dict):
                old.pop("data_dir", None)
                new.pop("data_dir", None)
            if url == "/api/status" and "processing" not in old:
                new.pop("processing", None)
            if status != old_status:
                found.append(f"{url}  status: {old_status} -> {status}")
            found += [
                f"{url}  {path}: {short(a)} -> {short(b)}" for path, a, b in differences(old, new)
            ]
    print(f"{len(saved)} answers compared")
    return report(found)


# ---------------------------------------------------------------------------- start


def started_at() -> float:
    """When this process was created: the moment the app called the browser.

    Reading the clock here would add the time Python needs to start.
    """
    if os.name != "nt":
        return time.time()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    created, *others = (wintypes.FILETIME() for _ in range(4))
    if not kernel32.GetProcessTimes(kernel32.GetCurrentProcess(), created, *others):
        return time.time()
    ticks = (created.dwHighDateTime << 32) + created.dwLowDateTime  # 100 ns since 1601
    return ticks / 1e7 - 11_644_473_600


def browser_helper(out: str, url: str) -> int:
    """Stands in for the browser: note the time, ask for the page, write what happened.

    It must always end with code 0: otherwise ``webbrowser`` may try the real browser.
    """
    result: dict = {"called": started_at()}
    try:
        host, port = url.split("//", 1)[1].split("/", 1)[0].rsplit(":", 1)
        conn = http.client.HTTPConnection(host, int(port), timeout=60)
        conn.request("GET", "/" + url.split("//", 1)[1].partition("/")[2])
        response = conn.getresponse()
        response.read()
        result["status"] = response.status
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    try:
        Path(out + ".part").write_text(json.dumps(result), encoding="utf-8")
        os.replace(out + ".part", out)
    except OSError as exc:
        print(f"browser helper: {exc}", file=sys.stderr)
    return 0


def browser_env(out: Path) -> dict:
    """BROWSER set to the helper.

    ``webbrowser`` splits a BROWSER value holding ``%s`` with ``shlex`` (POSIX rules), so a
    backslash would be lost: forward slashes and double quotes. The final ``&`` makes it
    start the helper without waiting for it.
    """
    python, script, target = (
        f'"{Path(p).as_posix()}"' for p in (sys.executable, Path(__file__).resolve(), out)
    )
    command = f"{python} -S {script} _browser {target} %s &"
    env = {**os.environ, "BROWSER": command}
    # Ask, without opening anything, what `webbrowser` would run.
    chosen = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, webbrowser; b = webbrowser.get(); print(json.dumps([b.name, b.args]))",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    name, arguments = json.loads(chosen.stdout)
    if name != Path(sys.executable).as_posix() or "_browser" not in arguments:
        sys.exit(f"refused: webbrowser would run {name} {arguments}, not the helper")
    return env


def one_start(data: Path, folder: Path, number: int) -> dict:
    out = folder / f"browser{number}.json"
    env = browser_env(out)
    port = free_port()
    created = time.time()
    with app("open", data, port, env) as process:
        status, body = first_answer(process, port, LIST_URL)
        ready = time.time() - created
        deadline = time.monotonic() + 90
        while not out.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        helper = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    if status != 200:
        raise RuntimeError(f"{LIST_URL} answered {status}")
    return {
        "browser": helper["called"] - created if "called" in helper else math.inf,
        "request": helper.get("status", helper.get("error", "browser not called")),
        "list": ready,
        "sessions": json.loads(body)["total"],
    }


def uid_of(recording: Path) -> str:
    return recording.name.split(".f1raw")[0].split("_")[-1]


def remove_new(data: Path, recordings: list[Path]) -> None:
    """Take these recordings, and what was made from them, out of the copy."""
    sessions = data / "derived" / "sessions"
    for recording in recordings:
        uid = uid_of(recording)
        for folder in (uid, f".{uid}.tmp", f".{uid}.old"):
            if (sessions / folder).exists():
                shutil.rmtree(sessions / folder)
        for copy in (data / "raw").glob(f"{recording.name.split('.f1raw')[0]}.f1raw*"):
            copy.unlink()
    # An app ended during processing can leave this behind; today it blocks the next run.
    (data / "derived" / ".write.lock").unlink(missing_ok=True)


def cmd_start(args) -> int:
    recordings: list[Path] = []
    if args.new:
        if not args.recordings:
            sys.exit("--new needs --recordings")
        source = refuse_real_library(args.recordings)
        if source == args.data or args.data in source.parents:
            sys.exit("--recordings must be outside --data: its copies there are removed")
        recordings = sorted(source.glob("*.f1raw"))
        if not recordings:
            sys.exit(f"no .f1raw files in {source}")
        size = sum(p.stat().st_size for p in recordings)
        print(f"{len(recordings)} new recordings, {size / 1e6:.0f} MB")

    results = []
    with tempfile.TemporaryDirectory() as folder:
        try:
            for number in range(1, STARTS + 1):
                if recordings:
                    remove_new(args.data, recordings)
                    for recording in recordings:
                        copy = args.data / "raw" / recording.name
                        shutil.copy2(recording, copy)
                        # A real recording was saved long before; don't measure our copying.
                        with open(copy, "rb+") as written:
                            os.fsync(written.fileno())
                    time.sleep(2)
                result = one_start(args.data, Path(folder), number)
                results.append(result)
                print(
                    f"start {number}: browser {result['browser']:.2f} s "
                    f"(its request: {result['request']}), list {result['list']:.2f} s, "
                    f"{result['sessions']} sessions",
                    flush=True,
                )
        finally:
            if recordings:
                remove_new(args.data, recordings)

    median = statistics.median(r["list"] for r in results)
    slowest = max(r["browser"] for r in results)
    answered = sum(r["request"] == 200 for r in results)
    print(f"list ready, median: {median:.2f} s (limit {LIST_LIMIT_S})")
    print(f"browser called, slowest: {slowest:.2f} s (limit {BROWSER_LIMIT_S})")
    print(f"browser requests answered 200: {answered} of {len(results)}")
    ok = median <= LIST_LIMIT_S and slowest <= BROWSER_LIMIT_S and answered == len(results)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


# ---------------------------------------------------------------------------- answers


def cmd_answers(args) -> int:
    with served(args.data) as get:
        sessions = items_of(get("/api/sessions?limit=500")[1])
        laps = {
            s["session_uid"]: items_of(get(f"/api/sessions/{s['session_uid']}/laps")[1])
            for s in sessions
        }
        uid = max(laps, key=lambda u: len(laps[u]))
        print(f"session {uid}, {len(laps[uid])} laps")
        base = f"/api/sessions/{uid}"
        checks = [
            ("compare", comparison_url(uid, laps[uid]), COMPARE_LIMIT_S),
            ("laps", f"{base}/laps", READ_LIMIT_S),
            ("stints", f"{base}/stints", READ_LIMIT_S),
            ("details", base, READ_LIMIT_S),
        ]
        ok = True
        for name, url, limit in checks:
            get(url)  # warm-up
            times = []
            for _ in range(5):
                before = time.perf_counter()
                status, _body = get(url)
                times.append(time.perf_counter() - before)
                if status != 200:
                    raise RuntimeError(f"{url} answered {status}")
            median = statistics.median(times)
            ok &= median <= limit
            print(
                f"{name}: median {median:.3f} s (limit {limit}) "
                f"{'PASS' if median <= limit else 'FAIL'}"
            )
    return 0 if ok else 1


# ---------------------------------------------------------------------------- rebuild


def stored_as_compressed(data: Path) -> dict[str, bool]:
    """recording id -> whether it was compressed when the library entry was built."""
    import pyarrow.parquet as pq

    stored: dict[str, bool] = {}
    for file in (data / "derived" / "sessions").glob("*/recordings.parquet"):
        for row in pq.read_table(file, columns=["recording_id", "compressed"]).to_pylist():
            stored[row["recording_id"]] = row["compressed"]
    return stored


def copy_recording(files: dict[bool, Path], compressed: bool | None, raw: Path) -> None:
    """Copy a recording in the form the library entry was built from.

    The library's copy is compressed after processing, and the processed files record the
    form and size of what was read, so it is expanded again when that was uncompressed.
    """
    from f1dc.ingest.compress import open_raw

    if compressed is False and False not in files:
        source = files[True]
        with open_raw(source) as packed, open(raw / source.name.removesuffix(".zst"), "wb") as out:
            shutil.copyfileobj(packed, out, 1024 * 1024)
    else:
        source = files.get(bool(compressed), files.get(False, files.get(True)))
        shutil.copy2(source, raw / source.name)


def table_differences(old_file: Path, new_file: Path) -> list[str]:
    import pyarrow.parquet as pq

    old, new = pq.read_table(old_file), pq.read_table(new_file)
    name = f"{old_file.parent.name}/{old_file.name}"
    if not old.schema.equals(new.schema):
        return [f"{name}: schema differs"]
    if old.num_rows != new.num_rows:
        return [f"{name}: {old.num_rows} rows -> {new.num_rows}"]
    ignored = {"ingested_at", "ingest_version"} | (
        {"path"} if old_file.name == "recordings.parquet" else set()
    )
    found = []
    for column in (c for c in old.column_names if c not in ignored):
        pairs = zip(old.column(column).to_pylist(), new.column(column).to_pylist(), strict=True)
        for row, (a, b) in enumerate(pairs):
            if a != b and not (a != a and b != b):  # NaN equals NaN here
                found.append(f"{name}: row {row}, {column}: {short(a)} -> {short(b)}")
    return found


def rebuild_one(data: Path, root: Path, uid: str, group: list, stored: dict):
    """Process one session's recordings in their own library and compare what comes out."""
    library = root / uid
    (library / "raw").mkdir(parents=True)
    for recording_id, files in group:
        copy_recording(files, stored.get(recording_id), library / "raw")
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "f1dc.cli.main",
            "ingest",
            "--data-dir",
            str(library),
            "--no-compress",
        ],
        capture_output=True,
        text=True,
        errors="replace",
    )
    found: list[str] = []
    notes: list[str] = []
    # A recording that can't be read is only a failure if the library has its session,
    # which then shows below as missing.
    notes += [
        f"ingest: {line.strip()}"
        for line in run.stderr.splitlines()
        if line.strip().startswith("error:")
    ]
    built = sorted((library / "derived" / "sessions").glob("[!.]*"))
    for new_dir in built:
        old_dir = data / "derived" / "sessions" / new_dir.name
        if not old_dir.is_dir():
            found.append(f"session {new_dir.name}: only in the rebuilt library")
            notes.append(found[-1])
            continue
        names = {p.name for p in old_dir.glob("*.parquet")}
        new_names = {p.name for p in new_dir.glob("*.parquet")}
        found += [
            f"{new_dir.name}/{n}: only in one of the two"
            for n in names ^ (new_names - (ADDED_FILES - names))
        ]
        for name in sorted(names & new_names):
            found += table_differences(old_dir / name, new_dir / name)
    if not built:
        notes.append(f"recordings of {uid}: hold no session")
    if run.returncode not in (0, 6):  # 6: packets of an unknown format
        notes.append(f"{uid}: ingest ended with code {run.returncode}: {run.stderr[-300:]}")
    shutil.rmtree(library)
    return {p.name for p in built}, found, notes


def cmd_rebuild(args) -> int:
    recordings: dict[str, dict[bool, Path]] = {}
    for file in sorted((args.data / "raw").iterdir()):
        if file.name.endswith((".f1raw", ".f1raw.zst")):
            form = file.name.endswith(".zst")
            recordings.setdefault(file.name.split(".f1raw")[0], {})[form] = file
    groups: dict[str, list] = {}
    for recording_id, files in recordings.items():
        groups.setdefault(recording_id.split("_")[-1], []).append((recording_id, files))

    stored = stored_as_compressed(args.data)
    expected = {p.name for p in (args.data / "derived" / "sessions").glob("[!.]*") if p.is_dir()}
    if args.only:
        wanted = set(args.only.split(","))
        if unknown := wanted - set(groups):
            sys.exit(f"no recording for session(s) {', '.join(sorted(unknown))}")
        groups = {uid: group for uid, group in groups.items() if uid in wanted}
        expected &= wanted

    # Largest first, so the last ones running are small.
    order = sorted(
        groups, key=lambda u: -sum(f.stat().st_size for _, fs in groups[u] for f in fs.values())
    )
    print(f"rebuilding {len(order)} session(s), {args.jobs} at a time", flush=True)
    started = time.monotonic()
    with (
        tempfile.TemporaryDirectory(prefix="f1dc-rebuild-") as root,
        ThreadPoolExecutor(args.jobs) as pool,
    ):
        results = list(
            pool.map(
                lambda uid: rebuild_one(args.data, Path(root), uid, groups[uid], stored), order
            )
        )

    built: set[str] = set()
    found: list[str] = []
    for uids, differences_found, notes in results:
        built |= uids
        found += differences_found
        for note in notes:
            print(f"  {note}")
    for uid in sorted(expected - built):
        found.append(f"session {uid}: not in the rebuilt library")
        print(f"  {found[-1]}")
    print(
        f"{len(built & expected)} of {len(expected)} session(s) compared "
        f"in {time.monotonic() - started:.0f} s"
    )
    return report(found)


# ---------------------------------------------------------------------------- command line


def main(argv: list[str]) -> int:
    if argv[:1] == ["_browser"]:  # hidden: this file as the BROWSER
        return browser_helper(argv[1], argv[2])

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", type=Path, required=True, help="a copy of the library")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(required=True)

    def command(name: str, function, help_text: str) -> argparse.ArgumentParser:
        added = sub.add_parser(name, parents=[common], help=help_text)
        added.set_defaults(function=function)
        return added

    command("save", cmd_save, "store every answer").add_argument("file", type=Path)
    command("same", cmd_same, "compare with stored answers").add_argument("file", type=Path)
    start = command("start", cmd_start, f"time {STARTS} starts")
    start.add_argument("--new", action="store_true", help="with recordings to process")
    start.add_argument("--recordings", type=Path, help="folder of .f1raw files, for --new")
    command("answers", cmd_answers, "time the answers for the longest session")
    rebuild = command("rebuild", cmd_rebuild, "process everything again and compare")
    rebuild.add_argument("--only", help="session uids, separated by commas")
    rebuild.add_argument("--jobs", type=int, default=4, help="processes at the same time")

    args = parser.parse_args(argv)
    args.data = refuse_real_library(args.data)
    if not (args.data / "raw").is_dir() or not (args.data / "derived").is_dir():
        sys.exit(f"{args.data} has no raw/ and derived/ folders")
    return args.function(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
