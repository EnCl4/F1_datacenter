"""Feature 009 -- the button of the recorder window and the question when it is closed
(design 5.1 to 5.3).

The window is the real tkinter one, made invisible. The recorder is a stand-in process whose
statuses the test writes, and ``rdc window`` a stand-in script that follows design 4.2 and
4.3. Skipped without a display.
"""

from __future__ import annotations

import gc
import json
import math
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

import pytest

from rdc.capture.status import (
    STATE_LISTENING,
    STATE_RECORDING,
    STATE_STOPPED,
    read_status,
)
from rdc.config import Paths
from rdc.launcher import app as launcher_app
from rdc.launcher import question as question_module
from rdc.launcher.question import AMBER, GREEN, confirm_text
from rdc.store.window import STATE_CHOOSING

A, B = "1111", "2222"
INTERLAGOS, MONZA, RACE, QUALIFYING = 16, 11, 10, 5

STAND_IN = """
import json, os, sys, time
from pathlib import Path

plan = json.loads(Path(os.environ["STANDIN_PLAN"]).read_text(encoding="utf-8"))
args = sys.argv[1:]
with open(plan["log"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")

def say(line):
    print(json.dumps(line), flush=True)

if args[1] == "list":
    if plan.get("list_hangs"):
        time.sleep(60)
    if plan.get("list_code"):
        sys.exit(plan["list_code"])
    print(plan.get("list_text") or json.dumps({"drives": plan["drives"]}))
else:
    uids = args[args.index("--listed") + 2 : args.index("--data-dir")]
    if plan.get("waits"):
        say({"waiting": "ingest"})
        while not Path(plan["go"]).exists():
            time.sleep(0.02)
    say({"working": True})
    if plan.get("works"):
        Path(plan["works"]).touch()
    if plan.get("delete_hangs"):
        time.sleep(60)
    gone = []
    for uid in uids:
        result = plan.get("results", {}).get(uid, {"deleted": True})
        if result is None:
            print("error: it broke", file=sys.stderr)
            sys.exit(1)
        if result["deleted"]:
            gone.append(uid)
            Path(plan["deleted"]).write_text(" ".join(gone), encoding="utf-8")
        say({"session_uid": uid, **result})
"""


def a_drive(uid: str, name: str = "Interlagos", kind: str = "Race", **more) -> dict:
    return {
        "session_uid": uid,
        "started_at": "2026-10-24T14:19:04Z",
        "track_id": INTERLAGOS,
        "track_name": name,
        "session_type": RACE,
        "session_type_name": kind,
        "duration_s": 5959.1,
        "full_laps": 71,
        "last_lap": 71,
        "bytes": 2_200_000_000,
        "locked": None,
        **more,
    }


class Recorder:
    """The recorder process, as ``Popen`` shows it."""

    def __init__(self, ends: bool = True) -> None:
        self.ends, self.code, self.returncode = ends, None, None
        self.stderr = None

    def poll(self):
        return self.code

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass

    def wait(self, timeout=None):
        if not self.ends:
            raise subprocess.TimeoutExpired("record", timeout)
        self.code = self.returncode = 1
        return 1


class PageProcess:
    """What "Live page" started, as ``Popen`` shows it: running until ``code`` is set."""

    code: int | None = None

    def poll(self):
        return self.code


def make_app(paths: Paths) -> launcher_app.LauncherApp:
    """Now and then Tk can't read one of its own scripts while it starts, so try again."""
    for _ in range(3):
        try:
            return launcher_app.LauncherApp(paths, 20777)
        except tk.TclError:
            time.sleep(0.2)
    return launcher_app.LauncherApp(paths, 20777)


