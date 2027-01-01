"""T038 -- the rdc command line.

The driver is never required to use this: FR-025 demands a desktop shortcut and no
command line for normal use. But every action must be reachable from here, for testing
and for recovery.

Sub-command modules are imported lazily so that `rdc record` -- the one command that
matters when data is on the line -- does not pull in pyarrow, duckdb or fastapi.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import stat
import sys
import threading
import time
import traceback
from pathlib import Path

from rdc.config import ConfigError, Paths, load_paths

EXIT_USAGE = 2
EXIT_APP_GONE = 9


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data-dir", type=Path, default=None, help="override the data directory")
    parser.add_argument(
        "--allow-sync-root",
        action="store_true",
        help="permit a cloud-synced data directory (strongly discouraged)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rdc", description="Racing Data Center")
    parser.add_argument(
        "-v", "--verbose", action="count", default=0,
        help="show diagnostic logging; repeat for debug detail",
    )
    # With a metavar, the usage doesn't list the commands, so hidden ones stay hidden.
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")

    p_record = sub.add_parser("record", help="capture telemetry until stopped")
    _add_common(p_record)
    p_record.add_argument("--port", type=int, default=20777)
    p_record.add_argument("--host", default="0.0.0.0")
    p_record.add_argument("--status-file", type=Path, default=None)
    p_record.add_argument(
        "--forward-port", type=int, default=20778,
        help="forward packets to the live service on this loopback port (0 = off)",
    )

    p_launch = sub.add_parser("launch", help="open the recorder window")
    _add_common(p_launch)
    p_launch.add_argument("--port", type=int, default=20777)

    p_ingest = sub.add_parser("ingest", help="interpret raw logs into the derived store")
    _add_common(p_ingest)
    p_ingest.add_argument("paths", nargs="*", type=Path, help="raw logs; default is all new ones")
    p_ingest.add_argument("--all", action="store_true", help="every raw log found")
    p_ingest.add_argument("--force", action="store_true", help="re-ingest even if current")
    p_ingest.add_argument("--no-compress", action="store_true", help="skip zstd compression")
    # How the library app runs it (feature 007): progress as JSON lines on stdout.
    p_ingest.add_argument("--child", action="store_true", help=argparse.SUPPRESS)

    p_serve = sub.add_parser("serve", help="run the local read-only web app")
    _add_common(p_serve)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8420)
    p_serve.add_argument("--open", action="store_true", help="open a browser")

    p_open = sub.add_parser(
        "open", help="interpret new recordings and open the library in a browser"
    )
    _add_common(p_open)
    p_open.add_argument("--host", default="127.0.0.1")
    p_open.add_argument("--port", type=int, default=8420)
    # How the recorder window starts it (features 008 and 010): after a drive, or on a page.
    how = p_open.add_mutually_exclusive_group()
    how.add_argument(
        "--page",
        choices=["live"],
        help="open this page; nothing is processed while the recorder is open",
    )
    how.add_argument(
        "--after-drive",
        type=float,
        metavar="TIME",
        help="open no page, only the summary of the drive recorded since this Unix time",
    )

    p_doctor = sub.add_parser("doctor", help="diagnose the setup")
    _add_common(p_doctor)
    p_doctor.add_argument("--port", type=int, default=20777)
    p_doctor.add_argument("--listen-seconds", type=float, default=10.0)

    p_prune = sub.add_parser("prune", help="delete raw logs past the retention window")
    _add_common(p_prune)
    p_prune.add_argument("--older-than", default="90d")
    p_prune.add_argument("--dry-run", action="store_true")
    p_prune.add_argument("--yes", action="store_true")

    p_delete = sub.add_parser("delete", help="PERMANENTLY delete a session and its recording")
    _add_common(p_delete)
    p_delete.add_argument("session_uid")
    p_delete.add_argument("--confirm", required=True, help="the session's circuit name")

    # How the recorder window lists its drives (feature 009). Without help, it isn't shown.
    p_window = sub.add_parser("window")
    window_sub = p_window.add_subparsers(dest="window_command", required=True)
    w_list = window_sub.add_parser("list", help="the drives recorded since a moment, as JSON")
    _add_common(w_list)
    w_list.add_argument("--since", type=float, required=True, metavar="TIME", help="a Unix time")
    w_delete = window_sub.add_parser("delete", help="PERMANENTLY delete some of these drives")
    _add_common(w_delete)
    w_delete.add_argument("--since", type=float, required=True, metavar="TIME", help="a Unix time")
    w_delete.add_argument(
        "--listed", type=float, metavar="TIME",
        help="when the drives were listed; a drive recorded further since then is kept",
    )
    w_delete.add_argument("session_uids", nargs="+", metavar="UID")

    p_star = sub.add_parser("star", help="keep a session's raw log permanently")
    _add_common(p_star)
    p_star.add_argument("session_uid")
    p_star.add_argument("--remove", action="store_true")

    p_live = sub.add_parser("live", help="drive the steering wheel from live game data")
    _add_common(p_live)
    p_live.add_argument("--port", default=None, help="wheel serial port, e.g. COM5")

    p_wheel = sub.add_parser("wheel", help="steering-wheel tools (ports, replay, inspect)")
    wsub = p_wheel.add_subparsers(dest="wheel_command", required=True)
    w_ports = wsub.add_parser("ports", help="list serial ports and which is the Wheelbase")
    _add_common(w_ports)
    w_example = wsub.add_parser("example", help="print the protocol's worked-example frame")
    _add_common(w_example)
    w_example.add_argument("--write-doc", action="store_true",
                           help="regenerate docs/wheel-protocol.md")
    w_replay = wsub.add_parser("replay", help="send a recording to the wheel at its original pace")
    _add_common(w_replay)
    w_replay.add_argument("recording", help="a raw log path or a session uid")
    w_replay.add_argument("--port", default=None, help="serial port (default: wheel.json/detected)")
    w_replay.add_argument("--speed", type=float, default=1.0, help="1 = real time, 2 = double")
    w_replay.add_argument("--start", type=float, default=0.0, help="skip this many seconds")
    w_inspect = wsub.add_parser("inspect", help="show the frames the wheel would receive")
    _add_common(w_inspect)
    w_inspect.add_argument("--replay", dest="recording", default=None,
                           help="a raw log path or a session uid (never touches a serial port)")
    w_inspect.add_argument("--port", default=None, help="decode what arrives on this port")
    w_inspect.add_argument("--baud", type=int, default=115200)
    w_inspect.add_argument("--speed", type=float, default=1.0, help="1 = real time, 0 = fastest")
    w_inspect.add_argument("--start", type=float, default=0.0, help="skip this many seconds")
    w_inspect.add_argument("--log", action="store_true",
                           help="one line per frame instead of a refreshing screen")

    return parser


def cmd_record(args: argparse.Namespace) -> int:
    from rdc.capture.memory import MemorySource
    from rdc.capture.recorder import Recorder

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    recorder = Recorder(
        paths.raw_dir,
        args.status_file or paths.status_path,
        port=args.port,
        host=args.host,
        forward_port=args.forward_port,
        memory=MemorySource(),
    )

    def handle(_sig: int, _frame: object) -> None:
        recorder.stop()

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)

    print(f"listening on {args.host}:{args.port} -> {paths.raw_dir}", flush=True)
    result = recorder.run()

    if result.message:
        print(result.message, file=sys.stderr)
    for session in result.sessions:
        print(
            f"  {session.path.name}: {session.packets} packets, "
            f"{session.bytes / 1e6:.1f} MB, {session.loss_pct:.3f}% lost"
            + ("  [started late]" if session.started_late else "")
        )
    return result.exit_code


def _resolve_recording(paths, ref: str) -> Path:
    candidate = Path(ref)
    if candidate.exists():
        return candidate
    from rdc.store import catalog

    session = catalog.get_session(paths, ref)
    if session is None:
        raise ConfigError(f"no recording file or session uid {ref!r}")
    for suffix in (".f1raw", ".f1raw.zst"):
        path = paths.raw_dir / f"{session['recording_id']}{suffix}"
        if path.exists():
            return path
    raise ConfigError(f"the recording of session {ref} is no longer on disk")


def cmd_live(args: argparse.Namespace) -> int:
    from dataclasses import replace

    from rdc.live import config as wheel_config
    from rdc.live.engine import LiveEngine
    from rdc.live.link import SerialLink
    from rdc.live.reference import make_provider
    from rdc.live.service import LiveService

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    cfg = wheel_config.load(paths.data_dir)
    if args.port:
        cfg = replace(cfg, port=args.port)
    engine = LiveEngine(make_provider(paths), cfg.tyre_windows, lookup_in_background=True)
    service = LiveService(paths.data_dir, cfg, engine, SerialLink(cfg.port, cfg.baud))

    def handle(_sig: int, _frame: object) -> None:
        service.stop()

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)
    print(f"live wheel feed: listening on 127.0.0.1:{cfg.listen_port}", flush=True)
    service.run()
    return 0


def cmd_wheel(args: argparse.Namespace) -> int:
    if args.wheel_command == "ports":
        from rdc.live.link import detect_port, list_candidate_ports

        ports = list_candidate_ports()
        for p in ports:
            print(f"  {p.device:8} {'Wheelbase' if p.is_wheelbase else '':9}  {p.description}")
        if not ports:
            print("  no serial ports")
        port, reason = detect_port(None)
        print(f"auto-detect: {port or '-'} ({reason})")
        return 0

    if args.wheel_command == "example":
        from rdc.live import protocol_doc

        print(protocol_doc.example_hex())
        if args.write_doc:
            target = Path(__file__).resolve().parents[3] / "docs" / "wheel-protocol.md"
            protocol_doc.write(target)
            print(f"wrote {target}")
        return 0

    if args.wheel_command == "replay":
        from rdc.live import config as wheel_config
        from rdc.live.engine import LiveEngine
        from rdc.live.link import SerialLink
        from rdc.live.reference import make_provider
        from rdc.live.replay import replay
        from rdc.live.switch import all_games

        paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
        log_path = _resolve_recording(paths, args.recording)
        cfg = wheel_config.load(paths.data_dir)
        link = SerialLink(args.port or cfg.port, cfg.baud)
        link.start()
        deadline = time.monotonic() + 5
        while not link.connected and time.monotonic() < deadline:
            time.sleep(0.05)
        if not link.connected:
            link.stop()
            print(f"error: wheel not connected: {link.detail}", file=sys.stderr)
            return 3
        stop = threading.Event()
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        print(f"replaying {log_path.name} to {link.port} (Ctrl+C to stop)", flush=True)
        engine = LiveEngine(make_provider(paths), cfg.tyre_windows, lookup_in_background=True)
        engine = all_games(engine, paths, lookup_in_background=True)
        try:
            sched = replay(log_path, link.send, engine, speed=args.speed,
                           start_s=args.start, stop=stop)
        finally:
            link.stop()
        print(f"sent {link.frames_sent} frames, dropped {link.frames_dropped}; "
              f"fast/car/session = {sched.sent}")
        return 0

    if args.wheel_command == "inspect":
        from rdc.live import inspect as wheel_inspect

        if bool(args.recording) == bool(args.port):
            print("error: give exactly one of --replay or --port", file=sys.stderr)
            return 2
        if args.recording:
            paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
            log_path = _resolve_recording(paths, args.recording)
            return wheel_inspect.run_replay(log_path, speed=args.speed, start_s=args.start,
                                            log=args.log, paths=paths)
        return wheel_inspect.run_port(args.port, args.baud, log=args.log)
    return 2


def cmd_launch(args: argparse.Namespace) -> int:
    from rdc.launcher.app import main as launcher_main

    return launcher_main(args.data_dir, args.port)


def _end_when_closed(pipe: int) -> None:
    """End the process once the app's end of ``pipe`` is closed, however the app ended."""
    try:
        while os.read(pipe, 1024):
            pass
    except OSError:
        pass
    os._exit(EXIT_APP_GONE)


