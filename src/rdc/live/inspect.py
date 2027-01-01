"""`rdc wheel inspect`: show what the wheel would receive (feature 004, US5).

The pure functions (``format_*``, ``render``) build text from decoded frames, so they are
testable without a terminal. ``InspectState`` collects frames from a ``StreamDecoder`` and
keeps per-type rates. Nothing here talks to a serial port unless ``--port`` is used.
"""

from __future__ import annotations

import os
import sys
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from rdc.live.frames import (
    TYPE_CAR,
    TYPE_FAST,
    TYPE_SESSION,
    CarFrame,
    FastFrame,
    SessionFrame,
    StreamDecoder,
    WheelData,
)

NA = "—"
CLEAR = "\x1b[H\x1b[2J"
TYPE_NAMES = {TYPE_FAST: "FAST", TYPE_CAR: "CAR", TYPE_SESSION: "SESSION"}
WHEEL_LABELS = ("FL", "FR", "RL", "RR")


def _v(value: object, fmt: str = "{}") -> str:
    return NA if value is None else fmt.format(value)


def fmt_lap_time(ms: int | None) -> str:
    if ms is None:
        return NA
    minutes, rest = divmod(int(ms), 60_000)
    return f"{minutes}:{rest / 1000:06.3f}"


def fmt_delta(ms: int | None) -> str:
    if ms is None:
        return NA
    return f"{ms / 1000:+.3f} s"


def fmt_gap(ms: int | None, trend: int) -> str:
    if ms is None:
        return NA
    arrow = {1: " ▲", -1: " ▼"}.get(trend, "")
    return f"{ms / 1000:.3f} s{arrow}"


def _flags(f: FastFrame) -> str:
    names = [
        ("active", f.session_active), ("DRS open", f.drs_open),
        ("DRS avail", f.drs_available), ("limiter", f.pit_limiter),
        ("in pit", f.in_pit), ("lap counts", f.lap_counts), ("delta valid", f.delta_valid),
    ]
    on = [n for n, v in names if v]
    return ", ".join(on) if on else "none"


def format_fast(f: FastFrame | None) -> list[str]:
    if f is None:
        return ["FAST     (none yet)"]
    leds = NA if f.rev_leds is None else f"{f.rev_leds:016b}"
    return [
        f"FAST     gear {_v(f.gear)}   speed {_v(f.speed_kph, '{} km/h')}   "
        f"rpm {_v(f.rpm)}   rev {_v(f.rev_pct, '{}%')}   leds {leds}",
        f"         pos {_v(f.position)}   lap {_v(f.lap)}/{_v(f.total_laps)}   "
        f"sector {_v(f.sector)}   distance {_v(f.lap_distance_m, '{} m')}   "
        f"age {_v(f.data_age_ms, '{} ms')}",
        f"         lap {fmt_lap_time(f.lap_time_ms)}   delta {fmt_delta(f.delta_ms)}   "
        f"predicted {fmt_lap_time(f.predicted_ms)}   ref {f.reference}",
        f"         flags: {_flags(f)}",
        f"         race flag {fmt_flag(f.fia_flag)}   {fmt_safety_car(f.safety_car)}   "
        f"yellow ahead {_v(f.yellow_ahead_m, '{} m')}   brake bias {_v(f.brake_bias_pct, '{}%')}",
    ]


FIA_FLAGS = {0: "none", 1: "GREEN", 2: "BLUE", 3: "YELLOW"}
SAFETY_CAR = {0: "no safety car", 1: "SAFETY CAR", 2: "VIRTUAL SAFETY CAR", 3: "formation lap"}


def fmt_flag(v: int | None) -> str:
    return NA if v is None else FIA_FLAGS.get(v, str(v))


def fmt_safety_car(v: int | None) -> str:
    return f"safety car {NA}" if v is None else SAFETY_CAR.get(v, f"safety car {v}")


def format_wheel(label: str, w: WheelData) -> str:
    return (
        f"{label}  inner {_v(w.inner_c, '{}°'):>5}  surf {_v(w.surface_c, '{}°'):>5}  "
        f"brake {_v(w.brake_c, '{}°'):>6}  wear {_v(w.wear_pct, '{}%'):>4}  "
        f"status {_v(w.status)}  press {_v(w.pressure_psi, '{:.1f} psi')}"
    )


