"""Feature 007, R4.3 -- closing the app while recordings are processed loses nothing.

Each test ends a real process at an exact moment. The process is this same file, run with
``-m``: it replaces one function with ``os._exit`` and then runs the real ingest, so the
product code has no hooks for it. ``os._exit`` skips every ``finally``, like a kill does.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import f1dc
from f1dc.capture.status import STATE_RECORDING, RecorderStatus, SessionStatus, write_status
from f1dc.config import Paths
from f1dc.ingest import compress, pipeline
from f1dc.ingest.compress import compress_log, open_raw
from f1dc.ingest.pipeline import EXIT_OK, run_ingest
from f1dc.store import catalog, layout
from f1dc.store.delete import DeleteError, delete_session
from tests.conftest import FIXTURE_LOG_NAME, REFERENCE_UID

REPO = Path(__file__).parents[2]
ENDED_HERE = 77
OTHER_UID = "22222222222222222222"

WRITING = "writing"
BETWEEN_RENAMES = "between the renames"
BEFORE_DELETING_OLD = "before deleting the old folder"
COMPRESSING = "compressing"
COMPRESSED = "after the compressed file is in place"
MOMENTS = (WRITING, BETWEEN_RENAMES, BEFORE_DELETING_OLD, COMPRESSING, COMPRESSED)


# ---------------------------------------------------------------- the process that is ended


def _end_at(moment: str) -> None:
    """Make this process end when the real code reaches ``moment``."""
    if moment == WRITING:
        real_write = pq.write_table

        def write_table(table, where, **kwargs):
            if Path(where).name == layout.TRACES_FILE:
                Path(where).write_bytes(b"half a file")
                os._exit(ENDED_HERE)
            real_write(table, where, **kwargs)

        pq.write_table = write_table

    elif moment == BETWEEN_RENAMES:
        real_rename = Path.rename

        def rename(self, target):
            if self.name.endswith(".tmp"):
                os._exit(ENDED_HERE)
            return real_rename(self, target)

        Path.rename = rename

    elif moment == BEFORE_DELETING_OLD:
        real_rmtree = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            if str(path).endswith(".old"):
                os._exit(ENDED_HERE)
            real_rmtree(path, *args, **kwargs)

        shutil.rmtree = rmtree

    elif moment == COMPRESSING:
        real_compressor = compress.zstandard.ZstdCompressor

        class HalfCompressor:
            def __init__(self, **kwargs):
                self.real = real_compressor(**kwargs)

            def copy_stream(self, source, target, **_kwargs):
                target.write(self.real.compress(source.read(1 << 20))[:-100])
                target.flush()
                os._exit(ENDED_HERE)

        compress.zstandard.ZstdCompressor = HalfCompressor

    elif moment == COMPRESSED:
        real_unlink = Path.unlink

        def unlink(self, *args, **kwargs):
            if self.name.endswith(".f1raw"):
                os._exit(ENDED_HERE)
            real_unlink(self, *args, **kwargs)

        Path.unlink = unlink

    else:
        raise ValueError(moment)


def end_ingest_at(moment: str, paths: Paths) -> None:
    """Run a real ingest in its own process and end it at ``moment``."""
    child = subprocess.run(
        [sys.executable, "-m", "tests.integration.test_interrupted_ingest", moment, str(paths.data_dir)],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(Path(f1dc.__file__).parents[1])},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert child.returncode == ENDED_HERE, f"it never got to '{moment}':\n{child.stderr}"


# ---------------------------------------------------------------- the library


def digest(folder: Path) -> dict[str, str]:
    """The content of a session, without the file that says when it was processed."""
    return {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in folder.iterdir()
        if file.name != layout.RECORDINGS_FILE
    }


def recording_bytes(paths: Paths) -> list[bytes]:
    """The content of every raw log, compressed or not."""
    contents = []
    for log in layout.raw_logs(paths):
        with open_raw(log) as handle:
            contents.append(handle.read())
    return contents


def hidden(paths: Paths) -> list[str]:
    return [p.name for p in paths.sessions_dir.iterdir() if p.name.startswith(".")]


def raw_names(paths: Paths) -> set[str]:
    return {p.name for p in paths.raw_dir.iterdir()}


@pytest.fixture
def new(tmp_path: Path, fixture_path: Path) -> Paths:
    """A recording that was never processed."""
    paths = Paths(tmp_path / "data")
    paths.ensure()
    shutil.copy(fixture_path, paths.raw_dir / FIXTURE_LOG_NAME)
    return paths


@pytest.fixture
def known(new: Paths, ingested: Paths) -> Paths:
    """The same recording, already in the library, next to a session whose recording is gone."""
    for uid in (REFERENCE_UID, OTHER_UID):
        shutil.copytree(layout.session_dir(ingested, REFERENCE_UID), layout.session_dir(new, uid))
    session = layout.session_dir(new, OTHER_UID) / layout.SESSION_FILE
    table = pq.read_table(session)
    for column, value in (("session_uid", OTHER_UID), ("recording_id", f"gone_{OTHER_UID}")):
        index = table.schema.get_field_index(column)
        table = table.set_column(index, table.schema.field(index), pa.array([value]))
    pq.write_table(table, session)
    return new


# ---------------------------------------------------------------- R4.3


@pytest.mark.parametrize("moment", MOMENTS)
def test_ending_it_at_any_moment_loses_nothing(
    known: Paths, ingested: Paths, fixture_path: Path, moment: str
) -> None:
    expected = digest(layout.session_dir(ingested, REFERENCE_UID))
    other = digest(layout.session_dir(known, OTHER_UID))

    end_ingest_at(moment, known)

    # Right after: the recording is whole, and every session has one complete version.
    original = known.raw_dir / FIXTURE_LOG_NAME
    assert original.read_bytes() == fixture_path.read_bytes()
    readable = layout.readable_session_dirs(known)
    assert list(readable) == [REFERENCE_UID, OTHER_UID]
    assert [digest(folder) for folder in readable.values()] == [expected, other]

    # The next run isn't blocked, and finishes what was left.
    assert run_ingest(known) == EXIT_OK
    assert hidden(known) == []
    assert [d.name for d in layout.iter_session_dirs(known)] == [REFERENCE_UID, OTHER_UID]
    assert digest(layout.session_dir(known, REFERENCE_UID)) == expected
    assert digest(layout.session_dir(known, OTHER_UID)) == other
    compressed = FIXTURE_LOG_NAME + ".zst"
    # Two complete copies are both kept (design 5.4); otherwise the compression is finished.
    kept = {FIXTURE_LOG_NAME, compressed} if moment == COMPRESSED else {compressed}
    assert raw_names(known) == kept
    assert set(recording_bytes(known)) == {fixture_path.read_bytes()}


def test_what_each_moment_leaves_on_disk(known: Paths) -> None:
    """Proves that the moments are the intended ones."""
    old, tmp = f".{REFERENCE_UID}.old", f".{REFERENCE_UID}.tmp"
    part, compressed = f"{FIXTURE_LOG_NAME}.zst.part", f"{FIXTURE_LOG_NAME}.zst"

    end_ingest_at(WRITING, known)
    assert hidden(known) == [tmp]
    end_ingest_at(BETWEEN_RENAMES, known)
    assert sorted(hidden(known)) == [old, tmp]
    assert not layout.session_dir(known, REFERENCE_UID).exists()
    end_ingest_at(BEFORE_DELETING_OLD, known)
    assert hidden(known) == [old]
    assert raw_names(known) == {FIXTURE_LOG_NAME}
    end_ingest_at(COMPRESSING, known)
    assert hidden(known) == []
    assert raw_names(known) == {FIXTURE_LOG_NAME, part}
    end_ingest_at(COMPRESSED, known)
    assert raw_names(known) == {FIXTURE_LOG_NAME, compressed}


@pytest.mark.parametrize("moment", [WRITING, BETWEEN_RENAMES, COMPRESSING, COMPRESSED])
def test_a_new_recording_is_processed_by_the_next_run(
    new: Paths, ingested: Paths, fixture_path: Path, moment: str
) -> None:
    end_ingest_at(moment, new)
    assert (new.raw_dir / FIXTURE_LOG_NAME).read_bytes() == fixture_path.read_bytes()

    assert run_ingest(new) == EXIT_OK
    assert digest(layout.session_dir(new, REFERENCE_UID)) == digest(
        layout.session_dir(ingested, REFERENCE_UID)
    )
    assert hidden(new) == []
    assert set(recording_bytes(new)) == {fixture_path.read_bytes()}


def test_an_old_version_whose_recording_is_gone_is_never_replaced(
    known: Paths, ingested: Paths, fixture_path: Path
) -> None:
    """The old folder may be all that is left of a pruned recording."""
    end_ingest_at(BETWEEN_RENAMES, known)
    (known.raw_dir / FIXTURE_LOG_NAME).unlink()
    later = f"2026-09-04T13-00-00_{REFERENCE_UID}.f1raw"
    with fixture_path.open("rb") as handle:
        (known.raw_dir / later).write_bytes(handle.read(1 << 20))

    run_ingest(known)

    expected = digest(layout.session_dir(ingested, REFERENCE_UID))
    assert digest(layout.session_dir(known, REFERENCE_UID)) == expected
    assert raw_names(known) == {later}


@pytest.mark.parametrize("moment", [BETWEEN_RENAMES, BEFORE_DELETING_OLD, COMPRESSING])
def test_a_session_deleted_afterwards_does_not_come_back(known: Paths, moment: str) -> None:
    end_ingest_at(moment, known)
    delete_session(known, REFERENCE_UID, "Interlagos")

    assert list(layout.readable_session_dirs(known)) == [OTHER_UID]
    assert raw_names(known) == set()
    run_ingest(known, force=True)
    assert list(layout.readable_session_dirs(known)) == [OTHER_UID]
    assert catalog.get_session(known, REFERENCE_UID) is None


def test_deleting_is_refused_whole_if_the_old_version_cannot_go(known: Paths) -> None:
    """A leftover .old would bring the session back, so it goes with the rest or nothing does."""
    old = layout.old_session_dir(known, REFERENCE_UID)
    shutil.copytree(layout.session_dir(known, REFERENCE_UID), old)
    with (old / layout.SESSION_FILE).open("rb"):
        if os.name != "nt":
            pytest.skip("only Windows refuses to move an open file")
        with pytest.raises(DeleteError) as exc:
            delete_session(known, REFERENCE_UID, "Interlagos")
    assert exc.value.code == "delete_failed"
    assert layout.session_dir(known, REFERENCE_UID).is_dir()
    assert raw_names(known) == {FIXTURE_LOG_NAME}

    delete_session(known, REFERENCE_UID, "Interlagos")
    assert list(layout.readable_session_dirs(known)) == [OTHER_UID]
    assert hidden(known) == []


# ---------------------------------------------------------------- finding and recovering folders


def make(paths: Paths, *names: str) -> None:
    for name in names:
        (paths.sessions_dir / name).mkdir(parents=True)
        (paths.sessions_dir / name / "which").write_text(name, encoding="utf-8")


def test_the_old_folder_is_read_only_when_the_session_has_no_other(tmp_path: Path) -> None:
    paths = Paths(tmp_path)
    assert layout.readable_session_dirs(paths) == {}
    make(paths, "3", ".3.old", ".2.old", ".1.tmp", ".deleting-4")

    found = layout.readable_session_dirs(paths)
    assert {uid: folder.name for uid, folder in found.items()} == {"2": ".2.old", "3": "3"}
    assert list(found) == ["2", "3"]
    assert layout.readable_session_dir(paths, "2") == layout.old_session_dir(paths, "2")
    assert layout.readable_session_dir(paths, "3") == layout.session_dir(paths, "3")
    assert layout.readable_session_dir(paths, "1") is None


def test_a_scan_that_misses_a_session_is_repeated(tmp_path: Path, monkeypatch) -> None:
    paths = Paths(tmp_path)
    make(paths, "1", "2")
    real_scan = layout._scan_session_dirs
    scans = []

    def scan(paths):
        found = real_scan(paths)
        if not scans:
            del found["1"]  # it was renamed while the folder was listed
        scans.append(found)
        return found

    monkeypatch.setattr(layout, "_scan_session_dirs", scan)
    assert list(layout.readable_session_dirs(paths)) == ["1", "2"]
    assert len(scans) == 3


def test_recover_follows_the_table(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    paths = Paths(tmp_path)
    paths.ensure()
    make(paths, ".1.tmp", "2", ".2.old", ".3.old", ".3.tmp", "4", ".deleting-5")
    for name in ("a.f1raw", "a.f1raw.zst.part", "b.f1raw.zst.part", "c.f1raw.zst"):
        (paths.raw_dir / name).write_bytes(b"x")

    with caplog.at_level(logging.WARNING):
        layout.recover(paths)

    folders = {p.name: (p / "which").read_text() for p in paths.sessions_dir.iterdir()}
    assert folders == {"2": "2", "3": ".3.old", "4": "4", ".deleting-5": ".deleting-5"}
    assert raw_names(paths) == {"a.f1raw", "b.f1raw.zst.part", "c.f1raw.zst"}
    assert "b.f1raw.zst.part" in caplog.text


def test_recover_without_folders_does_nothing(tmp_path: Path) -> None:
    layout.recover(Paths(tmp_path / "nothing"))


# ---------------------------------------------------------------- replacing a session in use


def test_replacing_waits_for_a_reader(known: Paths) -> None:
    before = (layout.session_dir(known, REFERENCE_UID) / layout.RECORDINGS_FILE).read_bytes()
    reading = threading.Event()

    def read() -> None:
        with (layout.session_dir(known, REFERENCE_UID) / layout.SESSION_FILE).open("rb"):
            reading.set()
            while not layout.temp_session_dir(known, REFERENCE_UID).exists():
                time.sleep(0.01)
            time.sleep(0.5)

    reader = threading.Thread(target=read)
    reader.start()
    reading.wait()
    run_ingest(known, force=True, compress_logs=False)
    reader.join()

    after = (layout.session_dir(known, REFERENCE_UID) / layout.RECORDINGS_FILE).read_bytes()
    assert after != before, "the session wasn't replaced"
    assert hidden(known) == []


@pytest.mark.parametrize("stuck", [".tmp", REFERENCE_UID])
def test_a_session_that_cannot_be_replaced_stays_as_it_was(
    known: Paths, monkeypatch, capsys: pytest.CaptureFixture[str], stuck: str
) -> None:
    """``stuck``: which of the two renames never works."""
    before = digest(layout.session_dir(known, REFERENCE_UID))
    real_rename = Path.rename

    def rename(self, target):
        if self.name.endswith(stuck):
            raise PermissionError(f"{self.name} is in use")
        return real_rename(self, target)

    monkeypatch.setattr(layout, "RENAME_FOR_SECONDS", 0.05)
    monkeypatch.setattr(Path, "rename", rename)
    run_ingest(known, force=True)
    monkeypatch.undo()

    assert "is in use" in capsys.readouterr().err
    assert digest(layout.session_dir(known, REFERENCE_UID)) == before
    assert not layout.old_session_dir(known, REFERENCE_UID).exists()
    assert raw_names(known) == {FIXTURE_LOG_NAME}, "a failed session isn't compressed"


# ---------------------------------------------------------------- compression


def test_a_copy_that_does_not_verify_leaves_only_the_original(new: Paths, monkeypatch) -> None:
    monkeypatch.setattr(compress, "_verify", lambda *_: False)
    with pytest.raises(OSError, match="original kept"):
        compress_log(new.raw_dir / FIXTURE_LOG_NAME)
    assert raw_names(new) == {FIXTURE_LOG_NAME}


def test_the_original_goes_only_after_the_verified_copy_is_in_place(
    new: Paths, monkeypatch
) -> None:
    seen = []
    real_verify, real_unlink = compress._verify, Path.unlink

    def verify(original, copy):
        seen.append(("verify", raw_names(new)))
        return real_verify(original, copy)

    def unlink(self, *args, **kwargs):
        seen.append(("delete " + self.name, raw_names(new)))
        real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(compress, "_verify", verify)
    monkeypatch.setattr(Path, "unlink", unlink)
    compress_log(new.raw_dir / FIXTURE_LOG_NAME)

    assert seen == [
        ("verify", {FIXTURE_LOG_NAME, FIXTURE_LOG_NAME + ".zst.part"}),
        ("delete " + FIXTURE_LOG_NAME, {FIXTURE_LOG_NAME, FIXTURE_LOG_NAME + ".zst"}),
    ]


def test_a_current_session_is_compressed_without_rebuilding_it(known: Paths) -> None:
    recordings = layout.session_dir(known, REFERENCE_UID) / layout.RECORDINGS_FILE
    before = recordings.read_bytes()

    run_ingest(known, compress_logs=False)
    assert raw_names(known) == {FIXTURE_LOG_NAME}
    run_ingest(known)
    assert raw_names(known) == {FIXTURE_LOG_NAME + ".zst"}
    assert recordings.read_bytes() == before


def test_a_current_session_that_is_being_recorded_is_not_compressed(known: Paths) -> None:
    session = SessionStatus(
        REFERENCE_UID, track_id=16, session_type=10, current_lap=3, started_late=False
    )
    write_status(known.status_path, RecorderStatus(state=STATE_RECORDING, session=session))
    run_ingest(known)
    assert raw_names(known) == {FIXTURE_LOG_NAME}


if __name__ == "__main__":
    _end_at(sys.argv[1])
    pipeline.run_ingest(Paths(Path(sys.argv[2])), force=True)
