"""Feed a recording to the live state and compare it with the library (feature 010).

No network: the packets go straight into ``LiveEngine`` and ``Board``, by the recording's own
clock. The library is what ingest made of the same recording. Prints numbers, no names.

Usage:
    python tools/check_live.py <recording> [<next part> ...] <data folder>
        [--thin] [--out messages.jsonl [--every S] [--laps A-B]]

<data folder>  the one with ``derived/``. It is only read.
--thin         only the packets that are read when a page opens during a drive (design 5.1)
--out          write what a page would get, one JSON object per line:
               {"at": seconds, "event": "fast", "data": {...}}. Drivers are called "Driver 1"...
--every        at most one ``fast``, ``car`` and ``race`` in this many seconds
--laps         only while the driver is on these laps
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1dc.analysis.compare import CompareError
from f1dc.analysis.race import race as library_race
from f1dc.capture.rawlog import iter_records
from f1dc.config import Paths
from f1dc.ingest.compress import open_raw
from f1dc.live import messages
from f1dc.live.board import Board
from f1dc.live.engine import LiveEngine
from f1dc.store import layout

#: Seconds between two messages of each kind (design 4.3).
RATES = {"fast": 0.05, "car": 0.2, "race": 0.5}
#: Of the packets that come 60 times per second, one in this many is enough to catch up.
THIN = {0: 30, 2: 6, 6: 30, 7: 30, 13: 30}
#: Live field -> column of the library's laps.
LAP_COLUMNS = {
    "ms": "lap_time_ms", "s1": "sector1_ms", "s2": "sector2_ms", "s3": "sector3_ms",
    "counts": "counts", "why_not": "exclusion_reason", "tyre": "tyre_visual_compound",
    "age": "tyre_age_laps", "pos": "car_position",
}
WHEELS = ("fl", "fr", "rl", "rr")


class Writer:
    """What a page would get, as JSON lines."""

    def __init__(self, path: Path, every: float, laps: range | None) -> None:
        self.file = path.open("w", encoding="utf-8", newline="\n")
        self.every, self.laps = every, laps
        self.next = dict.fromkeys(RATES, 0.0)
        self.sent = dict.fromkeys(("drive", "laps", "log"), -1)
        self.count: Counter = Counter()

    def _write(self, at: float, event: str, data: object) -> None:
        if event == "drive":
            for i, car in enumerate(data["cars"]):
                car["name"] = f"Driver {i + 1}"
        if not self.count:
            self._line(at, "state", {"state": "live", "silent_s": 0, "reading": False})
        self._line(at, event, data)

    def _line(self, at: float, event: str, data: object) -> None:
        line = {"at": round(at, 3), "event": event, "data": data}
        self.file.write(json.dumps(line, separators=(",", ":"), allow_nan=False) + "\n")
        self.count[event] += 1

    def tick(self, engine: LiveEngine, board: Board, at: float, now: float) -> None:
        if board.session is None or engine.lap is None:
            return
        if self.laps is not None and engine.lap.current_lap_num not in self.laps:
            return
        for event, changes, make in (
            ("drive", board.drive_changes, lambda: messages.drive(engine, board, None)),
            ("laps", board.lap_changes, lambda: messages.laps(board)),
            ("log", board.log_changes, lambda: messages.log(board)),
        ):
            if self.sent[event] != changes:
                self.sent[event] = changes
                self._write(at, event, make())
        for event, make in (
            ("fast", lambda: messages.fast(engine, board, now)),
            ("car", lambda: messages.car(engine, board)),
            ("race", lambda: messages.race(engine, board, now)),
        ):
            if at >= self.next[event]:
                self.next[event] = at + max(RATES[event], self.every) - 0.005
                self._write(at, event, make())


class Watch:
    """What the live state says when cars cross the line."""

    def __init__(self) -> None:
        self.lap = [0] * 22
        self.positions: dict[tuple[int, int], int] = {}
        """(car, finished lap) -> its position right after the line."""
        self.gaps: dict[tuple[int, int], tuple[float | None, bool]] = {}
        """(car, lap) -> gap to the driver when the second of the two ends that lap, and
        whether one of them was in the pits."""
        self.reference: dict[int, tuple[float, int]] = {}
        """Lap -> the last gap to the reference lap, and the time of the reference."""
        self.loss_at_entry: dict[int, dict] = {}
        self._pit = 0

    def tick(self, engine: LiveEngine, board: Board, now: float) -> None:
        me = board.cars[board.me]
        for i, car in enumerate(board.cars):
            if not car.seen or car.lap == self.lap[i]:
                continue
            if self.lap[i] and car.lap == self.lap[i] + 1:
                done = self.lap[i]
                self.positions[i, done] = car.pos
                for j in range(22) if i == board.me else (i,):
                    if j != board.me and board.cars[j].lap > done and me.lap > done:
                        pits = board.cars[j].pit != 0 or me.pit != 0
                        self.gaps[j, done] = (board.gap(j), pits)
            self.lap[i] = car.lap
        if me.pit and not self._pit:
            self.loss_at_entry[me.lap] = messages.race(engine, board, now)["loss"]
        self._pit = me.pit

    def reference_gap(self, engine: LiveEngine, board: Board, now: float) -> None:
        if engine.reference is None or board.session is None:
            return
        fast = messages.fast(engine, board, now)
        if fast["gap"] is not None:
            self.reference[fast["lap"]] = (fast["gap"] * 1000, engine.reference.lap_time_ms)


def play(files: list[Path], thin: bool, writer: Writer | None):
    engine, board, watch = LiveEngine(), Board(), Watch()
    seen: Counter = Counter()
    packets, sampled, offset, at = 0, None, 0.0, 0.0
    for file in files:
        first = None
        with open_raw(file) as fh:
            for record in iter_records(fh):
                payload = record.payload
                pid = payload[6] if len(payload) > 6 else 255
                seen[pid] += 1
                if thin and seen[pid] % THIN.get(pid, 1):
                    continue
                if first is None:
                    first = record.timestamp - offset
                at = record.timestamp - first
                engine.feed(payload, at)
                board.feed(payload, at)
                packets += 1
                if board.t != sampled and pid == 2:
                    sampled = board.t
                    watch.reference_gap(engine, board, at)
                    watch.tick(engine, board, at)
                if writer:
                    writer.tick(engine, board, at, at)
        offset = at + 1.0
    return engine, board, watch, packets


# ---------------------------------------------------------------------------- comparing


def percentile(values: list[float], share: float) -> float:
    return sorted(values)[min(len(values) - 1, int(share * len(values)))]


def line(what: str, good: int, of: int, more: str = "") -> None:
    mark = "OK " if good == of else "NOT"
    print(f"{mark} {what}: {good} of {of}{'  ' + more if more else ''}")


def compare_laps(board: Board, rows: list[dict]) -> None:
    live = {lap["lap"]: lap for lap in messages.laps(board)}
    library = {row["lap_number"]: row for row in rows if row["lap_time_ms"]}
    line("finished laps that both have", len(live.keys() & library.keys()),
         len(live.keys() | library.keys()))
    both = sorted(live.keys() & library.keys())
    for name, column in LAP_COLUMNS.items():
        # The library writes 0 for a tyre and a place that it didn't receive.
        unknown = {n for n in both if not library[n]["tyre_visual_compound"]}
        wrong = [n for n in both if live[n][name] != library[n][column]
                 and not (n in unknown and live[n][name] is None and not library[n][column])]
        line(f"your laps, {name}", len(both) - len(wrong), len(both),
             ", ".join(f"lap {n}: {live[n][name]} / {library[n][column]}" for n in wrong[:4]))
    wear = [max(abs(a - (library[n][f"tyre_wear_{w}"] or 0))
                for a, w in zip(live[n]["wear"], WHEELS, strict=True))
            for n in both if live[n]["wear"]]
    line("your laps, wear within 0.1", sum(w <= 0.1 for w in wear), len(wear))


def compare_reference(watch: Watch, rows: list[dict]) -> None:
    """At the line, the gap to the reference lap is the difference of the lap times."""
    off = {
        row["lap_number"]: abs(gap - (row["lap_time_ms"] - reference))
        for row in rows
        if row["lap_time_ms"] and row["lap_number"] in watch.reference
        for gap, reference in (watch.reference[row["lap_number"]],)
    }
    if off:
        line("gap to the reference lap at the line within 50 ms",
             sum(ms <= 50 for ms in off.values()), len(off),
             ", ".join(f"lap {n}: {ms:.0f} ms" for n, ms in off.items() if ms > 50)
             or f"largest {max(off.values()):.0f} ms")


def compare_race(board: Board, watch: Watch, library: dict, field_laps: list[dict]) -> None:
    times = {(row["car_idx"], row["lap_number"]): row["lap_time_ms"] for row in field_laps}
    live = {(i, n): ms for i, car in enumerate(board.cars) for n, ms in car.times.items()}
    line("lap times of every car", sum(live.get(k) == ms for k, ms in times.items()), len(times))
    best = {car["car_idx"]: car["best_lap_ms"] for car in library["cars"]}
    line("best laps", sum(board.cars[i].best_ms(False) == ms for i, ms in best.items()), len(best))

    checked = {"your position at the line": [], "every car's position at its line": []}
    gaps, unknown, in_pits = [], 0, 0
    for car in library["cars"]:
        i = car["car_idx"]
        for n, place in enumerate(car["position"], 1):
            if (i, n) in watch.positions:
                same = watch.positions[i, n] == place
                checked["every car's position at its line"].append(same)
                if i == board.me:
                    checked["your position at the line"].append(same)
        for n, ms in enumerate(car["to_you_ms"], 1):
            if (i, n) not in watch.gaps:
                continue
            gap, pits = watch.gaps[i, n]
            in_pits += pits
            if gap is None:
                unknown += not pits
            elif not pits:
                gaps.append(abs(-gap - ms / 1000))
    for what, found in checked.items():
        line(what, sum(found), len(found))
    if gaps:
        for limit, share in ((0.1, 0.95), (0.3, 1.0)):
            near = sum(gap <= limit for gap in gaps)
            ok = near >= share * len(gaps)
            print(f"{'OK ' if ok else 'NOT'} gap at the line within {limit} s: {near} of "
                  f"{len(gaps)} ({100 * near / len(gaps):.2f} %)")
        print(f"    gap at the line: middle {median(gaps) * 1000:.0f} ms, 95 % "
              f"{percentile(gaps, 0.95) * 1000:.0f} ms, largest {max(gaps) * 1000:.0f} ms; "
              f"not known {unknown}; in the pits {in_pits}")


def compare_events(board: Board, library: dict) -> None:
    def of(event: dict) -> tuple | None:
        kind = event["kind"]
        if kind == "overtake" and event["about_you"] is None:
            return None  # the page leaves out the ones far from the driver
        if kind == "penalty":
            if "warning" in event["text"]:
                return ("warning", event["car_idx"]) if event["about_you"] else None
            return (kind, event["car_idx"]) if " s penalty" in event["text"] else None
        other = event["other_idx"] if kind == "overtake" else None
        return (kind, event["car_idx"]) if other is None else (kind, event["car_idx"], other)

    theirs = Counter(filter(None, map(of, library["events"])))
    ours: Counter = Counter()
    for e in board.events:
        if e.kind == "overtake" and board.me in (e.a, e.b):
            ours[e.kind, e.a, e.b] += 1
        elif e.kind == "penalty" and not e.value:
            continue  # a stop-and-go has no seconds
        elif e.kind in ("warning", "fastest", "retired", "winner", "penalty"):
            ours[e.kind, e.a] += 1
    for kind in sorted({key[0] for key in ours | theirs}):
        a = Counter({k: v for k, v in ours.items() if k[0] == kind})
        b = Counter({k: v for k, v in theirs.items() if k[0] == kind})
        line(f"events, {kind}", (a & b).total(), (a | b).total())


def print_stops(board: Board, watch: Watch) -> None:
    losses = board.stop_losses_ms()
    others = [ms / 1000 for i, _, ms in losses if i != board.me]
    stops = [v for car in board.cars for v in car.visits if v.new_tyre]
    print(f"    stops with new tyres: {len(stops)}, measured: {len(losses)}"
          + (f"; the other cars lost {median(others):.1f} s in the middle, "
             f"{min(others):.1f} to {max(others):.1f}" if others else ""))
    mine = {visit.t: ms for i, visit, ms in losses if i == board.me}
    for visit in board.cars[board.me].visits:
        if visit.new_tyre:
            ms = mine.get(visit.t)
            known = watch.loss_at_entry.get(visit.lap) or {}
            print(f"    your stop on lap {visit.lap}: lost "
                  f"{'not known' if ms is None else f'{ms / 1000:.1f} s'}, forecast when "
                  f"entering {known.get('s') or 'not known'} ({known.get('stops', 0)} stops)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recording", type=Path, nargs="+")
    parser.add_argument("data", type=Path)
    parser.add_argument("--thin", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--every", type=float, default=0.0)
    parser.add_argument("--laps", type=lambda s: range(int(s.split("-")[0]), int(s.split("-")[1]) + 1))
    args = parser.parse_args()

    writer = Writer(args.out, args.every, args.laps) if args.out else None
    _engine, board, watch, packets = play(args.recording, args.thin, writer)
    if writer:
        writer.file.close()
        print(f"    messages: {dict(writer.count)}, "
              f"{args.out.stat().st_size / 1e6:.1f} MB")
    if board.session is None:
        print("NOT the recording has no drive")
        return 1
    print(f"    {board.session.track_name}, {board.session.session_type_name}, "
          f"{board.count} cars, {packets} packets{', thinned out' if args.thin else ''}")

    paths, uid = Paths(args.data), str(board.session_uid)
    folder = layout.readable_session_dir(paths, uid)
    if folder is None:
        print("NOT the library doesn't have this drive")
        return 1

    def rows(name: str) -> list[dict]:
        return pq.read_table(folder / name, partitioning=None).to_pylist()

    laps = rows(layout.LAPS_FILE)
    compare_laps(board, laps)
    if not args.thin:  # with every 6th packet, the last one is too far from the line
        compare_reference(watch, laps)
    try:
        library = library_race(paths, uid)
    except CompareError as error:
        print(f"    no comparison with other cars: {error}")
        return 0
    compare_race(board, watch, library, rows(layout.FIELD_LAPS_FILE))
    compare_events(board, library)
    print_stops(board, watch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
