"""Replay a recording through the live engine (feature 004, US5, research R9).

The same ``FrameScheduler`` and engines as the live service, driven by each
record's own capture timestamp, so a replay *is* the live behaviour (SC-006). ``speed``
1.0 keeps the original pace; 0 runs as fast as possible (used by the tests).
"""

from __future__ import annotations

import time
from pathlib import Path

from rdc.capture.rawlog import iter_records
from rdc.ingest.compress import open_raw
from rdc.live.engine import LiveEngine
from rdc.live.service import FrameScheduler, Sink
from rdc.live.switch import GameSwitch, all_games

TICK_S = 0.05


def replay(
    log_path: Path,
    sink: Sink,
    engine: LiveEngine | GameSwitch | None = None,
    *,
    speed: float = 1.0,
    start_s: float = 0.0,
    stop=None,
) -> FrameScheduler:
    """Feed ``log_path`` through the engine. ``start_s`` skips that many seconds of the
    recording (fed through the engine without sending, so state is correct). ``stop`` is
    an optional threading.Event."""
    engine = all_games(engine or LiveEngine())
    sending = FrameScheduler(engine, sink)
    silent = FrameScheduler(engine, lambda _b: None)
    first: float | None = None
    wall0 = time.perf_counter()
    last_tick = None
    with open_raw(Path(log_path)) as fh:
        for record in iter_records(fh):
            if stop is not None and stop.is_set():
                break
            t = record.timestamp
            if first is None:
                first = t
            elapsed = t - first
            scheduler = silent if elapsed < start_s else sending
            # Ticks inside gaps between packets, as the live loop's 50 ms timeout does.
            if last_tick is not None:
                while t - last_tick > TICK_S:
                    last_tick += TICK_S
                    scheduler.tick(last_tick)
            last_tick = t
            if speed > 0 and scheduler is sending:
                due = wall0 + (elapsed - start_s) / speed
                delay = due - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
            scheduler.on_packet(record.payload, t)
    return sending