class Window:
    """The recorder window, its stand-ins, and what they were asked."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.tmp = tmp_path
        self.paths = Paths(tmp_path / "data")
        self.paths.ensure()
        self.libraries: list[tuple] = []
        #: The processes that "Live page" started (feature 010). None of them is real.
        self.pages: list[PageProcess] = []
        self.page_data_dirs: list[Path] = []
        self.children: list[launcher_app.Child] = []
        self.plan: dict = {
            "drives": [],
            "log": str(tmp_path / "calls.log"),
            "go": str(tmp_path / "go"),
            "deleted": str(tmp_path / "deleted.txt"),
        }
        script = tmp_path / "standin" / "window_command.py"
        script.parent.mkdir()
        script.write_text(STAND_IN, encoding="utf-8")
        monkeypatch.setenv("STANDIN_PLAN", str(tmp_path / "plan.json"))
        monkeypatch.setattr(
            launcher_app,
            "window_command",
            lambda data_dir, *args: [
                sys.executable, str(script), "window", *args, "--data-dir", str(data_dir)
            ],
        )  # fmt: skip
        monkeypatch.setattr(
            launcher_app, "start_library", lambda *args: self.libraries.append(args)
        )

        def start_live_page(data_dir: Path) -> PageProcess:
            self.page_data_dirs.append(data_dir)
            self.pages.append(PageProcess())
            return self.pages[-1]

        monkeypatch.setattr(launcher_app, "start_live_page", start_live_page)
        child = launcher_app.Child

        def kept_child(command):
            self.children.append(child(command))
            return self.children[-1]

        monkeypatch.setattr(launcher_app, "Child", kept_child)
        self.open()

    def open(self) -> None:
        self.app = make_app(self.paths)
        self.root = self.app.root
        self.root.attributes("-alpha", 0.0)  # real and usable, but never seen
        self.app._proc = self.recorder = Recorder()
        self.since = self.app._opened_at + 0.01
        self.at, self.packets, self.recorded = time.time(), 0, 0
        self.uids: list[str] = []
        self.update()

    @property
    def alive(self) -> bool:
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False

    def update(self) -> None:
        if self.alive:
            self.root.update()

    def until(self, condition, seconds: float = 10.0) -> None:
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, "it didn't happen"
            self.update()
            time.sleep(0.01)

    def stays(self, condition, seconds: float = 0.4) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            assert condition()
            self.update()
            time.sleep(0.01)

    # ------------------------------------------------------------- the recorder

    def status(self, uid: str | None, per_second: float, *, lap: int = 12, **more) -> None:
        """What the recorder writes half a second after the last time, seen by one poll."""
        self.at += 0.5
        self.packets += round(per_second * 0.5)
        if uid and uid not in self.uids:
            self.uids.append(uid)
        session = None
        if uid:
            session = {"uid": uid, "track_id": INTERLAGOS, "session_type": RACE,
                       "current_lap": lap, "started_late": False}  # fmt: skip
        status = {
            "state": STATE_RECORDING if uid else STATE_LISTENING,
            "since": self.since,
            "updated_at": self.at,
            "packets": self.packets,
            "sessions_recorded": len(self.uids),
            "session": session,
            **more,
        }
        self.paths.status_path.write_text(json.dumps(status), encoding="utf-8")
        self.poll()

    def poll(self) -> None:
        if self.app._poll_id is not None:
            self.root.after_cancel(self.app._poll_id)
        self.app.poll()
        self.root.after_cancel(self.app._poll_id)  # the test says when the next one is
        self.update()

    def drive(self, uid: str) -> None:
        self.status(uid, 350)
        self.status(uid, 350)

    def press(self) -> None:
        self.app.toggle.invoke()
        self.update()

    def one_saved_one_not(self) -> None:
        """A saved, then turned off in the menus, and B."""
        self.drive(A)
        self.status(A, 10)
        self.press()
        self.drive(B)

    # ------------------------------------------------------------- what it shows

    @property
    def title(self) -> str:
        return self.app.state_label.cget("text")

    @property
    def line(self) -> str:
        return self.app.saving_label.cget("text")

    def texts(self) -> list[str]:
        """Every text on the closing screen."""
        found: list[str] = []

        def look(widget) -> None:
            if isinstance(widget, tk.Label | tk.Button | tk.Radiobutton) and widget.cget("text"):
                found.append(widget.cget("text"))
            for child in widget.winfo_children():
                look(child)

        look(self.app._screen)
        return found

    def window_json(self) -> dict | None:
        path = self.paths.data_dir / "window.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def state(self) -> str:
        return read_status(self.paths.status_path)["state"]

    # ------------------------------------------------------------- closing

    def close(self) -> None:
        """The X."""
        self.root.tk.call(self.root.protocol("WM_DELETE_WINDOW"))
        self.update()

    def write_plan(self) -> None:
        (self.tmp / "plan.json").write_text(json.dumps(self.plan), encoding="utf-8")

    def ask(self, *drives: dict):
        """Close and wait for the question."""
        self.plan["drives"] = list(drives)
        self.write_plan()
        self.close()
        self.until(lambda: self.app._phase == launcher_app.ASKING)
        self.app._quiet_until = 0.0
        return self.app._screen

    def two_drives(self, **plan):
        """A saved and B unwanted, and the question."""
        self.plan.update(plan)
        self.one_saved_one_not()
        return self.ask(a_drive(A), a_drive(B, "Monza", "Qualifying"))

    def key(self, widget: tk.Widget, key: str) -> None:
        widget.focus_force()
        self.update()
        widget.event_generate(key)
        self.update()

    def calls(self) -> list[list[str]]:
        log = Path(self.plan["log"])
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def deleted(self) -> list[str]:
        path = Path(self.plan["deleted"])
        return path.read_text(encoding="utf-8").split() if path.exists() else []

    def closed_keeping_everything(self) -> None:
        self.until(lambda: not self.alive)
        assert self.deleted() == []
        assert self.state() == STATE_STOPPED
        assert self.window_json() is None
        assert self.libraries == [(self.paths.data_dir, self.since)]
        for child in self.children:
            assert child.proc.poll() is not None, "a command was left running"


@pytest.fixture(scope="session")
def display() -> None:
    for attempt in range(3):
        try:
            tk.Tk().destroy()
            return
        except tk.TclError:
            if attempt == 2:
                pytest.skip("no display")
            time.sleep(0.2)


@pytest.fixture
def window(display, tmp_path, monkeypatch):
    window = Window(tmp_path, monkeypatch)
    yield window
    for child in window.children:
        if child.proc.poll() is None:
            child.proc.kill()
    if window.alive:
        window.root.destroy()
    # Here, in the main thread: Tcl ends the whole run if another thread frees a window.
    window.app = window.root = None
    gc.collect()


def assert_ring(window: Window, widget: tk.Widget) -> None:
    """The frame around ``widget`` shows the focus. The events are made here: Windows only
    sends them to a window that is in front."""
    widget.event_generate("<FocusOut>")
    window.update()
    assert widget.master.cget("bg") == question_module.BG
    widget.event_generate("<FocusIn>")
    window.update()
    assert widget.master.cget("bg") == question_module.FG


# ---------------------------------------------------------------- the button


def test_saving_is_on_when_the_window_opens(window) -> None:
    assert window.app.toggle.cget("text") == "Turn saving off"
    assert window.line == "The next drive will be saved"
    assert window.window_json() == {"opened_at": window.app._opened_at, "unwanted": []}


def test_what_an_earlier_window_left_is_replaced(window) -> None:
    window.root.destroy()
    (window.paths.data_dir / "window.json").write_text(
        '{"opened_at": 1, "unwanted": ["9"]}', encoding="utf-8"
    )
    window.open()
    assert window.window_json()["unwanted"] == []


def test_the_texts_of_design_5_1(window) -> None:
    window.status(None, 0)
    assert (window.title, window.line) == ("Listening", "The next drive will be saved")
    window.press()
    assert (window.title, window.line) == ("Listening", "The next drive will not be saved")
    assert window.app.toggle.cget("text") == "Turn saving on"
    window.press()

    window.drive(A)
    assert window.title == "Recording"
    assert window.app.dot.cget("fg") == GREEN
    assert window.app.detail_label.cget("text") == "Interlagos, Race, lap 12"
    assert window.line == "This drive will be saved"
    assert window.app.toggle.cget("text") == "Turn saving off"

    window.press()
    assert window.title == "Not saving"
    assert window.app.dot.cget("fg") == AMBER
    assert window.app.detail_label.cget("text") == "Interlagos, Race, lap 12"
    assert window.line == ("This drive will not be saved. You choose when you close this window")
    assert window.app.saving_label.cget("fg") == AMBER
    assert window.app.toggle.cget("text") == "Turn saving on"


def test_the_texts_for_assetto_corsa(window, monkeypatch) -> None:
    """Spec 012, R1.2: the game and the circuit, by its short name until the recording says
    the name the game shows. The button works at the 62.5 copies per second of that game."""
    names: dict[str, str | None] = {A: None, B: None}
    looked: list[str] = []
    monkeypatch.setattr(
        launcher_app.recorded,
        "circuit_name",
        lambda _paths, uid: looked.append(uid) or names[uid],
    )

    def status(uid: str, circuit: str, per_second: float = 62.5) -> str:
        session = {"uid": uid, "track_id": -1, "session_type": 0, "current_lap": 2,
                   "started_late": False, "game": "assetto_corsa", "circuit": circuit}  # fmt: skip
        window.status(uid, per_second, session=session)
        return window.app.detail_label.cget("text")

    assert status(A, "mugello") == "Assetto Corsa, mugello, lap 2"
    names[A] = "Mugello"
    assert status(A, "mugello") == "Assetto Corsa, Mugello, lap 2"
    seen = len(looked)
    assert status(A, "mugello") == "Assetto Corsa, Mugello, lap 2" and len(looked) == seen
    assert status(B, "ks_nurburgring/gp") == "Assetto Corsa, ks_nurburgring/gp, lap 2"

    assert (window.title, window.line) == ("Recording", "This drive will be saved")
    window.press()
    assert window.title == "Not saving" and window.window_json()["unwanted"] == [B]
    window.status(None, 0)
    assert window.line == "The next drive will not be saved"
    status(A, "mugello")
    status(A, "mugello")
    assert window.window_json()["unwanted"] == [A, B]


def test_the_text_changes_at_once_and_the_button_stays_in_place(window) -> None:
    window.drive(A)
    for _ in range(2):
        window.root.update_idletasks()
        before, line = window.app.toggle.winfo_rooty(), window.line
        start = time.perf_counter()
        window.app.toggle.invoke()
        window.root.update()
        took = time.perf_counter() - start
        assert window.line != line and took < 0.5  # R1.2
        assert window.app.toggle.winfo_rooty() == before


def test_off_in_a_pause_says_both_cases(window) -> None:
    window.drive(A)
    window.status(A, 0)
    window.press()
    assert window.title == "Not saving"
    assert window.line == "This drive will be saved. If you drive on, it will not be saved"
    assert window.window_json()["unwanted"] == []
    window.status(A, 350)
    assert window.line.startswith("This drive will not be saved. You choose")
    assert window.window_json()["unwanted"] == [A]


def test_window_json_follows_the_marks(window) -> None:
    window.press()
    window.drive(A)
    window.drive(B)
    assert window.window_json()["unwanted"] == [A, B]
    window.press()
    assert window.window_json()["unwanted"] == [A]


def test_the_recorder_of_another_window_is_not_marked(window) -> None:
    window.since = window.app._opened_at - 100
    window.press()
    window.drive(A)
    assert window.app.marks.unwanted == frozenset()


def test_the_position_stays_when_the_recorder_is_started_again(window, monkeypatch) -> None:
    window.press()
    window.drive(A)
    monkeypatch.setattr(window.app, "start_recorder", lambda: None)
    window.app._last_restart = 0.0
    window.recorder.code = window.recorder.returncode = 1
    window.poll()
    assert window.title == "Restarting…"
    assert not window.app.toggle.master.winfo_ismapped()  # hidden while it doesn't run

    window.app._proc = Recorder()
    window.since += 1
    window.packets = 0
    window.drive(B)
    assert window.app.toggle.winfo_ismapped()
    assert window.app.toggle.cget("text") == "Turn saving on"
    assert window.app.marks.unwanted == {A, B}


def test_a_problem_hides_the_button(window) -> None:
    window.recorder.code = window.recorder.returncode = 3
    window.poll()
    assert window.title == "Not recording"
    assert window.line == ""
    assert not window.app.toggle.master.winfo_ismapped()


def test_the_button_is_reached_with_tab_and_pressed_with_space_or_enter(window) -> None:
    window.status(None, 0)
    assert window.root.tk_focusNext() == window.app.toggle
    window.key(window.app.toggle, "<space>")
    window.until(lambda: not window.app.marks.saving, 2)
    assert_ring(window, window.app.toggle)
    window.key(window.app.toggle, "<Return>")
    assert window.app.marks.saving


def test_a_press_does_not_touch_the_wheel_or_the_recorder(window, monkeypatch) -> None:
    touched: list = []
    for name in ("stop_live", "start_live", "start_recorder"):
        monkeypatch.setattr(window.app, name, lambda: touched.append(1))
    monkeypatch.setattr(launcher_app, "_stop_process", lambda proc: touched.append(1) or True)
    window.drive(A)
    window.press()
    window.press()
    assert touched == []


# ---------------------------------------------------------------- closing, the question


def test_without_a_drive_it_closes_without_a_question(window) -> None:
    window.status(None, 0)
    window.write_plan()
    window.close()
    assert not window.alive
    assert window.calls() == [] and window.libraries == []
    assert window.state() == STATE_STOPPED and window.window_json() is None


def test_the_question_and_deleting(window, monkeypatch) -> None:
    monkeypatch.setattr(launcher_app, "BEAT_MS", 50)
    window.one_saved_one_not()
    window.plan["drives"] = [a_drive(A), a_drive(B, "Monza", "Qualifying", last_lap=8)]
    window.write_plan()

    start = time.monotonic()
    window.app.on_close()
    assert window.state() == STATE_CHOOSING  # at once, before anything else
    assert "Looking at your drives" in window.texts()
    window.until(lambda: window.app._phase == launcher_app.ASKING)
    assert time.monotonic() - start < 2  # R3.1
    first = read_status(window.paths.status_path)["updated_at"]
    window.until(lambda: read_status(window.paths.status_path)["updated_at"] > first, 2)
    assert window.state() == STATE_CHOOSING and window.window_json()["unwanted"] == [B]

    screen = window.app._screen
    texts = window.texts()
    assert "Interlagos, Race" in texts and "Monza, Qualifying" in texts
    assert any("99 min" in t and "last lap 71" in t for t in texts)
    assert any("last lap 8" in t for t in texts)
    assert {uid: var.get() for uid, var in screen.choices.items()} == {A: "keep", B: "delete"}
    assert screen.buttons[B, "delete"].cget("text") == "● Delete"
    assert screen.buttons[B, "keep"].cget("text") == "○ Keep"
    assert screen.confirm.cget("text") == "Delete 1, keep 1"
    assert screen.warning.cget("text") == (
        "Deleting can't be undone. Only a note stays in the Month page."
    )
    assert window.deleted() == []

    screen.confirm.invoke()
    assert "Deleting" in window.texts()
    window.until(lambda: not window.alive)
    since = str(math.floor(window.app._opened_at))
    listed = window.calls()[1][5]
    assert window.app._opened_at < float(listed) < window.app._opened_at + 60
    data = ["--data-dir", str(window.paths.data_dir)]
    assert window.calls() == [
        ["window", "list", "--since", since, *data],
        ["window", "delete", "--since", since, "--listed", listed, B, *data],
    ]
    assert window.deleted() == [B]
    assert window.state() == STATE_STOPPED and window.window_json() is None
    assert window.libraries == [(window.paths.data_dir, window.since)]


def test_each_drive_has_its_own_choice(window) -> None:
    screen = window.two_drives()
    screen.buttons[A, "delete"].invoke()
    assert screen.confirm.cget("text") == "Delete all 2"
    screen.buttons[A, "keep"].invoke()
    screen.buttons[B, "keep"].invoke()
    assert screen.confirm.cget("text") == "Keep all"
    assert screen.warning.cget("text") == ""


def test_keeping_everything_runs_no_command(window) -> None:
    screen = window.two_drives()
    screen.buttons[B, "keep"].invoke()
    screen.confirm.invoke()
    window.closed_keeping_everything()
    assert [call[1] for call in window.calls()] == ["list"]


def test_deleting_every_drive_starts_no_library(window) -> None:
    screen = window.two_drives()
    screen.buttons[A, "delete"].invoke()
    screen.confirm.invoke()
    window.until(lambda: not window.alive)
    assert window.deleted() == [A, B]
    assert window.libraries == []
    assert window.state() == STATE_STOPPED


@pytest.mark.parametrize("how", ["x", "escape"])
def test_closing_the_question_keeps_everything(window, how) -> None:
    screen = window.two_drives()
    if how == "x":
        window.close()
    else:
        window.key(screen.confirm, "<Escape>")
    window.closed_keeping_everything()


def test_nothing_is_deleted_while_the_question_is_open(window) -> None:
    window.two_drives()
    window.stays(lambda: window.app._phase == launcher_app.ASKING, 1.0)
    assert [call[1] for call in window.calls()] == ["list"]


def test_a_double_click_on_x_does_not_answer(window) -> None:
    window.drive(A)
    window.plan["drives"] = [a_drive(A)]
    window.write_plan()
    window.close()
    window.close()
    assert window.alive
    window.until(lambda: window.app._phase == launcher_app.ASKING)
    window.close()
    assert window.alive


def test_enter_keeps_everything_when_all_are_on_keep(window) -> None:
    window.drive(A)
    screen = window.ask(a_drive(A))
    assert screen.confirm.cget("text") == "Keep all"
    assert screen.focus_get() in (screen.confirm, None)  # None: the window isn't in front
    window.key(screen.confirm, "<Return>")
    window.closed_keeping_everything()


def test_enter_alone_does_not_delete(window) -> None:
    screen = window.two_drives()
    first = screen.buttons[A, "keep"]
    first.focus_force()
    window.update()
    assert window.root.focus_get() == first  # where the focus starts with a "Delete"
    for widget in (first, screen.buttons[B, "delete"]):
        window.key(widget, "<Return>")
    assert window.app._phase == launcher_app.ASKING
    assert window.deleted() == []

    window.key(screen.confirm, "<Return>")  # the driver has moved to the button
    window.until(lambda: not window.alive)
    assert window.deleted() == [B]


def test_a_click_on_delete_takes_the_focus_off_the_button(window) -> None:
    window.drive(A)
    screen = window.ask(a_drive(A))
    screen.confirm.focus_force()
    window.update()
    screen.buttons[A, "delete"].invoke()
    window.update()
    assert window.root.focus_get() == screen.buttons[A, "delete"]
    window.root.event_generate("<Return>")  # goes to whatever has the focus
    window.update()
    assert window.app._phase == launcher_app.ASKING
    assert screen.confirm.cget("text") == "Delete 1"


def test_the_choices_work_with_the_keyboard(window) -> None:
    screen = window.two_drives()
    window.key(screen.buttons[B, "keep"], "<space>")
    window.until(lambda: screen.choices[B].get() == "keep", 2)
    order = [screen.buttons[A, "keep"]]
    for _ in range(4):
        order.append(order[-1].tk_focusNext())
    assert order[1:] == [
        screen.buttons[A, "delete"],
        screen.buttons[B, "keep"],
        screen.buttons[B, "delete"],
        screen.confirm,
    ]
    assert_ring(window, screen.buttons[B, "keep"])


def test_a_locked_drive_has_only_keep_and_says_why(window) -> None:
    window.press()
    window.drive(A)
    window.drive(B)
    screen = window.ask(a_drive(A, locked="starred"), a_drive(B, locked="earlier_part"))
    assert (A, "delete") not in screen.buttons and (B, "delete") not in screen.buttons
    assert screen.confirm.cget("text") == "Keep all"
    assert screen.to_delete() == []
    assert "Marked to be kept permanently" in window.texts()
    assert any(t.startswith("Part of it was recorded before") for t in window.texts())


def test_a_drive_that_cannot_be_read_can_still_be_chosen(window) -> None:
    window.drive(A)
    unread = dict.fromkeys(("duration_s", "full_laps", "last_lap", "session_type_name"))
    screen = window.ask(a_drive(A, "Unknown circuit", **unread))
    assert "Unknown circuit" in window.texts()
    assert (A, "delete") in screen.buttons


def test_the_confirm_texts() -> None:
    assert confirm_text(0, 3) == "Keep all"
    assert confirm_text(1, 1) == "Delete 1, keep 1"
    assert confirm_text(2, 0) == "Delete all 2"
    assert confirm_text(1, 0) == "Delete 1"


def test_eight_drives_scroll_with_the_wheel_and_the_keyboard(window) -> None:
    uids = [str(n) for n in range(1, 9)]
    for uid in uids:
        window.drive(uid)
    screen = window.ask(*(a_drive(uid) for uid in uids))
    window.update()
    canvas = screen.list.canvas
    assert screen.list.overflows and screen.list.bar.winfo_ismapped()
    row = screen.buttons["1", "keep"].master.master.master
    assert 5.5 < canvas.winfo_height() / (row.winfo_height() + 2) <= 6.1
    bottom = screen.confirm.winfo_rooty() + screen.confirm.winfo_height()
    assert bottom <= window.root.winfo_rooty() + window.root.winfo_height()

    assert canvas.yview()[0] == 0
    canvas.event_generate("<MouseWheel>", delta=-120)
    window.update()
    assert canvas.yview()[0] > 0
    canvas.event_generate("<MouseWheel>", delta=120)
    window.update()
    assert canvas.yview()[0] == 0
    window.key(screen.confirm, "<Next>")
    assert canvas.yview()[0] > 0

    canvas.yview_moveto(0)
    screen.buttons["8", "keep"].focus_force()  # as Tab gets there
    window.update()
    assert canvas.yview()[1] == 1.0
    screen.buttons["1", "keep"].focus_force()
    window.update()
    assert canvas.yview()[0] == 0


# ---------------------------------------------------------------- closing, deleting


@pytest.mark.parametrize("how", ["button", "x", "escape"])
def test_while_it_waits_for_the_library_everything_can_be_kept(window, how) -> None:
    screen = window.two_drives(waits=True)
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.WAITING)
    assert "Waiting for the library to finish its work." in window.texts()
    assert window.state() == STATE_CHOOSING
    if how == "button":
        window.app._screen.button.invoke()
    elif how == "x":
        window.close()
    else:
        window.key(window.app._screen.button, "<Escape>")
    window.closed_keeping_everything()


def test_it_goes_on_when_the_library_is_done(window) -> None:
    screen = window.two_drives(waits=True)
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.WAITING)
    Path(window.plan["go"]).touch()
    window.until(lambda: not window.alive)
    assert window.deleted() == [B]


def test_once_it_works_nothing_can_be_kept_any_more(window) -> None:
    """The command says so before it changes anything, and long before its first result."""
    screen = window.two_drives(waits=True, delete_hangs=True)
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.WAITING)
    Path(window.plan["go"]).touch()
    window.until(lambda: window.app._phase == launcher_app.DELETING)
    assert "Keep everything" not in window.texts()
    window.close()
    window.key(window.app._screen, "<Escape>")
    window.stays(lambda: window.alive and window.app._phase == launcher_app.DELETING)


def test_a_press_just_before_the_window_hears_that_it_works(window) -> None:
    """Then it is too late, and the window doesn't say that everything was kept."""
    works = window.tmp / "works"
    screen = window.two_drives(waits=True, delete_hangs=True, works=str(works))
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.WAITING)
    Path(window.plan["go"]).touch()
    end = time.monotonic() + 10
    while not works.exists():  # the window isn't updated meanwhile
        assert time.monotonic() < end
        time.sleep(0.01)
    time.sleep(0.1)
    window.app._screen.button.invoke()
    assert window.alive and window.app._phase == launcher_app.DELETING
    window.stays(lambda: window.alive)


