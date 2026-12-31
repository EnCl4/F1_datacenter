"""Feature 012, T6 -- the recorder window, its question and the summary with drives of Assetto
Corsa. Spec 009 holds for them as for F1 23 (R2.6), and spec 008 for the summary (R5.9).

The first tests work on recordings of made-up drives (``tests.ac_recording``). The last ones
run the real window with the real recorder on the stand-in game, and the real ``rdc window``.
The window is made invisible, and no port is a port of the real app.
"""

# ruff: noqa: F811 -- pytest passes the imported fixtures by their names

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.capture.status import GAME_ASSETTO_CORSA, STATE_RECORDING, read_status
from rdc.config import Paths
from rdc.ingest import recorded
from rdc.ingest.compress import compress_log
from rdc.ingest.pipeline import run_ingest
from rdc.launcher import app as launcher_app
from rdc.launcher.marks import ARRIVES_PER_S
from rdc.launcher.question import drive_facts, drive_name
from rdc.store import catalog, layout
from rdc.store.delete import DeleteError, delete_session, delete_window_drives
from rdc.store.notes import read_notes
from rdc.store.waiting import count_waiting, read_waiting
from rdc.store.window import STATE_CHOOSING, write_window
from tests.ac_game import GameProcess
from tests.ac_recorder import RecorderProcess
from tests.ac_recording import START, AcRecording
from tests.integration.test_after_drive import library  # noqa: F401 -- a fixture
from tests.integration.test_record_button import display, make_app  # noqa: F401
from tests.unit.test_processing import fake, spawned, stays, until  # noqa: F401

UID, OTHER = "7001", "7002"
SINCE = START.timestamp()
LISTED = SINCE + 3600
GAMES = f"ac_window_{os.getpid()}"


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path / "data")
    paths.ensure()
    return paths


def a_drive(paths: Paths, uid: str = UID, *, session: int = 0, laps: int = 2) -> AcRecording:
    """The first lap leaves the pits, so it doesn't count; the others do."""
    with AcRecording(paths, uid=uid, pit_lane_ms=2000, shows={"session": session}) as recording:
        for _ in range(laps):
            recording.drive_lap()
        recording.drive(2)
    return recording


def delete(paths: Paths, *uids: str) -> dict[str, dict]:
    lines: list[dict] = []
    delete_window_drives(paths, SINCE, uids, lines.append, listed=LISTED)
    return {line["session_uid"]: line for line in lines if "session_uid" in line}


def left(paths: Paths, uid: str = UID) -> list[Path]:
    """Everything of a drive on the disk, hidden or not."""
    folders = (paths.raw_dir, paths.sessions_dir)
    return [p for folder in folders for p in folder.rglob("*") if uid in p.as_posix()]


def waiting(paths: Paths) -> list[tuple[str, int]]:
    return [(row["session_type_name"], row["drives"]) for row in count_waiting(paths)]


# ---------------------------------------------------------------- the question and deleting


def test_how_the_question_shows_a_drive(paths: Paths) -> None:
    a_drive(paths, session=2)
    drive = recorded.drives_since(paths, SINCE)[0].to_dict()
    assert drive_name(drive) == "Assetto Corsa, Test circuit, Race"
    assert drive_facts(drive).split("   ·   ")[1:] == ["1 min", "last lap 3"]


@pytest.mark.parametrize("state", ["new", "processed", "compressed"])
def test_exactly_the_chosen_drive_goes_and_leaves_a_note(paths: Paths, state: str) -> None:
    a_drive(paths, UID)
    a_drive(paths, OTHER)
    if state != "new":
        run_ingest(paths, compress_logs=state == "compressed")
    listed = {drive.session_uid: drive for drive in recorded.drives_since(paths, SINCE)}
    assert delete(paths, UID) == {UID: {"session_uid": UID, "deleted": True}}
    assert left(paths) == [] and left(paths, OTHER) != []
    [note] = read_notes(paths)
    assert (note.session_uid, note.track_name, note.session_type_name) == (
        UID,
        "Test circuit",
        "Practice",
    )
    assert (note.full_laps, note.track_id) == (2, listed[UID].track_id)
    assert note.duration_s == pytest.approx(listed[UID].duration_s, abs=0.05)


@pytest.mark.parametrize("when", ["not processed", "processed", "processed and compressed"])
def test_a_waiting_drive_is_listed_deleted_and_no_longer_counted(paths: Paths, when) -> None:
    """R2.8: it has no page, so the question is where an unwanted one goes."""
    a_drive(paths, UID, session=2)
    a_drive(paths, OTHER, session=2)
    if when != "not processed":
        run_ingest(paths, compress_logs=when != "processed")
        assert waiting(paths) == [("Race", 2)]
    listed = recorded.drives_since(paths, SINCE)
    assert [(d.session_uid, d.session_type_name, d.full_laps) for d in listed] == [
        (UID, "Race", 2),
        (OTHER, "Race", 2),
    ]
    assert delete(paths, UID)[UID]["deleted"]
    assert left(paths) == []
    [note] = read_notes(paths)
    assert (note.session_type, note.session_type_name, note.full_laps) == (2, "Race", 2)
    if when != "not processed":
        assert set(read_waiting(paths)) == {UID, OTHER}  # the list is only made by ingest
        assert waiting(paths) == [("Race", 1)]


