"""Feature 007, R2.1 -- the library can be read while a session is being replaced.

The replacing is done by the product code (``pipeline._put_in_place``), so the readers meet
the real renames.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from rdc.analysis import car, compare
from rdc.config import Paths
from rdc.ingest import INGEST_VERSION, pipeline
from rdc.live.reference import make_provider
from rdc.models import GAME_F1_23
from rdc.store import catalog, layout
from rdc.store.delete import delete_session
from tests.conftest import FIXTURE_LOG_NAME, REFERENCE_UID

OTHER_UID = "22222222222222222222"
TRACK = 16
LAP = 2
REPLACE_FOR_SECONDS = 10.0


def set_column(file: Path, column: str, value: str) -> None:
    table = pq.read_table(file)
    index = table.schema.get_field_index(column)
    values = pa.array([value] * table.num_rows, table.schema.field(index).type)
    pq.write_table(table.set_column(index, table.schema.field(index), values), file)


def add_session(ingested: Paths, paths: Paths, uid: str) -> None:
    """A copy of the reference session, under another uid."""
    folder = layout.session_dir(paths, uid)
    shutil.copytree(layout.session_dir(ingested, REFERENCE_UID), folder)
    if uid != REFERENCE_UID:
        for file in folder.iterdir():
            if "session_uid" in pq.read_schema(file).names:
                set_column(file, "session_uid", uid)
        set_column(folder / layout.SESSION_FILE, "recording_id", f"2026-09-05T10-00-00_{uid}")


@pytest.fixture
def one(tmp_path: Path, ingested: Paths) -> Paths:
    """A library with only the reference session, in a folder with an apostrophe."""
    paths = Paths(tmp_path / "Enzo's data")
    paths.ensure()
    add_session(ingested, paths, REFERENCE_UID)
    return paths


@pytest.fixture
def two(one: Paths, ingested: Paths) -> Paths:
    add_session(ingested, one, OTHER_UID)
    return one


def answers(paths: Paths, uid: str = REFERENCE_UID) -> dict[str, Callable[[], object]]:
    return {
        "list_sessions": lambda: sorted(
            catalog.list_sessions(paths)[1], key=lambda s: s["session_uid"]
        ),
        "list_tracks": lambda: catalog.list_tracks(paths),
        "session_count": lambda: catalog.session_count(paths),
        "get_session": lambda: catalog.get_session(paths, uid),
        "get_laps": lambda: catalog.get_laps(paths, uid),
        "get_stints": lambda: catalog.get_stints(paths, uid),
        "get_trace": lambda: catalog.get_trace(paths, uid, LAP),
        "laps_at_track": lambda: sorted(
            compare.laps_at_track(paths, TRACK),
            key=lambda lap: (lap["session_uid"], lap["lap_number"]),
        ),
        "lap_car": lambda: car.lap_car(paths, uid),
        "versions": lambda: catalog.stored_ingest_versions(paths),
        "recording_ids": lambda: catalog.stored_recording_ids(paths),
    }


def ask(paths: Paths) -> dict[str, object]:
    return {name: read() for name, read in answers(paths).items()}


# ---------------------------------------------------------------- while it is replaced


def test_three_readers_while_a_session_is_replaced(two: Paths) -> None:
    reads = answers(two)
    expected = ask(two)
    assert [s["session_uid"] for s in expected["list_sessions"]] == [REFERENCE_UID, OTHER_UID]
    assert {lap["session_uid"] for lap in expected["laps_at_track"]} == {REFERENCE_UID, OTHER_UID}
    assert any(lap["has_trace"] for lap in expected["laps_at_track"])

    done = threading.Event()
    problems: list[str] = []
    rounds = [0, 0, 0]

    def reader(number: int) -> None:
        names = list(reads)
        names = names[number * 3 :] + names[: number * 3]  # not all three on the same one
        while not done.is_set():
            for name in names:
                try:
                    if reads[name]() != expected[name]:
                        problems.append(f"{name}: a different answer")
                except Exception as exc:
                    problems.append(f"{name}: {type(exc).__name__}: {exc}")
            rounds[number] += 1

    new = two.data_dir / "new version"
    shutil.copytree(layout.session_dir(two, REFERENCE_UID), new)
    threads = [threading.Thread(target=reader, args=(n,)) for n in range(3)]
    for thread in threads:
        thread.start()
    replaced = 0
    try:
        end = time.monotonic() + REPLACE_FOR_SECONDS
        while time.monotonic() < end:
            old = layout.old_session_dir(two, REFERENCE_UID)
            if old.exists():  # a reader had a file of it open; recover() does this in the app
                shutil.rmtree(old, ignore_errors=True)
                continue
            shutil.copytree(new, layout.temp_session_dir(two, REFERENCE_UID))
            pipeline._put_in_place(two, REFERENCE_UID)
            replaced += 1
    finally:
        done.set()
        for thread in threads:
            thread.join()

    print(f"{replaced} replacements, {sum(rounds)} rounds of {len(reads)} reads")
    assert problems == []
    assert replaced >= 20
    assert min(rounds) >= 5


def test_a_read_is_repeated_only_when_a_file_disappeared(monkeypatch) -> None:
    monkeypatch.setattr(catalog, "RETRY_AFTER_SECONDS", 0)
    calls = []

    def fail(times: int, error: Exception):
        calls.clear()

        def read() -> str:
            calls.append(1)
            if len(calls) <= times:
                raise error
            return "read"

        return read

    assert catalog.read_retrying(fail(2, FileNotFoundError("gone"))) == "read"
    assert catalog.read_retrying(fail(20, duckdb.IOException("gone"))) == "read"
    assert catalog.read_retrying(fail(2, PermissionError("in use"))) == "read"
    with pytest.raises(FileNotFoundError):
        catalog.read_retrying(fail(99, FileNotFoundError("gone")))
    assert len(calls) == 21
    with pytest.raises(ValueError, match="other"):
        catalog.read_retrying(fail(1, ValueError("other")))
    assert len(calls) == 1


def test_an_old_folder_that_is_being_deleted_is_not_a_session_without_files(two: Paths) -> None:
    """Its files go one by one, so a missing one says nothing about the session."""
    old = layout.old_session_dir(two, REFERENCE_UID)
    old.mkdir()
    with pytest.raises(FileNotFoundError):
        catalog.file_in(two, REFERENCE_UID, old, layout.TRACES_FILE)
    old.rmdir()
    with pytest.raises(FileNotFoundError):
        catalog.file_in(two, REFERENCE_UID, old, layout.TRACES_FILE)
    assert catalog.file_in(two, OTHER_UID, layout.session_dir(two, OTHER_UID), "none") is None


# ---------------------------------------------------------------- only an old version


def test_a_session_that_exists_only_as_old_is_read_the_same(one: Paths) -> None:
    before = ask(one)
    assert before["versions"] == {REFERENCE_UID: (GAME_F1_23, INGEST_VERSION)}
    old = layout.old_session_dir(one, REFERENCE_UID)
    layout.session_dir(one, REFERENCE_UID).rename(old)

    assert catalog.has_data(one)
    assert ask(one) == before
    assert catalog.find_path(one, REFERENCE_UID) == old


def test_a_session_that_exists_only_as_old_is_deleted_for_good(
    one: Paths, fixture_path: Path
) -> None:
    shutil.copy(fixture_path, one.raw_dir / FIXTURE_LOG_NAME)
    layout.session_dir(one, REFERENCE_UID).rename(layout.old_session_dir(one, REFERENCE_UID))

    delete_session(one, REFERENCE_UID, "Interlagos")

    assert list(one.sessions_dir.iterdir()) == []
    assert list(one.raw_dir.iterdir()) == []
    pipeline.run_ingest(one, force=True)
    assert not catalog.has_data(one)
    assert catalog.get_session(one, REFERENCE_UID) is None
    assert catalog.list_sessions(one) == (0, [])


# ---------------------------------------------------------------- folders that aren't read


def test_a_half_written_new_version_is_not_read(two: Paths) -> None:
    before = ask(two)
    for uid in (REFERENCE_UID, "333"):
        temp = layout.temp_session_dir(two, uid)
        shutil.copytree(layout.session_dir(two, OTHER_UID), temp)
        for name in (layout.SESSION_FILE, layout.LAPS_FILE, layout.STINTS_FILE, layout.TRACES_FILE):
            (temp / name).write_bytes(b"half a file")
    deleting = two.sessions_dir / ".deleting-444"
    shutil.copytree(layout.session_dir(two, OTHER_UID), deleting)

    assert ask(two) == before
    assert catalog.get_session(two, "333") is None
    assert catalog.get_laps(two, "333") == []
    assert catalog.get_trace(two, "333", LAP) is None


# ---------------------------------------------------------------- files that aren't there


def test_sessions_without_traces(two: Paths) -> None:
    (layout.session_dir(two, REFERENCE_UID) / layout.TRACES_FILE).unlink()
    assert catalog.get_trace(two, REFERENCE_UID, LAP) is None
    traced = {lap["session_uid"] for lap in compare.laps_at_track(two, TRACK) if lap["has_trace"]}
    assert traced == {OTHER_UID}

    (layout.session_dir(two, OTHER_UID) / layout.TRACES_FILE).unlink()
    laps = compare.laps_at_track(two, TRACK)
    assert len(laps) == 10
    assert not any(lap["has_trace"] for lap in laps)


def test_a_session_without_a_stints_file_has_no_stints(two: Paths) -> None:
    (layout.session_dir(two, REFERENCE_UID) / layout.STINTS_FILE).unlink()
    assert catalog.get_stints(two, REFERENCE_UID) == []
    assert catalog.get_stints(two, OTHER_UID) != []
    assert catalog.session_count(two) == 2


def test_a_car_table_that_is_not_there_says_what_to_do(one: Paths) -> None:
    (layout.session_dir(one, REFERENCE_UID) / layout.LAP_CAR_FILE).unlink()
    with pytest.raises(compare.CompareError) as exc:
        car.lap_car(one, REFERENCE_UID)
    assert exc.value.code == "data_unavailable"


def test_an_empty_library(tmp_path: Path) -> None:
    paths = Paths(tmp_path / "nothing")
    assert not catalog.has_data(paths)
    assert catalog.list_sessions(paths) == (0, [])
    assert catalog.get_session(paths, "1") is None
    assert catalog.get_laps(paths, "1") == catalog.get_stints(paths, "1") == []
    assert compare.laps_at_track(paths, TRACK) == []
    catalog.connect(paths).close()


# ---------------------------------------------------------------- values and users


def test_trace_columns_become_the_same_lists_as_to_pylist() -> None:
    nan = float("nan")
    columns = {
        "whole": pa.array([1, 2, 3], pa.int32()),
        "decimal": pa.array([0.1, 2.5, -0.0], pa.float32()),
        "gap": pa.array([0.1, nan, 3.0], pa.float32()),
        "null": pa.array([0.1, None, nan], pa.float32()),
        "whole null": pa.array([1, None, 3], pa.int32()),
        "text": pa.array(["a", None, "c"]),
        "flag": pa.array([True, False, True]),
    }
    for name, values in columns.items():
        chunked = pa.chunked_array([values[:1], values[1:]])
        expected = [None if v != v else v for v in values.to_pylist()]
        found = catalog.column_to_list(chunked)
        assert found == expected, name
        assert [type(v) for v in found] == [type(v) for v in expected], name


def test_the_live_feed_still_finds_a_past_best(two: Paths, caplog) -> None:
    session = catalog.get_session(two, REFERENCE_UID)
    with caplog.at_level(logging.ERROR):
        best = make_provider(two)(TRACK, session["formula"], session["assists_summary"], "dry", OTHER_UID)
    assert best is not None, caplog.text
    assert best.lap_time_ms == session["best_lap_ms"]