def format_car(f: CarFrame | None) -> list[str]:
    if f is None:
        return ["CAR      (none yet)"]
    lines = ["CAR      " + format_wheel(WHEEL_LABELS[0], f.wheels[0])]
    lines += ["         " + format_wheel(lab, w) for lab, w in zip(WHEEL_LABELS[1:], f.wheels[1:], strict=True)]
    lines += [
        f"         fuel {_v(f.fuel_laps, '{:.1f} laps')} ({_v(f.fuel_kg, '{:.1f} kg')})   "
        f"battery {_v(f.battery_pct, '{}%')}   ERS mode {_v(f.ers_mode)}   "
        f"{'race' if f.race else 'non-race'}",
        f"         gap ahead {fmt_gap(f.gap_ahead_ms, f.gap_ahead_trend)}   "
        f"gap behind {fmt_gap(f.gap_behind_ms, f.gap_behind_trend)}   "
        f"tyre {_v(f.tyre_compound)} age {_v(f.tyre_age_laps, '{} laps')}   "
        f"engine {_v(f.engine_temp_c, '{}°')}",
        f"         warnings {_v(f.warnings)} (corner cutting {_v(f.corner_cutting_warnings)})   "
        f"penalties {_v(f.penalties_s, '+{} s')}   unserved drive-through "
        f"{_v(f.unserved_drive_through)} stop-go {_v(f.unserved_stop_go)}",
    ]
    return lines + format_more(f) if f.game else lines


def format_more(f: CarFrame) -> list[str]:
    """The values that only the games after F1 23 have."""
    surfaces = "   ".join(
        f"{label} {'/'.join(_v(value) for value in tyre)}"
        for label, tyre in zip(WHEEL_LABELS, f.surfaces_c or ((None,) * 3,) * 4, strict=True)
    )
    has = NA if f.car_has is None else {0: "none", 1: "DRS", 2: "battery"}.get(f.car_has, "both")
    return [
        f"         fuel {_v(f.fuel_l, '{:.1f} L')} for {_v(f.fuel_range_laps, '{:.2f} laps')}   "
        f"tyre {_v(f.tyre_code)}   grip {_v(f.grip_pct, '{}%')}   "
        f"air {_v(f.air_c, '{}°')}   track {_v(f.track_c, '{}°')}   DRS or battery: {has}",
        f"         surface in/mid/out  {surfaces}",
    ]


def format_session(f: SessionFrame | None) -> list[str]:
    if f is None:
        return ["SESSION  (none yet)"]
    return [
        f"SESSION  {f.track_name or NA}   track id {_v(f.track_id)}   "
        f"type {_v(f.session_type)}   {'active' if f.session_active else 'inactive'}"
        + (f"   game {f.game}" if f.game else "")
    ]


def compact(frame: object) -> str:
    """One-line field dump for --log."""
    if isinstance(frame, CarFrame):
        w = " ".join(
            f"{lab}:{_v(x.inner_c)}/{_v(x.brake_c)}/{_v(x.wear_pct)}"
            for lab, x in zip(WHEEL_LABELS, frame.wheels, strict=True)
        )
        return (f"{w} fuel={_v(frame.fuel_laps)} bat={_v(frame.battery_pct)} "
                f"ers={_v(frame.ers_mode)} ahead={_v(frame.gap_ahead_ms)} "
                f"behind={_v(frame.gap_behind_ms)} tyre={_v(frame.tyre_compound)}"
                + (f" litres={_v(frame.fuel_l)} range={_v(frame.fuel_range_laps)} "
                   f"code={_v(frame.tyre_code)}" if frame.game else ""))
    if isinstance(frame, FastFrame):
        return (f"gear={_v(frame.gear)} speed={_v(frame.speed_kph)} rpm={_v(frame.rpm)} "
                f"pos={_v(frame.position)} lap={_v(frame.lap)} "
                f"lap_time={fmt_lap_time(frame.lap_time_ms)} delta={fmt_delta(frame.delta_ms)} "
                f"sector={_v(frame.sector)}")
    if isinstance(frame, SessionFrame):
        return f"track={frame.track_name or NA} id={_v(frame.track_id)} type={_v(frame.session_type)}"
    return repr(frame)


