"""The real recorder with the stand-in game of ``ac_game.py`` in the place of Assetto Corsa.

:class:`StandInSource` is the recorder's own memory source, told to look for another program and
other names. As a process of its own, which can be killed and whose processor time can be
measured::

    with RecorderProcess(data_dir, prefix, game.pid) as recorder:
        ...
        recorder.kill()

From a shell, the long run of verification 2.7 (Q1 to Q4)::

    python tests/ac_recorder.py measure --seconds 1800 --load-mb 1024
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rdc.capture.memory import GameRun, MemorySource
from rdc.capture.rawlog import iter_records
from rdc.capture.recorder import Recorder
from rdc.wire.header import AC_COPY, AC_FORMAT, decode_header
from tests.ac_game import REAL_PREFIX, GameProcess

FIXTURE = Path(__file__).parent / "fixtures" / "calibration_slice.f1raw"
F1_PACKETS_PER_S = 360


class StandInSource(MemorySource):
    """*pid* 0 means that the game doesn't run yet. *folder* stands for the game's folder."""

    def __init__(self, prefix: str, pid: int, documents: Path, folder: Path | None = None) -> None:
        if prefix.lower().split("\\")[-1].startswith(REAL_PREFIX):
            raise ValueError(f"{prefix} is the name that the real game uses")
        super().__init__(prefix=prefix, program="python.exe", pid=pid, documents=documents)
        self.folder = folder

    def attach(self) -> GameRun | None:
        run = super().attach()
        return replace(run, folder=self.folder) if run is not None and self.folder else run


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def f1_packets() -> list[bytes]:
    """The packets of one F1 23 session."""
    payloads = [r.payload for r in iter_records(FIXTURE)]
    return [p for p in payloads if not decode_header(p).is_menu_state]


class RecorderProcess:
    """The recorder as the window starts it: a process that ends by being killed."""

    def __init__(
        self,
        data_dir: Path,
        prefix: str,
        pid: int,
        *,
        memory: bool = True,
        folder: Path | None = None,
    ) -> None:
        """*folder* stands for the game's folder, with the files of the names."""
        self.port = free_port()
        command = [sys.executable, str(Path(__file__).resolve()), "run", str(data_dir), prefix]
        command += [str(pid), "--port", str(self.port)]
        command += [] if memory else ["--no-memory"]
        command += ["--folder", str(folder)] if folder else []
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
        )
        ready = self._process.stdout.readline().split()
        if ready[:1] != ["ready"]:
            self._process.wait(10)
            raise RuntimeError("the recorder didn't start")
        #: Its own number: in a virtual environment the started program is only a launcher.
        self.pid = int(ready[1])

    def __enter__(self) -> RecorderProcess:
        return self

    def __exit__(self, *exc: object) -> None:
        self.kill()

    def kill(self) -> None:
        if self._process.poll() is None:
            with contextlib.suppress(OSError):
                os.kill(self.pid, signal.SIGTERM)  # on Windows this ends it at once
        self._process.wait(10)
        for stream in (self._process.stdin, self._process.stdout):
            with contextlib.suppress(OSError):
                stream.close()

    def stop(self) -> dict:
        """End it cleanly. Returns what it measured about itself."""
        self._process.stdin.write("stop\n")
        self._process.stdin.flush()
        report = json.loads(self._process.stdout.readline())
        self._process.wait(20)
        return report


def _cycles() -> int:
    """Processor cycles of this process. ``process_time`` counts in steps of 16 ms, and work
    that begins with each tick of the clock can fall between them."""
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.QueryProcessCycleTime.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    count = ctypes.c_uint64()
    k.QueryProcessCycleTime(k.GetCurrentProcess(), ctypes.byref(count))
    return count.value


def _cycles_per_second() -> float:
    before, until = _cycles(), time.perf_counter() + 0.3
    while time.perf_counter() < until:
        pass
    return (_cycles() - before) / 0.3


def _run(args) -> int:
    source = StandInSource(args.prefix, args.pid, args.data_dir / "documents", args.folder)
    recorder = Recorder(
        args.data_dir / "raw",
        args.data_dir / "recorder-status.json",
        port=args.port,
        host="127.0.0.1",
        memory=None if args.no_memory else source,
    )

    def obey() -> None:
        sys.stdin.readline()
        recorder.stop()

    threading.Thread(target=obey, daemon=True).start()
    print("ready", os.getpid(), flush=True)
    began, used = time.monotonic(), _cycles()
    recorder.run()
    seconds, used = time.monotonic() - began, _cycles() - used
    report = {
        "seconds": seconds,
        "cpu_percent": 100 * used / _cycles_per_second() / seconds,
        "f1_packets": sum(s.packets for s in recorder.sessions),
    }
    if recorder.memory is not None:
        report["copies"] = recorder.memory.total_copies
        report["skipped"] = recorder.memory.skipped
        report["dropped"] = recorder.memory.dropped_by_backpressure
    print(json.dumps(report), flush=True)
    return 0


