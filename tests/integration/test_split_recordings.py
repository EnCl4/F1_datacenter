"""Feature 006 -- a session recorded in several files is one session.

The files are the committed fixture (real bytes) cut in two in the middle of a lap, with the
second file's clock and name moved forward, exactly as a restarted recorder leaves them.
"""

from __future__ import annotations

import hashlib
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from f1dc.capture.rawlog import RawLogWriter, Record
from f1dc.capture.status import STATE_RECORDING, RecorderStatus, SessionStatus, write_status
from f1dc.config import Paths
from f1dc.ingest.compress import compress_log
from f1dc.ingest.pipeline import run_ingest
from f1dc.store import catalog, layout
from f1dc.wire.f1_2023.lap_data import LapDataCodec
from f1dc.wire.header import decode_header
from tests.conftest import FIXTURE_LOG_NAME, REFERENCE_LAPS, REFERENCE_UID

CUT_LAP = 3
STAMP = "%Y-%m-%dT%H-%M-%S"

#: Everything but the session row (its loss differs by design) and provenance.
CONTENT_FILES = (
    layout.LAPS_FILE, layout.STINTS_FILE, layout.TRACES_FILE, layout.LAP_CAR_FILE,
    layout.EXCURSIONS_FILE, layout.FIELD_FILE, layout.FIELD_LAPS_FILE, layout.TIMELINE_FILE,
    layout.EVENTS_FILE, layout.TYRE_SETS_FILE, layout.SETUP_FILE,
)


def new_store(root: Path) -> Paths:
    paths = Paths(root)
    paths.ensure()
    return paths


def write_log(path: Path, records: list[Record], *, minus: float = 0.0) -> Path:
    with RawLogWriter(path, 20777) as log:
        for record in records:
            log.write(record.payload, record.timestamp - minus)
    return path


def cut_index(records: list[Record]) -> int:
    """The first frame past the middle of CUT_LAP, so no frame is split."""
    for index, record in enumerate(records):
        header = decode_header(record.payload)
        if header.session_uid == 0 or header.packet_id != 2:
            continue
        lap = LapDataCodec.decode_car(record.payload, header.player_car_index)
        if lap.current_lap_num == CUT_LAP and lap.lap_distance > 2000:
            return index
    raise AssertionError("the fixture has no such lap")


@pytest.fixture(scope="module")
def pieces(tmp_path_factory, records: list[Record]) -> tuple[Path, Path]:
    folder = tmp_path_factory.mktemp("pieces")
    cut = cut_index(records)
    seconds = int(records[cut].timestamp - records[0].timestamp)
    started = datetime.strptime(FIXTURE_LOG_NAME.split("_")[0], STAMP)
    second_name = f"{(started + timedelta(seconds=seconds)).strftime(STAMP)}_{REFERENCE_UID}.f1raw"
    return (
        write_log(folder / FIXTURE_LOG_NAME, records[:cut]),
        write_log(folder / second_name, records[cut:], minus=seconds),
    )


@pytest.fixture
def split(tmp_path: Path, pieces: tuple[Path, Path]) -> Paths:
    paths = new_store(tmp_path)
    for piece in pieces:
        shutil.copy(piece, paths.raw_dir)
    return paths


def rows(paths: Paths, name: str) -> list[dict]:
    return pq.read_table(layout.session_dir(paths, REFERENCE_UID) / name).to_pylist()


def content(paths: Paths) -> dict[str, str]:
    folder = layout.session_dir(paths, REFERENCE_UID)
    return {n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in CONTENT_FILES}


def test_two_recordings_give_the_same_session_as_one(split: Paths, ingested: Paths) -> None:
    run_ingest(split, compress_logs=False)

    assert catalog.session_count(split) == 1
    laps = {lap["lap_number"]: lap["lap_time_ms"] for lap in catalog.get_laps(split, REFERENCE_UID)}
    assert laps == REFERENCE_LAPS
    assert content(split) == content(ingested)


def test_start_and_end_come_from_the_first_and_last_recording(
    split: Paths, ingested: Paths
) -> None:
    run_ingest(split, compress_logs=False)
    joined = catalog.get_session(split, REFERENCE_UID)
    whole = catalog.get_session(ingested, REFERENCE_UID)

    assert joined["started_at"] == whole["started_at"]
    difference = datetime.fromisoformat(joined["ended_at"]) - datetime.fromisoformat(
        whole["ended_at"]
    )
    # File names have whole seconds.
    assert abs(difference.total_seconds()) < 1
    assert joined["duration_s"] == whole["duration_s"]


def test_loss_is_that_of_the_recordings_and_nothing_between_them(
    tmp_path: Path, split: Paths, pieces: tuple[Path, Path]
) -> None:
    run_ingest(split, compress_logs=False)
    joined = rows(split, layout.RECORDINGS_FILE)

    alone = []
    for index, piece in enumerate(pieces):
        store = new_store(tmp_path / f"alone-{index}")
        shutil.copy(piece, store.raw_dir)
        run_ingest(store, compress_logs=False)
        alone += rows(store, layout.RECORDINGS_FILE)

    for name in ("recording_id", "packets_received", "frames_lost", "loss_pct"):
        assert [row[name] for row in joined] == [row[name] for row in alone], name


def test_a_recording_added_later_joins_without_force(
    split: Paths, pieces: tuple[Path, Path], ingested: Paths
) -> None:
    later = split.raw_dir / pieces[1].name
    later.unlink()
    run_ingest(split, compress_logs=False)
    assert content(split) != content(ingested)

    shutil.copy(pieces[1], later)
    run_ingest(split, compress_logs=False)
    assert content(split) == content(ingested)


