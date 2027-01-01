"""Feature 013, D8 and D9 -- the line and the corner names from the installed game. Every file
here is made up: those of the game aren't in the repository."""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest

from rdc.games import ac_files
from rdc.games.ac_files import NOTHING, Section, find_game, is_closed, load


def fast_lane(points: list[tuple[float, float]], *, version: int = 7) -> bytes:
    """As the game writes it: much more follows the points."""
    body = b"".join(struct.pack("<4fi", x, 5.0, z, 1.5 * i, i) for i, (x, z) in enumerate(points))
    return struct.pack("<4i", version, len(points), 0, 0) + body + b"\1" * 500


def ring(count: int = 400) -> list[tuple[float, float]]:
    turn = 2 * math.pi / count
    return [(100 * math.cos(i * turn), 100 * math.sin(i * turn)) for i in range(count)]


SECTIONS = b"[SECTION_0]\r\nIN=0.1\r\nOUT=0.2\r\nTEXT=First  turn\r\n"


def add_circuit(
    game: Path, name: str = "ring", line: bytes | None = None, sections: bytes | None = SECTIONS
) -> Path:
    folder = game / "content" / "tracks" / name
    (folder / "ai").mkdir(parents=True)
    (folder / "data").mkdir()
    (folder / "ai" / "fast_lane.ai").write_bytes(fast_lane(ring()) if line is None else line)
    if sections is not None:
        (folder / "data" / "sections.ini").write_bytes(sections)
    return game


def test_each_second_point_and_the_names(tmp_path: Path) -> None:
    found = load("ring", game=add_circuit(tmp_path))
    assert len(found.line) == 201  # with the last one, where the circuit closes
    assert found.line[1] == pytest.approx(ring()[2], abs=1e-4)
    assert found.line[-1] == pytest.approx(ring()[-1], abs=1e-4)
    assert is_closed(found.line)
    assert found.sections == (Section("First turn", 0.1, 0.2),)


def test_a_layout_has_a_folder_of_its_own(tmp_path: Path) -> None:
    add_circuit(tmp_path, "ring/short")
    assert load("ring", "short", tmp_path).line
    assert load("ring", game=tmp_path) == load("ring", "long", tmp_path) == NOTHING


def test_an_open_road_stays_open(tmp_path: Path) -> None:
    road = [(float(i), 0.0) for i in range(301)]
    found = load("ring", game=add_circuit(tmp_path, line=fast_lane(road)))
    assert found.line[-1] == (300.0, 0.0) and not is_closed(found.line)


@pytest.mark.parametrize(
    "line",
    [b"", b"\3" + bytes(11), fast_lane(ring(), version=8), fast_lane(ring())[:3000],
     fast_lane([]), struct.pack("<4i", 7, -1, 0, 0), struct.pack("<4i", 7, 2**31 - 1, 0, 0),
     fast_lane([*ring(), (math.nan, 0.0)])],
)
def test_a_line_that_cant_be_read_is_none_and_the_names_stay(tmp_path: Path, line: bytes) -> None:
    found = load("ring", game=add_circuit(tmp_path, line=line))
    assert found.line is None and found.sections


def test_broken_sections_are_left_out(tmp_path: Path) -> None:
    def section(**values: str) -> str:
        return "[SECTION_0]\n" + "".join(f"{k}={v}\n" for k, v in values.items())

    text = "TEXT=no head\n" + "".join([
        section(IN="0.5", OUT="0.6"), section(IN="0.5", OUT="0.6", TEXT=" "),
        section(IN="x", OUT="0.6", TEXT="a"), section(IN="nan", OUT="0.6", TEXT="b"),
        section(IN="0.5", OUT="1.2", TEXT="c"), section(IN="0.5", OUT="0.5", TEXT="d"),
        section(IN="0.98", OUT="0.01", TEXT="Over the line"), section(IN="0", OUT="1", TEXT="Cafè"),
    ])
    for i, encoding in enumerate(("utf-8", "utf-8-sig", "latin-1")):
        add_circuit(tmp_path, f"ring{i}", sections=text.encode(encoding))
        assert load(f"ring{i}", game=tmp_path).sections == (
            Section("Over the line", 0.98, 0.01), Section("Cafè", 0.0, 1.0))


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", "...", "../ring", "..\\ring", "/ring", "a/b", "C:", "C:\\ring", "ring\0",
     " ring", "ring ", "*", "\\\\server\\share"],
)
def test_a_name_never_leads_out_of_the_folder(tmp_path: Path, name: str, monkeypatch) -> None:
    game = add_circuit(tmp_path)
    monkeypatch.setattr(ac_files, "_line", lambda folder: pytest.fail(f"looked into {folder}"))
    assert load(name, game=game) == NOTHING
    if name:
        assert load("ring", name, game) == NOTHING


def test_it_is_read_once(tmp_path: Path, monkeypatch) -> None:
    found = load("ring", game=add_circuit(tmp_path))
    monkeypatch.setattr(ac_files, "_line", lambda folder: pytest.fail("read again"))
    assert load("ring", game=tmp_path) is found


def test_nothing_gets_out(tmp_path: Path, monkeypatch) -> None:
    def fail(*_args) -> None:
        raise RuntimeError

    add_circuit(tmp_path)
    monkeypatch.setattr(ac_files, "_line", fail)
    assert load("ring", game=tmp_path) == NOTHING
    monkeypatch.setattr(ac_files, "_steam", fail)
    assert load("ring") == NOTHING


# ---------------------------------------------------------------------------- the game


def steam(tmp_path: Path, monkeypatch, *, folder: str = "assettocorsa") -> Path:
    """Steam in one folder, and the game in a library on another disk."""
    home, library = tmp_path / "Steam", tmp_path / "other disk"
    for place in (home, library):
        (place / "steamapps").mkdir(parents=True)
    escaped = str(library).replace("\\", "\\\\")
    (home / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n\t"1"\n\t{{\n\t\t"path"\t\t"{escaped}"\n\t}}\n}}\n', "utf-8")
    (library / "steamapps" / "appmanifest_244210.acf").write_text(
        f'"AppState"\n{{\n\t"installdir"\t\t"{folder}"\n}}\n', "utf-8")
    monkeypatch.setattr(ac_files, "_steam", lambda: home)
    return library / "steamapps" / "common" / folder


def test_the_game_is_found_in_any_library(tmp_path: Path, monkeypatch) -> None:
    game = steam(tmp_path, monkeypatch)
    assert find_game() is None  # removed: only Steam's note is left
    add_circuit(game)
    assert find_game() == game
    assert load("ring").line


def test_a_folder_that_leads_elsewhere_isnt_taken(tmp_path: Path, monkeypatch) -> None:
    add_circuit(steam(tmp_path, monkeypatch, folder="../../elsewhere").resolve())
    assert find_game() is None


def test_without_steam_there_is_nothing(tmp_path: Path, monkeypatch) -> None:
    for home in (None, tmp_path / "gone"):
        monkeypatch.setattr(ac_files, "_steam", lambda home=home: home)
        assert find_game() is None
        assert load("ring") == NOTHING