def test_what_a_command_did_before_it_was_ended_is_said(window, monkeypatch) -> None:
    """It began after the last look and before it ended."""
    screen = window.two_drives(waits=True)
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.WAITING)
    child = window.app._child
    real = child.end

    def end() -> None:
        real()
        child._lines.put('{"working": true}')

    monkeypatch.setattr(child, "end", end)
    window.app._screen.button.invoke()
    assert window.app._phase == launcher_app.REPORT
    assert any(text.startswith("No answer. Look for this drive") for text in window.texts())
    window.app._screen.button.invoke()
    assert window.libraries == [(window.paths.data_dir, window.since)]


def test_x_while_deleting_does_nothing(window) -> None:
    screen = window.two_drives(delete_hangs=True)
    screen.confirm.invoke()
    window.close()
    window.stays(lambda: window.alive and window.app._phase == launcher_app.DELETING)


@pytest.mark.parametrize(
    "result, reason",
    [
        ({"deleted": False, "reason": "It is open in another program"}, "It is open in"),
        (None, "error: it broke"),
        ({"deleted": True, "reason": "a file stays hidden"}, "Deleted, but: a file stays"),
    ],
    ids=["refused", "the command broke", "left behind"],
)
def test_a_drive_that_could_not_be_deleted_is_named(window, result, reason) -> None:
    screen = window.two_drives(results={B: result})
    screen.confirm.invoke()
    window.until(lambda: window.app._phase == launcher_app.REPORT)
    texts = window.texts()
    assert any(t.startswith("Monza, Qualifying, ") for t in texts)
    assert any(t.startswith(reason) for t in texts)
    assert not any(t.startswith("Interlagos") for t in texts)
    assert window.libraries == []  # first the driver reads it
    window.key(window.app._screen.button, "<Return>")  # "Close"
    window.until(lambda: not window.alive)
    assert window.state() == STATE_STOPPED and window.window_json() is None
    assert window.libraries == [(window.paths.data_dir, window.since)]


