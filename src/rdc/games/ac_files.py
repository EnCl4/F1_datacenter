"""The line and the corner names of a circuit, from the installed Assetto Corsa (feature 013, D8
and D9).

Read only, and only when the live page needs them. Nothing of it is saved anywhere. Whatever is
missing or can't be read is as if the game had none: nothing here raises.

* **The line** is the one that the game's own drivers follow, ``ai/fast_lane.ai``. Checked on all
  45 installed layouts: a head of 4 numbers (version 7, how many points, 0, 0), then for each
  point x, y, z, the metres from the start and its index. Its points are about 1.5 m apart, and
  its x and z are those of the recorded places.
* **The names** are in ``data/sections.ini``: from, to, both as a share of the lap, and a text.
"""

from __future__ import annotations

import logging
import math
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("rdc.games.ac_files")

APP_ID = "244210"
TRACKS = Path("content") / "tracks"

_HEAD = struct.Struct("<4i")
_POINT = struct.Struct("<4fi")
LINE_VERSION = 7
EVERY = 2
"""Each second point is enough for a map: about 3 m."""
CLOSED_M = 60.0
"""The ends of a circuit are closer than this. Measured: 1.8 m at most, and for open roads
2.4 km or more."""

#: What Windows doesn't allow in the name of a folder, among it everything that leads elsewhere.
_NOT_IN_A_NAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


@dataclass(frozen=True)
class Section:
    """A named part of the circuit, as shares of the lap. One over the line ends before it
    starts: from 0.98 to 0.01."""

    name: str
    start: float
    end: float


@dataclass(frozen=True)
class Circuit:
    line: tuple[tuple[float, float], ...] | None = None
    """x and z in metres, from the start on."""
    sections: tuple[Section, ...] = ()


NOTHING = Circuit()

_known: dict[tuple[Path, str, str], Circuit] = {}


def load(track: str, layout: str = "", game: Path | None = None) -> Circuit:
    """``track`` and ``layout`` are the game's own short names, ``game`` its folder."""
    try:
        game = game or find_game()
        if game is None or not _is_name(track) or (layout and not _is_name(layout)):
            return NOTHING
        key = game, track, layout
        if key not in _known:
            folder = game / TRACKS / track / layout
            _known[key] = Circuit(_line(folder), _sections(folder))
        return _known[key]
    except Exception:  # the page goes on without a map
        log.exception("the files of a circuit can't be read")
        return NOTHING


def is_closed(line: list | tuple) -> bool:
    """Whether the last point leads back to the first one."""
    return len(line) > 2 and math.dist(line[0], line[-1]) < CLOSED_M


def _is_name(name: str) -> bool:
    """Whether it is one folder. It comes from the memory of the game, where anything can be."""
    return bool(name.strip(". ")) and name == name.strip() and not _NOT_IN_A_NAME.search(name)


# ---------------------------------------------------------------------------- the game


def find_game() -> Path | None:
    """The folder of the game, from Steam. None if it isn't installed."""
    try:
        steam = _steam()
        if steam is None:
            return None
        for library in dict.fromkeys((steam, *_libraries(steam))):
            manifest = library / "steamapps" / f"appmanifest_{APP_ID}.acf"
            for name in _values(manifest, "installdir"):
                game = library / "steamapps" / "common" / name
                if _is_name(name) and (game / TRACKS).is_dir():
                    return game
    except Exception:
        log.exception("looking for Assetto Corsa failed")
    return None


def _steam() -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path, _ = winreg.QueryValueEx(key, "SteamPath")
    except OSError:
        return None  # no Steam
    return Path(path) if isinstance(path, str) and path else None


def _libraries(steam: Path) -> list[Path]:
    return [Path(path) for path in _values(steam / "steamapps" / "libraryfolders.vdf", "path")]


def _values(file: Path, key: str) -> list[str]:
    """All values of a key in one of Steam's text files."""
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = re.findall(rf'"{key}"\s+"((?:[^"\\]|\\.)*)"', text)
    return [re.sub(r"\\(.)", r"\1", value) for value in found]


# ---------------------------------------------------------------------------- a circuit


def _line(folder: Path) -> tuple[tuple[float, float], ...] | None:
    try:
        with (folder / "ai" / "fast_lane.ai").open("rb") as file:
            head = file.read(_HEAD.size)
            if len(head) < _HEAD.size:
                return None
            version, count, *_ = _HEAD.unpack(head)
            if version != LINE_VERSION or not 2 < count < 1_000_000:
                return None
            points = file.read(count * _POINT.size)  # much more follows, which isn't needed
    except OSError:
        return None
    if len(points) < count * _POINT.size:
        return None
    places = [(x, z) for x, _, z, _, _ in _POINT.iter_unpack(points)]
    if not all(math.isfinite(value) for place in places for value in place):
        return None
    every = places[::EVERY]
    return tuple(every if every[-1] == places[-1] else [*every, places[-1]])


def _sections(folder: Path) -> tuple[Section, ...]:
    try:
        raw = (folder / "data" / "sections.ini").read_bytes()
    except OSError:
        return ()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")  # Latin-1 as Windows writes it
    found = []
    values: dict[str, str] = {}
    for line in [*text.splitlines(), "["]:
        line = line.strip()
        if line.startswith("["):
            if (section := _section(values)) is not None:
                found.append(section)
            values = {}
        elif "=" in line:
            key, value = line.split("=", 1)
            values[key.strip().upper()] = value.strip()
    return tuple(found)


def _section(values: dict[str, str]) -> Section | None:
    """None if anything in it is missing or can't be."""
    try:
        start, end = float(values["IN"]), float(values["OUT"])
        name = " ".join(values["TEXT"].split())
    except (KeyError, ValueError):
        return None
    if not (name and 0 <= start <= 1 and 0 <= end <= 1 and start != end):
        return None
    return Section(name, start, end)
