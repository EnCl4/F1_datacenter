"""When a drive of Assetto Corsa begins, and when it goes on (spec 012: D7, R2.1 to R2.4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from rdc.capture.loss import CopyMeter
from rdc.capture.memory import DriveSplitter, LastDrive, Seen, new_number
from rdc.capture.rawlog import iter_records
from rdc.wire.ac import CopyCodec
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_PAUSE
from rdc.wire.header import AC_COPY, decode_header

RECORDINGS = Path("C:/RDC-test-data/assetto-corsa/recordings")

START = Seen(
    pid=10,
    started=1000,
    session=0,
    car="car",
    circuit="circuit",
    layout="",
    completed_laps=1,
    time_left_ms=-60_000.0,
)


def later(seconds: float, **changes) -> Seen:
    return START._replace(time_left_ms=START.time_left_ms - 1000 * seconds, **changes)


# ---------------------------------------------------------------- the rule of D7


def test_the_first_moment_begins_a_drive_and_driving_goes_on() -> None:
    splitter = DriveSplitter()
    assert splitter.starts_new(START)
    assert not any(splitter.starts_new(later(n * 0.016)) for n in range(1000))
    assert not splitter.starts_new(later(16, completed_laps=2)), "a finished lap"


@pytest.mark.parametrize(
    "change",
    [
        {"pid": 11},
        {"started": 1001},
        {"session": 1},
        {"car": "other"},
        {"circuit": "other"},
        {"layout": "short"},
        {"completed_laps": 0},
        {"time_left_ms": START.time_left_ms + 1001},
    ],
    ids=lambda change: next(iter(change)),
)
def test_each_change_begins_exactly_one_drive(change: dict) -> None:
    splitter = DriveSplitter()
    splitter.starts_new(START)
    changed = START._replace(**change)
    assert splitter.starts_new(changed)
    assert not splitter.starts_new(changed)


def test_the_time_left_may_creep_up_in_a_pause() -> None:
    splitter = DriveSplitter()
    splitter.starts_new(START)
    for _ in range(50):
        assert not splitter.starts_new(later(-0.09))
        assert not splitter.starts_new(START)


# ---------------------------------------------------------------- the recorder starts again


def test_the_drive_goes_on_if_no_more_was_driven_than_time_has_passed() -> None:
    last = LastDrive(5, START, at=100.0)
    assert last.goes_on(later(0), at=130)  # all in a pause
    assert last.goes_on(later(30), at=130)
    assert last.goes_on(later(31.9, completed_laps=2), at=130)
    assert not last.goes_on(later(33), at=130)
    assert not last.goes_on(later(-1.1), at=130), "restarted"
    assert not last.goes_on(later(20, completed_laps=0), at=130)
    for change in ({"pid": 11}, {"started": 0}, {"session": 2}, {"car": "x"}, {"layout": "x"}):
        assert not last.goes_on(later(20, **change), at=130)
    assert not last.goes_on(START._replace(time_left_ms=float("nan")), at=130)


def test_the_state_file_is_read_tolerantly(tmp_path: Path) -> None:
    path = tmp_path / "recorder-ac.json"
    last = LastDrive(new_number(), START, at=1_800_000_000.25)
    path.write_text(last.to_json(), "utf-8")
    assert LastDrive.load(path) == last
    assert LastDrive.load(tmp_path / "none.json") is None
    for broken in ("", "[]", "{}", "5", last.to_json()[:-20], '{"number": "x"}'):
        path.write_text(broken, "utf-8")
        assert LastDrive.load(path) is None
    path.write_text(last._replace(number=0).to_json(), "utf-8")
    assert LastDrive.load(path) is None


def test_numbers_are_positive_with_63_bits_and_all_different() -> None:
    numbers = {new_number() for _ in range(10_000)}
    assert len(numbers) == 10_000
    assert 2**62 <= min(numbers) and max(numbers) < 2**63


# ---------------------------------------------------------------- missing copies (C1)


def test_missing_copies_are_the_numbers_that_are_not_there() -> None:
    meter = CopyMeter()
    assert (meter.frames_lost, meter.loss_pct) == (0, 0.0)
    for number in (0, 1, 2, 2, 2, 3, 5, 6, 10):  # 0: no number; 2, 2: a pause
        meter.observe(number)
    assert (meter.copies, meter.last_number, meter.frames_lost) == (6, 10, 4)
    assert meter.loss_pct == 40.0


def test_a_copy_missing_at_the_start_counts() -> None:
    meter = CopyMeter()
    meter.observe(3)
    assert meter.frames_lost == 2


# ---------------------------------------------------------------- the real test drive


@pytest.fixture(scope="module")
def test_drive() -> list[tuple[float, int, int, Seen]]:
    """Time, recording, status and what decides, of every copy of both recordings."""
    paths = sorted(RECORDINGS.glob("*.f1raw"))
    if not paths:
        pytest.skip("needs the recorded test drive")
    moments, offset = [], 0.0
    for part, path in enumerate(paths):
        for record in iter_records(path):
            if decode_header(record.payload).packet_id != AC_COPY:
                continue
            g = CopyCodec.decode(record.payload).graphics
            seen = START._replace(
                session=g.session,
                completed_laps=g.completed_laps,
                time_left_ms=g.session_time_left,
            )
            moments.append((offset + record.timestamp, part, g.status, seen))
        offset = moments[-1][0] + 0.016  # the second begins where the first ends
    return moments


def test_the_test_drive_is_two_drives(test_drive) -> None:
    splitter = DriveSplitter()
    starts = [i for i, (*_, seen) in enumerate(test_drive) if splitter.starts_new(seen)]
    assert starts == [0, next(i for i, m in enumerate(test_drive) if m[1] == 1)]
    laps = [max(m[3].completed_laps for m in test_drive if m[1] == part) for part in (0, 1)]
    assert laps == [2, 1]
    assert {STATUS_LIVE, STATUS_PAUSE} == {m[2] for m in test_drive}


@pytest.mark.parametrize("closed_s", [5, 13, 60])
def test_the_recorder_closed_at_any_second_of_the_test_drive(test_drive, closed_s) -> None:
    """R2.4: one drive, unless the restart lay in between."""
    checked = {True: 0, False: 0}
    for second in range(1, int(test_drive[-1][0]) - closed_s):
        saved = next(m for m in reversed(test_drive) if m[0] <= second)
        found = next(
            (m for m in test_drive if m[0] >= second + closed_s and m[2] == STATUS_LIVE), None
        )
        if found is None:
            continue
        same = saved[1] == found[1]
        # What was saved can be a second old when the recorder is killed.
        assert LastDrive(5, saved[3], at=saved[0]).goes_on(found[3], at=found[0]) == same, second
        checked[same] += 1
    assert checked[True] > 300 and checked[False] >= closed_s - 2