# ---------------------------------------------------------------- every doubt keeps


@pytest.mark.parametrize(
    "plan",
    [{"list_code": 1}, {"list_text": "not json"}, {"list_text": '{"other": 1}'},
     {"list_text": '{"drives": [{"track_name": "x"}]}'}, {"list_hangs": True}],
    ids=["failed", "garbled", "no drives key", "no session", "no answer"],
)  # fmt: skip
def test_drives_that_cannot_be_listed_are_all_kept(window, monkeypatch, plan) -> None:
    monkeypatch.setattr(launcher_app, "LIST_WAIT_S", 1.0)
    window.plan.update(plan)
    window.drive(A)
    window.write_plan()
    window.close()
    window.closed_keeping_everything()


def test_no_drive_listed_starts_no_library(window) -> None:
    window.drive(A)  # only small recordings, as the game's menus leave
    window.write_plan()
    window.close()
    window.until(lambda: not window.alive)
    assert window.libraries == []
    assert window.state() == STATE_STOPPED and window.window_json() is None


def fail(*_args, **_kwargs):
    raise RuntimeError("a mistake in the window")


@pytest.mark.parametrize(
    "where",
    ["Child", "Question", "Notice", "write_status", "drive_name"],
)
def test_a_mistake_of_the_window_keeps_everything(window, monkeypatch, where) -> None:
    window.one_saved_one_not()
    window.plan["drives"] = [a_drive(A), a_drive(B)]
    window.plan["results"] = {B: {"deleted": False}}
    window.write_plan()
    if where != "drive_name":
        monkeypatch.setattr(launcher_app, where, fail)
    window.close()
    if where == "drive_name":  # after deleting, while the report is put together
        monkeypatch.setattr(launcher_app, where, fail)
        window.until(lambda: window.app._phase == launcher_app.ASKING)
        window.app._screen.confirm.invoke()
    window.closed_keeping_everything()