def test_a_second_run_rebuilds_nothing(split: Paths) -> None:
    run_ingest(split, compress_logs=False)
    before = rows(split, layout.RECORDINGS_FILE)
    run_ingest(split, compress_logs=False)
    assert rows(split, layout.RECORDINGS_FILE) == before, "ingested_at moved: it was rebuilt"


def test_a_recording_that_adds_nothing_does_not_look_new_forever(split: Paths) -> None:
    write_log(split.raw_dir / f"2026-09-04T13-00-00_{REFERENCE_UID}.f1raw", [])
    run_ingest(split, compress_logs=False)
    before = rows(split, layout.RECORDINGS_FILE)
    assert [row["packets_received"] > 0 for row in before] == [True, True, False]
    run_ingest(split, compress_logs=False)
    assert rows(split, layout.RECORDINGS_FILE) == before


def test_naming_one_recording_uses_all_of_them(split: Paths, ingested: Paths) -> None:
    one = split.raw_dir / FIXTURE_LOG_NAME
    run_ingest(split, explicit=[one], compress_logs=False)
    assert content(split) == content(ingested)


def test_both_copies_of_a_recording_are_read_once_and_kept(
    tmp_path: Path, fixture_path: Path, ingested: Paths
) -> None:
    store = new_store(tmp_path)
    original = store.raw_dir / FIXTURE_LOG_NAME
    shutil.copy(fixture_path, original)
    compressed = compress_log(original, remove_original=False)
    # What an interrupted compression leaves: only the original is sure to be whole.
    compressed.write_bytes(compressed.read_bytes()[:1000])

    run_ingest(store)

    assert content(store) == content(ingested)
    assert len(rows(store, layout.RECORDINGS_FILE)) == 1
    assert original.exists()
    assert compressed.stat().st_size == 1000


def test_every_recording_is_compressed_after_joining(split: Paths, ingested: Paths) -> None:
    run_ingest(split)
    assert [p.name.endswith(".f1raw.zst") for p in layout.raw_logs(split)] == [True, True]
    before = rows(split, layout.RECORDINGS_FILE)
    run_ingest(split)
    assert rows(split, layout.RECORDINGS_FILE) == before
    run_ingest(split, force=True)
    assert content(split) == content(ingested)


def test_one_unreadable_recording_leaves_the_session_as_it_was(
    split: Paths, pieces: tuple[Path, Path]
) -> None:
    run_ingest(split, compress_logs=False)
    before = content(split)
    (split.raw_dir / f"2026-09-04T12-00-00_{REFERENCE_UID}.f1raw").write_bytes(b"not a raw log....")
    run_ingest(split, compress_logs=False)
    assert content(split) == before


def test_the_session_says_how_many_recordings_it_has(split: Paths, ingested: Paths) -> None:
    from fastapi.testclient import TestClient

    from f1dc.api.main import create_app

    run_ingest(split, compress_logs=False)
    for store, parts in ((split, 2), (ingested, 1)):
        body = TestClient(create_app(store)).get(f"/api/sessions/{REFERENCE_UID}").json()
        assert body["recording_parts"] == parts


# ---------------------------------------------------------------- never losing laps


@pytest.mark.parametrize("force", [False, True])
def test_a_missing_recording_never_shrinks_the_session(
    split: Paths, force: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    run_ingest(split, compress_logs=False)
    before = content(split)
    (split.raw_dir / FIXTURE_LOG_NAME).unlink()

    run_ingest(split, force=force, compress_logs=False)

    assert content(split) == before
    assert ("kept" in capsys.readouterr().out) is force


def test_a_new_recording_does_not_replace_missing_ones(
    split: Paths, pieces: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    later = split.raw_dir / pieces[1].name
    later.unlink()
    run_ingest(split, compress_logs=False)
    before = content(split)

    (split.raw_dir / FIXTURE_LOG_NAME).unlink()
    shutil.copy(pieces[1], later)
    capsys.readouterr()
    run_ingest(split)

    assert content(split) == before
    assert FIXTURE_LOG_NAME.removesuffix(".f1raw") in capsys.readouterr().out
    assert later.exists(), "a recording that was not ingested is left alone"


def test_a_recording_named_after_another_session_never_shrinks_this_one(
    split: Paths, pieces: tuple[Path, Path]
) -> None:
    run_ingest(split, compress_logs=False)
    before = content(split)
    stray = split.raw_dir / "2026-09-04T13-00-00_42.f1raw"
    shutil.copy(pieces[1], stray)
    run_ingest(split, explicit=[stray], compress_logs=False)
    assert content(split) == before


@pytest.mark.parametrize("named", [False, True])
def test_a_session_being_recorded_is_skipped_until_it_ends(
    split: Paths, ingested: Paths, named: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    explicit = [split.raw_dir / FIXTURE_LOG_NAME] if named else None
    session = SessionStatus(
        REFERENCE_UID, track_id=16, session_type=10, current_lap=3, started_late=False
    )
    write_status(split.status_path, RecorderStatus(state=STATE_RECORDING, session=session))
    run_ingest(split, explicit=explicit)
    assert catalog.session_count(split) == 0
    assert all(p.suffix == ".f1raw" for p in layout.raw_logs(split)), "it was compressed"
    assert "being recorded" in capsys.readouterr().out

    write_status(split.status_path, RecorderStatus())
    run_ingest(split, explicit=explicit)
    assert content(split) == content(ingested)
