"""The write lock is held by the operating system, so a dead holder never blocks (feature 007)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import f1dc
from f1dc.config import Paths
from f1dc.store.lock import WriteLockBusy, lock_path, write_lock

HOLD_UNTIL_KILLED = """
import sys
from pathlib import Path
from f1dc.config import Paths
from f1dc.store.lock import write_lock
with write_lock(Paths(Path(sys.argv[1])), "child"):
    print("held", flush=True)
    sys.stdin.read()
"""


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(tmp_path)


def test_a_second_writer_is_told_who_holds_it(paths: Paths) -> None:
    with write_lock(paths, "ingest"):
        with pytest.raises(WriteLockBusy) as exc:
            with write_lock(paths, "delete 1"):
                pytest.fail("two writers at once")
    assert exc.value.holder.startswith("ingest (since ")


def test_the_owner_can_be_read_while_it_is_held(paths: Paths) -> None:
    with write_lock(paths, "ingest"):
        info = json.loads(lock_path(paths).read_text(encoding="utf-8"))
    assert info["owner"] == "ingest"
    assert info["pid"] == os.getpid()
    assert info["since"] > 0


def test_it_is_free_after_the_block(paths: Paths) -> None:
    for owner in ("a much longer owner than the next one", "b"):
        with write_lock(paths, owner):
            assert json.loads(lock_path(paths).read_text(encoding="utf-8"))["owner"] == owner


def test_it_is_free_after_an_error_inside_the_block(paths: Paths) -> None:
    with pytest.raises(RuntimeError):
        with write_lock(paths, "ingest"):
            raise RuntimeError
    with write_lock(paths, "next"):
        pass


def test_a_busy_attempt_does_not_free_it_or_change_the_owner(paths: Paths) -> None:
    with write_lock(paths, "ingest"):
        for _ in range(2):
            with pytest.raises(WriteLockBusy, match="ingest"):
                with write_lock(paths, "other"):
                    pytest.fail("two writers at once")


def test_a_lock_file_without_a_holder_does_not_block(paths: Paths) -> None:
    paths.derived_dir.mkdir(parents=True)
    lock_path(paths).write_text('{"owner": "a crashed ingest"}', encoding="utf-8")
    with write_lock(paths, "next"):
        assert "crashed" not in lock_path(paths).read_text(encoding="utf-8")


def test_a_killed_holder_frees_it_at_once(paths: Paths) -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", HOLD_UNTIL_KILLED, str(paths.data_dir)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(f1dc.__file__).parents[1])},
    )
    try:
        assert child.stdout.readline().strip() == "held"
        with pytest.raises(WriteLockBusy, match="child"):
            with write_lock(paths, "next"):
                pytest.fail("two writers at once")
    finally:
        child.kill()
        child.communicate()
    with write_lock(paths, "next"):
        pass