def test_a_recorder_that_does_not_end_gives_no_question(window) -> None:
    window.drive(A)
    window.recorder.ends = False
    window.write_plan()
    window.close()
    assert not window.alive
    assert window.calls() == [] and window.libraries == []
    assert window.state() == STATE_RECORDING
    assert window.window_json() is None


def test_a_window_opened_meanwhile_keeps_its_status(window) -> None:
    screen = window.two_drives()
    other = {"state": STATE_RECORDING, "since": time.time() + 1, "updated_at": time.time()}
    window.paths.status_path.write_text(json.dumps(other), encoding="utf-8")
    screen.confirm.invoke()
    window.until(lambda: not window.alive)
    assert window.state() == STATE_RECORDING
    assert window.window_json() is not None


def test_a_second_window_that_never_records_leaves_the_first_ones_alone(window) -> None:
    """The shortcut clicked twice: both open before a recorder has written its status."""
    second = make_app(window.paths)
    second.root.attributes("-alpha", 0.0)
    second._proc = Recorder()
    window.press()
    window.drive(A)
    second.on_close()
    assert window.window_json()["unwanted"] == [A]
    assert window.state() == STATE_RECORDING


# ---------------------------------------------------- what the library reads meanwhile


def test_choosing_carries_the_earliest_start_of_the_windows_recorders(window) -> None:
    """Without it, a library that is opened during the question never opens the summary."""
    first = window.since
    window.drive(A)
    window.since += 5  # the recorder was started again
    window.packets = 0
    window.drive(B)
    window.ask(a_drive(A), a_drive(B))
    status = read_status(window.paths.status_path)
    assert (status["state"], status["since"]) == (STATE_CHOOSING, first)