def _end_with_the_app() -> None:
    """End this process when whoever started it closes its stdin.

    The pipe is read from a copy, and fd 0 left empty: on Windows, a library that looks at
    stdin while another thread waits on it can hang.
    """
    app = os.dup(0)
    with open(os.devnull, "rb") as nothing:
        os.dup2(nothing.fileno(), 0)
    threading.Thread(target=_end_when_closed, args=(app,), daemon=True).start()


def _ingest_as_child(args: argparse.Namespace) -> int:
    """``ingest --child`` (feature 007, design 4.3).

    stdout carries the events alone, one JSON object per line, and everything meant for
    people goes to stderr. The app holds stdin open for as long as it lives.
    """
    events = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    _end_with_the_app()

    started = False

    def send(event: dict) -> None:
        nonlocal started
        started = started or event["event"] == "start"
        try:
            events.write((json.dumps(event) + "\n").encode("utf-8"))
            events.flush()
        except OSError:
            os._exit(EXIT_APP_GONE)  # nobody is reading any more

    code = 1
    try:
        code = _run_ingest(args, send)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        code = 4
    except KeyboardInterrupt:
        code = 0
    except Exception:
        traceback.print_exc()
    if not started:
        send({"event": "start", "total": 0})
    send({"event": "end", "exit_code": code})
    return code