def test_a_drive_without_a_full_lap_leaves_no_note(paths: Paths) -> None:
    a_drive(paths, laps=0)
    assert delete(paths, UID)[UID]["deleted"]
    assert left(paths) == [] and read_notes(paths) == []


def test_a_drive_of_the_library_leaves_the_same_note(tmp_path: Path) -> None:
    found = []
    for way in ("window", "page"):
        paths = Paths(tmp_path / way)
        paths.ensure()
        a_drive(paths)
        run_ingest(paths, compress_logs=False)
        if way == "window":
            assert delete(paths, UID)[UID]["deleted"]
        else:
            with pytest.raises(DeleteError, match="does not match"):
                delete_session(paths, UID, "Interlagos")
            delete_session(paths, UID, "test circuit")
        assert left(paths) == []
        found.append(read_notes(paths))
    assert found[0] == found[1] and len(found[0]) == 1


def test_a_drive_that_is_kept_permanently(paths: Paths) -> None:
    a_drive(paths)
    catalog.set_starred(paths, UID, True)
    assert recorded.drives_since(paths, SINCE)[0].locked == "starred"
    assert delete(paths, UID)[UID]["deleted"] is False
    assert len(left(paths)) == 1 and read_notes(paths) == []


def test_a_drive_with_a_part_from_an_earlier_window(paths: Paths) -> None:
    with AcRecording(paths) as recording:
        recording.drive_lap()
        recording.restart_recorder(away_s=30)
        recording.drive_lap()
    later = SINCE + 20  # this window opened between the two recordings
    run_ingest(paths, compress_logs=False)
    [drive] = recorded.drives_since(paths, later)
    assert drive.locked == "earlier_part"
    assert [p.name for p in drive.recordings] == [recording.logs[1].name]


def test_the_library_leaves_the_drives_alone_while_the_driver_chooses(paths: Paths) -> None:
    a_drive(paths, UID)
    a_drive(paths, OTHER, session=2)
    write_window(paths, SINCE, [])
    paths.status_path.write_text(
        json.dumps({"state": STATE_CHOOSING, "updated_at": time.time()}), encoding="utf-8"
    )
    assert run_ingest(paths) == 0
    assert list(layout.readable_session_dirs(paths)) == [] and read_waiting(paths) == {}


def test_an_unwanted_drive_is_not_processed(paths: Paths) -> None:
    a_drive(paths, UID)
    a_drive(paths, OTHER)
    write_window(paths, SINCE, [UID])
    paths.status_path.write_text(
        json.dumps({"state": "listening", "updated_at": time.time()}), encoding="utf-8"
    )
    compress_log(layout.raw_logs(paths)[1])
    assert run_ingest(paths) == 0
    assert list(layout.readable_session_dirs(paths)) == [OTHER]


# ---------------------------------------------------------------- the summary (R5.9)


@pytest.mark.parametrize("laps, opened", [(2, [UID]), (1, [])], ids=["a lap counts", "none does"])
def test_the_summary_opens_for_a_drive_with_a_lap_that_counts(
    paths: Paths, library, laps: int, opened: list[str]
) -> None:
    a_drive(paths, laps=laps)
    run_ingest(paths)
    it = library(after_drive=SINCE)
    until(lambda: it.opened or it.nothing)
    stays(lambda: it.opened == opened and it.nothing == ([] if opened else [True]))


# ---------------------------------------------------------------- the real recorder and window


class Recording:
    """The stand-in recorder, as the window sees the process of its recorder."""

    def __init__(self, recorder: RecorderProcess) -> None:
        self.recorder = recorder
        self.stderr = None
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.recorder.kill()
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode


class Real:
    """A window that polls by itself, and waiting until it shows something."""

    def __init__(self, paths: Paths, monkeypatch) -> None:
        self.libraries: list[tuple] = []
        monkeypatch.setattr(
            launcher_app, "start_library", lambda *args: self.libraries.append(args)
        )
        self.app = make_app(paths)
        self.app.root.attributes("-alpha", 0.0)
        self.app.poll()

    def until(self, condition, seconds: float = 20.0) -> float:
        began = time.monotonic()
        while not condition():
            assert time.monotonic() - began < seconds, self.shown()
            self.app.root.update()
            time.sleep(0.01)
        return time.monotonic() - began

    def shown(self) -> tuple[str, str, str]:
        labels = (self.app.state_label, self.app.detail_label, self.app.warning_label)
        return tuple(label.cget("text") for label in labels)