def test_a_mark_is_in_window_json_at_once_while_the_drive_goes_on(window) -> None:
    window.drive(A)
    window.press()  # no further status: A is still being driven
    assert window.window_json()["unwanted"] == [A]
    window.press()
    assert window.window_json()["unwanted"] == []


def test_a_window_json_that_was_not_written_is_written_again(window, monkeypatch) -> None:
    """The write only logs when it fails."""
    real = launcher_app.write_window
    monkeypatch.setattr(launcher_app, "write_window", lambda *args: None)
    window.drive(A)
    window.press()
    assert window.window_json()["unwanted"] == []
    monkeypatch.setattr(launcher_app, "write_window", real)
    window.status(A, 350)
    assert window.window_json()["unwanted"] == [A]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows refuses to replace an open file")
def test_stopped_is_written_although_a_reader_has_the_status_open(window) -> None:
    screen = window.two_drives()
    reader = window.paths.status_path.open("rb")
    release = threading.Timer(0.2, reader.close)
    release.start()
    try:
        screen.buttons[B, "keep"].invoke()
        screen.confirm.invoke()
    finally:
        release.join()
    assert json.loads(window.paths.status_path.read_text())["state"] == STATE_STOPPED
    assert window.libraries == [(window.paths.data_dir, window.since)]