def format_line(ftype: int, seq: int, frame: object) -> str:
    return f"{TYPE_NAMES.get(ftype, hex(ftype)):7} seq={seq:<5} {compact(frame)}"


class InspectState:
    """Latest frame per type, rates over the last second, and the decoder."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.decoder = StreamDecoder()
        self.clock = clock
        self.latest: dict[int, object] = {}
        self.counts: dict[int, int] = dict.fromkeys(TYPE_NAMES, 0)
        self._times: dict[int, deque[float]] = {t: deque() for t in TYPE_NAMES}

    def feed(self, data: bytes) -> list[tuple[int, int, object]]:
        frames = self.decoder.feed(data)
        now = self.clock()
        for ftype, _seq, frame in frames:
            if ftype in self.counts:
                self.latest[ftype] = frame
                self.counts[ftype] += 1
                self._times[ftype].append(now)
        return frames

    def rate(self, ftype: int) -> int:
        now = self.clock()
        q = self._times[ftype]
        while q and now - q[0] > 1.0:
            q.popleft()
        return len(q)


def render(state: InspectState) -> str:
    d = state.decoder
    lines = ["rdc wheel inspect   (Ctrl+C to quit)", ""]
    lines += format_fast(state.latest.get(TYPE_FAST))  # type: ignore[arg-type]
    lines.append("")
    lines += format_car(state.latest.get(TYPE_CAR))  # type: ignore[arg-type]
    lines.append("")
    lines += format_session(state.latest.get(TYPE_SESSION))  # type: ignore[arg-type]
    lines += [
        "",
        "rate/s   " + "   ".join(f"{n} {state.rate(t)}" for t, n in TYPE_NAMES.items()),
        f"decoder  ok {d.frames_ok}   bad CRC {d.frames_bad_crc}   "
        f"skipped {d.frames_skipped}   discarded {d.bytes_discarded} B",
    ]
    return "\n".join(lines)


def _utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(encoding="utf-8")


def _enable_vt() -> None:
    if sys.platform == "win32":
        os.system("")


def run_replay(log_path: Path, *, speed: float, start_s: float, log: bool, paths,
               out=None, refresh_s: float = 0.25) -> int:
    import threading

    from rdc.live.engine import LiveEngine
    from rdc.live.reference import make_provider
    from rdc.live.replay import replay
    from rdc.live.switch import all_games

    if out is None:
        _utf8_stdout()
    out = out or sys.stdout
    state = InspectState()
    stop = threading.Event()

    def sink(data: bytes) -> None:
        for ftype, seq, frame in state.feed(data):
            if log:
                print(format_line(ftype, seq, frame), file=out, flush=True)

    ticker = None
    if not log:
        _enable_vt()

        def draw() -> None:
            while not stop.wait(refresh_s):
                out.write(CLEAR + render(state) + "\n")
                out.flush()

        ticker = threading.Thread(target=draw, daemon=True)
        ticker.start()
    try:
        engine = LiveEngine(make_provider(paths), lookup_in_background=False)
        replay(log_path, sink, all_games(engine, paths), speed=speed, start_s=start_s, stop=stop)
    except (KeyboardInterrupt, BrokenPipeError, OSError):
        # Ctrl+C, or the reader of a pipe (head) went away.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
    finally:
        stop.set()
        if ticker:
            ticker.join(timeout=1)
    if not log:
        try:
            out.write(CLEAR + render(state) + "\n")
        except OSError:
            pass
    return 0


def run_port(port: str, baud: int, *, log: bool, out=None, refresh_s: float = 0.25) -> int:
    from rdc.live.link import _open_low

    if out is None:
        _utf8_stdout()
    out = out or sys.stdout
    state = InspectState()
    ser = _open_low(port, baud)
    if not log:
        _enable_vt()
    last_draw = 0.0
    try:
        while True:
            data = ser.read(4096)
            if data:
                for ftype, seq, frame in state.feed(data):
                    if log:
                        print(format_line(ftype, seq, frame), file=out, flush=True)
            now = time.monotonic()
            if not log and now - last_draw >= refresh_s:
                last_draw = now
                out.write(CLEAR + render(state) + "\n")
                out.flush()
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()
    return 0