@pytest.fixture
def names(tmp_path: Path) -> Path:
    """The game's folder, with the circuit's name as the game keeps it."""
    ui = tmp_path / "game" / "content" / "tracks" / "rdc_test_circuit" / "ui"
    ui.mkdir(parents=True)
    (ui / "ui_track.json").write_text('{"name": "Test circuit"}', encoding="utf-8")
    return tmp_path / "game"


@pytest.fixture
def made(display, paths, monkeypatch):
    windows: list[Real] = []

    def made() -> Real:
        windows.append(Real(paths, monkeypatch))
        return windows[-1]

    yield made
    for window in windows:
        try:
            window.app._end_child()
            window.app.root.after_cancel(window.app._poll_id)
            window.app.root.destroy()
        except Exception:  # it has closed itself
            pass
        window.app = None


def test_a_drive_from_the_game_to_the_question(paths: Paths, names: Path, made) -> None:
    """R1.2, R2.6 and the button, with the rates of the real recorder."""
    prefix = f"{GAMES}_a"
    with GameProcess(prefix) as game:
        game.do("menu")
        window = made()  # first: a recorder that started before it is another window's
        with RecorderProcess(paths.data_dir, prefix, game.pid, folder=names) as recorder:
            window.app._proc = Recording(recorder)
            window.until(lambda: window.shown()[0] == "Listening")

            game.do("resume")  # the drive begins
            wanted = "Assetto Corsa, Test circuit, lap 1"
            took = window.until(lambda: window.shown()[1] == wanted)
            print(f"the window showed the drive after {took:.2f} s")
            assert took <= 5 and window.shown()[0] == "Recording"
            assert window.shown()[2] == ""  # not late: it began while the recorder watched

            uid = read_status(paths.status_path)["session"]["uid"]
            window.until(lambda: window.app.marks.mark(uid) is True)
            per_second = rate(window, paths, 3.0)
            print(f"driving: {per_second:.1f} per second")
            assert per_second > ARRIVES_PER_S[GAME_ASSETTO_CORSA]

            game.do("pause")
            window.until(lambda: not window.app.marks.arrives(time.monotonic()))
            per_second = rate(window, paths, 3.0)
            print(f"in a pause: {per_second:.1f} per second")
            assert per_second < 3
            window.app.toggle.invoke()  # only the position changes
            assert window.app.marks.mark(uid) is True
            assert window.app.saving_label.cget("text") == (
                "This drive will be saved. If you drive on, it will not be saved"
            )
            game.do("resume")
            window.until(lambda: window.app.marks.mark(uid) is False)
            assert window.shown()[0] == "Not saving"

            window.app.root.tk.call(window.app.root.protocol("WM_DELETE_WINDOW"))
            window.until(lambda: window.app._phase == launcher_app.ASKING)
            assert window.app._screen.to_delete() == [uid]
            [drive] = window.app._drives
            assert (drive["track_name"], drive["session_type_name"]) == (
                "Test circuit",
                "Practice",
            )
            window.app._screen.confirm.invoke()
            window.until(lambda: window.app._phase == launcher_app.CLOSED)
    assert left(paths, uid) == []


def rate(window: Real, paths: Paths, seconds: float) -> float:
    """Packets per second, from two statuses."""

    def status() -> dict:
        return read_status(paths.status_path)

    time.sleep(0.6)
    first = status()
    until_then = time.monotonic() + seconds
    while time.monotonic() < until_then:
        window.app.root.update()
        time.sleep(0.01)
    last = status()
    assert first["state"] == last["state"] == STATE_RECORDING
    return (last["packets"] - first["packets"]) / (last["updated_at"] - first["updated_at"])


@pytest.mark.parametrize("name", ["late", "unknown"])
def test_what_the_window_warns_of(paths: Paths, names: Path, made, name: str) -> None:
    """R1.4: started in the middle of a drive. R1.11: a version that isn't known."""
    prefix = f"{GAMES}_{name}"
    with GameProcess(prefix) as game:
        if name == "late":
            game.set(completed_laps=3)
        else:
            game.set(sm_version="1.8")
        window = made()
        with RecorderProcess(paths.data_dir, prefix, game.pid, folder=names) as recorder:
            window.app._proc = Recording(recorder)
            window.until(lambda: window.shown()[0] == "Recording" and window.shown()[2] != "")
            _title, detail, warning = window.shown()
            if name == "late":
                assert detail == "Assetto Corsa, Test circuit, lap 4"
                assert warning == (
                    "⚠  Recording started mid-session.\n"
                    "The earlier part of this session was not captured."
                )
            else:
                # Not even the place of the name is certain then, so it's the game's own.
                assert detail.startswith("Assetto Corsa, rdc_test_circuit, lap ")
                assert warning == (
                    "⚠  this version of Assetto Corsa isn't known (shared memory 1.8): "
                    "the drive is saved, but can't be shown yet"
                )