def test_a_status_that_cannot_be_written_does_not_hold_the_window(window, monkeypatch) -> None:
    screen = window.two_drives()
    tried: list = []
    monkeypatch.setattr(launcher_app, "clear_status", lambda path: tried.append(path))
    start = time.monotonic()
    screen.confirm.invoke()
    window.until(lambda: not window.alive)
    assert time.monotonic() - start < 5
    assert len(tried) == launcher_app.STOPPED_TRIES
    assert window.libraries == [(window.paths.data_dir, window.since)]


def test_the_order_at_the_end(window, monkeypatch) -> None:
    """Delete, then window.json goes, then "stopped", then the library."""
    screen = window.two_drives()
    order: list = []

    def noting(name: str, step):
        def noted(*args):
            order.append((name, window.deleted()))
            return step(*args)

        return noted

    for name in ("clear_window", "clear_status", "start_library"):
        monkeypatch.setattr(launcher_app, name, noting(name, getattr(launcher_app, name)))
    screen.confirm.invoke()
    window.until(lambda: not window.alive)
    assert order == [("clear_window", [B]), ("clear_status", [B]), ("start_library", [B])]


@pytest.mark.skipif(sys.platform != "win32", reason="how Windows ends a process")
def test_a_command_ends_with_the_window_however_it_ends(tmp_path: Path) -> None:
    """R4.1: a command that waits to delete must not outlive a window that was killed."""
    mark = tmp_path / "deleted"
    wait = f"import time, pathlib; time.sleep(3); pathlib.Path({str(mark)!r}).touch()"
    parent = (
        "import sys, time\n"
        "from rdc.launcher.app import Child\n"
        f"Child([sys.executable, '-c', {wait!r}])\n"
        "print('started', flush=True)\n"
        "time.sleep(60)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", parent],
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        assert proc.stdout.readline().strip() == b"started"
    finally:
        proc.kill()
        proc.wait(10)
        proc.stdout.close()
    time.sleep(4)
    assert not mark.exists()


# ---------------------------------------------------------------- the live page (feature 010)


def page_button_is_on(window: Window) -> bool:
    button = window.app.page_button
    return bool(button.winfo_ismapped()) and str(button.cget("state")) == "normal"


def press_page(window: Window, *, later: bool = True) -> None:
    """``later``: as if the pause after the last press were over."""
    if later:
        window.app._page_quiet_until = 0.0
    window.app.page_button.invoke()
    window.update()


def failure_line(window: Window) -> str:
    label = window.app.page_label
    return label.cget("text") if label.winfo_ismapped() else ""