# --------------------------------------------------------------------------------------
# The measured run
# --------------------------------------------------------------------------------------


def copies_of(path: Path) -> list[tuple[float, int]]:
    """Time and number of each copy of a recording. Empty for one of F1 23."""
    copies = []
    for record in iter_records(path):
        header = decode_header(record.payload)
        if (header.packet_format, header.packet_id) == (AC_FORMAT, AC_COPY):
            copies.append((record.timestamp, header.frame_identifier))
    return copies


def _send_f1(port: int, seconds: float) -> int:
    """Packets of F1 23 all the time, at the size per hour of a real race."""
    packets = f1_packets()
    sent, began = 0, time.monotonic()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        while (passed := time.monotonic() - began) < seconds:
            while sent < passed * F1_PACKETS_PER_S:
                sender.sendto(packets[sent % len(packets)], ("127.0.0.1", port))
                sent += 1
            time.sleep(1 / 60)
    return sent


def _write_load(folder: Path, megabytes: int, seconds: float) -> subprocess.Popen:
    """Another program that writes to the same disk, spread over the run."""
    code = (
        "import os,sys,time\n"
        "path,n,s=sys.argv[1],int(sys.argv[2]),float(sys.argv[3])\n"
        "block=os.urandom(1<<20)\n"
        "with open(path,'wb',buffering=0) as f:\n"
        "    for i in range(n):\n"
        "        if i%64==0: f.seek(0)\n"
        "        f.write(block); os.fsync(f.fileno()); time.sleep(s/n)\n"
    )
    return subprocess.Popen(
        [sys.executable, "-c", code, str(folder / "load.bin"), str(megabytes), str(seconds)]
    )


def _busy_cores(seconds: float) -> list[subprocess.Popen]:
    """As a game that uses the whole processor."""
    code = "import sys,time\nend=time.time()+float(sys.argv[1])\nwhile time.time()<end: pass"
    command = [sys.executable, "-c", code, str(seconds + 10)]
    return [subprocess.Popen(command) for _ in range(os.cpu_count() or 1)]


def measure(seconds: float, load_mb: int, *, memory: bool = True, busy: bool = False) -> dict:
    prefix = f"rdc_measure_{os.getpid()}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        data_dir = Path(folder)
        with GameProcess(prefix) as game:
            with RecorderProcess(data_dir, prefix, game.pid, memory=memory) as recorder:
                load = _busy_cores(seconds) if busy else []
                load += [_write_load(data_dir, load_mb, seconds)] if load_mb else []
                time.sleep(1)  # it says that it's ready a moment before it listens
                sent = _send_f1(recorder.port, seconds)
                time.sleep(0.5)
                report = recorder.stop()
                for process in load:
                    process.kill()
                    process.wait(10)
        report["f1_sent"] = sent
        for path in (data_dir / "raw").glob("*.f1raw"):
            copies = copies_of(path)
            if not copies:
                continue  # F1 23
            times, numbers = [at for at, _ in copies], [n for _, n in copies]
            report["copies_per_second"] = (len(copies) - 1) / (times[-1] - times[0])
            report["missing"] = numbers[-1] - len(set(numbers))
            report["missing_percent"] = 100 * report["missing"] / numbers[-1]
            report["longest_gap_ms"] = 1000 * max(b - a for a, b in pairwise(times))
            report["gb_per_hour"] = path.stat().st_size / (times[-1] - times[0]) * 3600 / 1e9
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    commands = ap.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="record until a line comes in")
    run.add_argument("data_dir", type=Path)
    run.add_argument("prefix")
    run.add_argument("pid", type=int)
    run.add_argument("--port", type=int, required=True)
    run.add_argument("--no-memory", action="store_true")
    run.add_argument("--folder", type=Path)
    long = commands.add_parser("measure")
    long.add_argument("--seconds", type=float, default=60)
    long.add_argument("--load-mb", type=int, default=0)
    long.add_argument("--no-memory", action="store_true", help="the recorder without this game")
    long.add_argument("--busy", action="store_true", help="keep all cores busy meanwhile")
    args = ap.parse_args()
    if args.command == "run":
        return _run(args)
    done = measure(args.seconds, args.load_mb, memory=not args.no_memory, busy=args.busy)
    print(json.dumps(done, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
