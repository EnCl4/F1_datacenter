"""The launcher's wheel status line and live-service lifecycle (feature 004, T010)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from f1dc.launcher import app as launcher
from f1dc.launcher.app import wheel_status_text

NOW = 1000.0


def status(state, port="COM5", detail="", fast=0, age=0.5):
    return {
        "updated_at": NOW - age,
        "frames": {"fast": fast, "car": 0, "session": 0},
        "wheel": {"state": state, "port": port, "detail": detail},
    }


def text(st, prev=None, dt=1.0):
    return wheel_status_text(st, prev, dt, now=NOW)


def test_connected_with_rate():
    t = text(status("connected", fast=160), status("connected", fast=100), 1.0)
    assert t == "Wheel: connected on COM5 · 60 frames/s"


def test_connected_without_previous():
    assert text(status("connected")) == "Wheel: connected on COM5"


def test_no_wheel():
    assert text(status("no wheel", port=None)) == "Wheel: no wheel found"


def test_several_wheelbases_asks_for_the_port():
    detail = "several Wheelbases (COM6, COM7): set the port in wheel.json"
    assert text(status("no wheel", port=None, detail=detail)) == f"Wheel: {detail}"


def test_no_wheelbase_found():
    st = status("no wheel", port=None, detail="no Wheelbase found")
    assert text(st) == "Wheel: no wheel found"


def test_busy_port():
    t = text(status("unavailable", detail="PermissionError: Access is denied"))
    assert t == "Wheel: COM5 busy — close the Arduino serial monitor"


def test_unavailable_other():
    assert text(status("unavailable", detail="could not open")) == "Wheel: no wheel found"


def test_reconnecting_and_starting():
    assert text(status("reconnecting")) == "Wheel: reconnecting…"
    assert text(status("starting")) == "Wheel: starting…"


def test_stale_stopped_and_none():
    assert text(status("connected", age=5.0)) == "Wheel: live service not running"
    assert text(status("stopped")) == "Wheel: live service not running"
    assert text(None) == "Wheel: live service not running"


class FakeProc:
    def __init__(self, args, **kw):
        self.args = args
        self.kw = kw
        self.terminated = False
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


def make_app(monkeypatch, fail_live=False):
    procs = []

    def popen(args, **kw):
        if fail_live and "live" in args:
            raise OSError("no")
        p = FakeProc(args, **kw)
        procs.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", popen)
    app = launcher.LauncherApp.__new__(launcher.LauncherApp)
    app.paths = SimpleNamespace(data_dir=Path("D"))
    app.port = 20777
    app._proc = None
    app._live = None
    app._stopping = False
    app._last_restart = 0.0
    app.root = SimpleNamespace(destroy=lambda: None)
    return app, procs


def test_live_started_and_stopped_with_recorder(monkeypatch):
    app, procs = make_app(monkeypatch)
    app.start_recorder()
    assert [p.args[3] for p in procs] == ["record", "live"]
    assert "--data-dir" in procs[1].args
    app.on_close()
    assert all(p.terminated for p in procs)


def test_recording_starts_even_if_live_fails(monkeypatch):
    app, procs = make_app(monkeypatch, fail_live=True)
    app.start_recorder()
    assert app._proc is procs[0] and app._live is None
    app.on_close()
    assert procs[0].terminated


def test_live_exit_does_not_touch_recorder(monkeypatch):
    app, procs = make_app(monkeypatch)
    app.start_recorder()
    procs[1].code = 1
    assert app._proc.poll() is None and not procs[0].terminated