def test_the_live_page_button_is_there_while_listening_and_recording(window) -> None:
    assert window.app.page_button.cget("text") == "Live page"
    assert not page_button_is_on(window)  # the recorder hasn't said anything yet
    press_page(window)
    assert window.pages == []

    window.status(None, 0)
    assert page_button_is_on(window)
    window.drive(A)
    assert page_button_is_on(window)


def test_the_live_page_button_stands_next_to_the_saving_button(window) -> None:
    window.status(None, 0)
    window.root.update_idletasks()
    saving, page = window.app.toggle, window.app.page_button
    assert page.winfo_rooty() == saving.winfo_rooty()
    assert page.winfo_rootx() >= saving.winfo_rootx() + saving.winfo_width()
    assert page.winfo_rootx() + page.winfo_width() <= (
        window.root.winfo_rootx() + window.root.winfo_width()
    )

    before = (saving.winfo_rootx(), page.winfo_rootx(), window.root.winfo_geometry())
    window.press()
    window.drive(A)
    assert (saving.winfo_rootx(), page.winfo_rootx(), window.root.winfo_geometry()) == before


def test_pressing_it_opens_the_page_and_changes_nothing_else(window, monkeypatch) -> None:
    window.drive(A)
    touched: list[str] = []
    for name in ("start_recorder", "start_live", "stop_live"):
        monkeypatch.setattr(window.app, name, lambda name=name: touched.append(name))
    before = (window.title, window.line, window.window_json(), window.state())

    press_page(window)

    assert window.page_data_dirs == [window.paths.data_dir]
    assert (window.title, window.line, window.window_json(), window.state()) == before
    assert touched == [] and failure_line(window) == ""


def test_the_live_page_button_works_with_the_keyboard_and_only_with_its_focus(window) -> None:
    window.status(None, 0)
    window.root.event_generate("<Return>")
    window.root.event_generate("<space>")
    window.update()
    assert window.pages == []  # no button is the default one

    assert window.app.toggle.tk_focusNext() == window.app.page_button
    assert_ring(window, window.app.page_button)
    window.key(window.app.page_button, "<space>")
    window.until(lambda: len(window.pages) == 1, 2)
    window.app._page_quiet_until = 0.0
    window.key(window.app.page_button, "<Return>")
    assert len(window.pages) == 2
    assert window.app.marks.saving  # neither key reached the saving button


def test_two_quick_presses_start_one_library(window) -> None:
    window.status(None, 0)
    press_page(window)
    press_page(window, later=False)
    assert len(window.pages) == 1
    press_page(window)  # later, the page can be opened again
    assert len(window.pages) == 2


def test_a_start_that_fails_is_said_in_one_line(window, monkeypatch) -> None:
    window.drive(A)

    def fails(_data_dir):
        raise OSError("no more memory")

    works = launcher_app.start_live_page
    monkeypatch.setattr(launcher_app, "start_live_page", fails)
    window.root.update_idletasks()
    top = window.app.toggle.winfo_rooty()
    press_page(window)
    assert failure_line(window) == "Couldn't open the live page"
    assert window.title == "Recording" and window.alive
    assert window.app.toggle.winfo_rooty() == top
    window.status(A, 350)
    assert failure_line(window) == "Couldn't open the live page"  # until the next press

    monkeypatch.setattr(launcher_app, "start_live_page", works)
    press_page(window, later=False)  # nothing was started, so nothing to wait for
    assert failure_line(window) == "" and len(window.pages) == 1


@pytest.mark.parametrize("code", [1, 2, 4])
def test_a_process_that_ends_with_an_error_is_said(window, code: int) -> None:
    """For example: another program has the library's port."""
    window.status(None, 0)
    press_page(window)
    window.status(None, 0)
    assert failure_line(window) == ""
    window.pages[0].code = code
    window.status(None, 0)
    assert failure_line(window) == "Couldn't open the live page"


@pytest.mark.parametrize("code", [0, 0xC000013A])
def test_an_ordinary_end_of_it_is_not_a_failure(window, code: int) -> None:
    """0: the library was already running. The other: its console was closed."""
    window.status(None, 0)
    press_page(window)
    window.pages[0].code = code
    window.status(None, 0)
    assert failure_line(window) == ""


def test_no_failure_is_said_while_a_library_runs(window) -> None:
    """A second start gives up after 5 s if the first library is still loading."""
    window.status(None, 0)
    press_page(window)
    press_page(window)
    window.pages[1].code = 1
    window.status(None, 0)
    assert failure_line(window) == ""


def test_closing_leaves_the_live_page_running_and_starts_the_library(window) -> None:
    window.drive(A)
    press_page(window)
    window.press()  # not saved, so there is a question
    window.ask(a_drive(A))
    assert not window.app.page_button.winfo_ismapped()  # not in the question
    window.app._screen.confirm.invoke()
    window.until(lambda: not window.alive)
    assert window.pages[0].code is None


def test_the_command_of_the_live_page(tmp_path: Path, monkeypatch) -> None:
    started: list[tuple] = []
    monkeypatch.setattr(
        launcher_app.subprocess, "Popen", lambda command, **options: started.append((command, options))
    )
    monkeypatch.setattr(launcher_app, "library_start_options", lambda: {"creationflags": 7})

    launcher_app.start_live_page(tmp_path)

    [(command, options)] = started
    assert command[1:] == [
        "-m", "rdc.cli.main", "open", "--page", "live", "--data-dir", str(tmp_path)
    ]
    assert command[0] == launcher_app.library_command(tmp_path, 1.0)[0]
    assert options == {"creationflags": 7}