def _run_ingest(args: argparse.Namespace, on_event=None) -> int:
    from rdc.ingest.pipeline import run_ingest

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    return run_ingest(
        paths,
        explicit=args.paths or None,
        force=args.force,
        compress_logs=not args.no_compress,
        on_event=on_event,
    )


def cmd_ingest(args: argparse.Namespace) -> int:
    return _ingest_as_child(args) if args.child else _run_ingest(args)


def _open_browser(url: str) -> None:
    """Open the page in the driver's browser.

    ``webbrowser`` first searches for every browser it knows, which takes about 0.16 s, and
    on Windows then uses the default one anyway. So that one is asked directly, unless the
    BROWSER variable names another.
    """
    if sys.platform == "win32" and "BROWSER" not in os.environ:
        try:
            os.startfile(url)
            return
        except OSError:
            pass  # no default browser: let webbrowser look for one
    import webbrowser

    webbrowser.open(url)


def _serve_library(
    args: argparse.Namespace,
    paths: Paths,
    *,
    open_browser: bool,
    process_new: bool = False,
    after_drive: float | None = None,
    page: str | None = None,
) -> int:
    """Take the port, open the browser, and only then load the server.

    The server and its libraries take seconds to load. The port is already listening, so the
    browser waits for its answer instead of showing an error. Nothing here may import them.
    """
    from rdc.cli.port import is_our_library, take_port

    url = f"http://{args.host}:{args.port}/"
    first_page = f"{url}#/{page}" if page else url
    sock = take_port(args.host, args.port)
    if sock is None:
        # Opening the library twice is normal: show the one that is running.
        if not is_our_library(args.host, args.port, paths.data_dir):
            print(
                f"Port {args.port} is used by another program. Close it, or use --port.",
                file=sys.stderr,
            )
            return 1
        if open_browser:
            _open_browser(first_page)
        return 0

    if open_browser:
        _open_browser(first_page)

    # numpy's OpenBLAS sets aside about 170 MB for matrix work on every core. The library does
    # none, and it runs beside the game (feature 010, Q4).
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

    from rdc.api.main import serve

    def open_summary(uid: str) -> None:
        _open_browser(f"{url}#/drive/{uid}")

    return serve(
        paths,
        sock,
        process_new=process_new,
        allow_sync_root=args.allow_sync_root,
        open_summary=open_summary if process_new else None,
        after_drive=after_drive,
        wait_for_recorder=page == "live",
    )


def cmd_serve(args: argparse.Namespace) -> int:
    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    return _serve_library(args, paths, open_browser=args.open)


def cmd_open(args: argparse.Namespace) -> int:
    """One action for "let me look at my data": serve, and ingest anything new meanwhile.

    This is what the Library desktop shortcut runs, so the driver never has to remember
    that interpreting and viewing are two separate steps.

    With ``--after-drive`` the recorder window runs it: no page is opened now, only the
    summary of the drive once it is ready (feature 008). With ``--page live`` the live page is
    opened, and nothing is processed while the recorder is open (feature 010).
    """
    from rdc.store import layout

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)

    if not layout.raw_logs(paths):
        print("no recordings yet -- start the recorder and drive a session first", flush=True)
    return _serve_library(
        args,
        paths,
        open_browser=args.after_drive is None,
        process_new=True,
        after_drive=args.after_drive,
        page=args.page,
    )


def cmd_doctor(args: argparse.Namespace) -> int:
    from rdc.cli.doctor import run_doctor

    return run_doctor(
        args.data_dir,
        port=args.port,
        listen_seconds=args.listen_seconds,
        allow_sync_root=args.allow_sync_root,
    )


def cmd_prune(args: argparse.Namespace) -> int:
    from rdc.cli.prune import run_prune

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    return run_prune(paths, args.older_than, dry_run=args.dry_run, assume_yes=args.yes)


NOTE_STAYS = (
    "a note of the drive stays in the calendar of the Month page: when, where, its type, its "
    "length and its number of full laps"
)


def cmd_delete(args: argparse.Namespace) -> int:
    from rdc.store.delete import DeleteError, delete_session

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    try:
        report = delete_session(paths, args.session_uid, args.confirm)
    except DeleteError as exc:
        print(f"not deleted: {exc.message}", file=sys.stderr)
        if exc.report is not None:
            for path in exc.report.left_behind:
                print(f"  left behind: {path}", file=sys.stderr)
            if exc.report.has_note:
                print(NOTE_STAYS)
        return 2 if exc.code.startswith("confirmation") else 3
    for path in report.removed:
        print(f"deleted {path}")
    if report.has_note:
        print(NOTE_STAYS)
    return 0


def cmd_window(args: argparse.Namespace) -> int:
    """What the recorder window runs when it is closed (feature 009, design 4.2 and 4.3).

    stdout carries JSON alone, one object per line.
    """
    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    if args.window_command == "delete":
        return _delete_from_window(args, paths)

    from rdc.ingest.recorded import drives_since

    drives = drives_since(paths, args.since)
    print(json.dumps({"drives": [drive.to_dict() for drive in drives]}))
    return 0


def _delete_from_window(args: argparse.Namespace, paths: Paths) -> int:
    listed = time.time() if args.listed is None else args.listed
    if stat.S_ISFIFO(os.fstat(0).st_mode):  # the window: without it, nothing goes on
        _end_with_the_app()

    from rdc.store.delete import delete_window_drives

    def say(line: dict) -> None:
        print(json.dumps(line), flush=True)

    deleted = delete_window_drives(paths, args.since, args.session_uids, say, listed=listed)
    return 0 if deleted else 3


def cmd_star(args: argparse.Namespace) -> int:
    from rdc.store.catalog import set_starred

    paths = load_paths(args.data_dir, allow_sync_root=args.allow_sync_root)
    starred = not args.remove
    set_starred(paths, args.session_uid, starred)
    print(f"session {args.session_uid} {'starred' if starred else 'unstarred'}")
    return 0


COMMANDS = {
    "record": cmd_record,
    "launch": cmd_launch,
    "ingest": cmd_ingest,
    "serve": cmd_serve,
    "open": cmd_open,
    "doctor": cmd_doctor,
    "prune": cmd_prune,
    "star": cmd_star,
    "delete": cmd_delete,
    "window": cmd_window,
    "live": cmd_live,
    "wheel": cmd_wheel,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level={0: logging.WARNING, 1: logging.INFO}.get(args.verbose, logging.DEBUG),
        format="%(asctime)s %(levelname)-7s %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        return COMMANDS[args.command](args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
