"""Feature 012, T3 -- the numbers and names of Assetto Corsa (R4.1, R5.3, design 4.4).

The last tests read the installed game. Nothing of it is kept here, and they are skipped
without it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rdc.ingest.ac import names
from rdc.ingest.ac.names import SameNumber, car_name, car_number, track_name, track_number

GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/assettocorsa/content")


@pytest.fixture(autouse=True)
def nothing_given(monkeypatch) -> None:
    monkeypatch.setattr(names, "_given", {})


def test_the_numbers_are_those_of_the_design() -> None:
    """Fixed values: another number would split the drives of one circuit in two."""
    assert track_number("circuit", "long") == 1_837_047_586
    assert track_number("circuit") == 1_480_926_136
    assert car_number("car") == 1_094_904_718


def test_each_layout_and_car_has_its_own_number() -> None:
    found = {track_number("a"), track_number("a", "b"), track_number("b"), car_number("a")}
    assert len(found) == 4
    assert all(1_000_000_000 <= number < 2_000_000_000 for number in found)
    assert track_number("a", "b") in found


def test_two_names_with_one_number_are_an_error(monkeypatch) -> None:
    monkeypatch.setattr(names, "crc32", lambda _key: 7)
    assert track_number("a") == track_number("a") == 1_000_000_007
    with pytest.raises(SameNumber, match="ac:car:b and ac:a/ have the same number, 1000000007"):
        car_number("b")


@pytest.mark.parametrize(
    "file, name",
    [
        (b'{"name": "A Car"}', "A Car"),
        (b'\xef\xbb\xbf{"name": "A Car"}', "A Car"),
        (b'{\r\n\t"description": "one\r\n\ttwo",\r\n\t"name": "A Car"}', "A Car"),
        ('{"name": "Años™"}'.encode(), "Años™"),
        (b'{"name": "A\xf1os", "city": "50\xb0"}', "Años"),
        (b'{"name": "A \\"B\\"" "year": 1990,}', 'A "B"'),
        (b'{"name": " A\r\n\tCar "}', "A Car"),
        (b"", "short"),
        (b"not json", "short"),
        (b"[1]", "short"),
        (b'{"name": ""}', "short"),
        (b'{"name": 5}', "short"),
        (b'{"brand": "A"}', "short"),
        (b'{"name": "cut of', "short"),
        (b"\x00\xff\x81", "short"),
    ],
)
def test_a_name_is_read_tolerantly(file: bytes, name: str) -> None:
    assert car_name(file, "short") == name
    assert track_name(file, "short") == name


def test_the_short_name_of_a_circuit_says_its_layout() -> None:
    assert track_name(b"", "circuit", "long") == "circuit/long"
    assert track_name(b'{"name": "Circuit - Long"}', "circuit", "long") == "Circuit - Long"


# ---------------------------------------------------------------- the installed game


def installed() -> tuple[dict[str, bytes], dict[tuple[str, str], bytes]]:
    """Every car, and every circuit with its layout. An add-on that isn't bought has its file
    under another name, `dlc_...`."""
    if not GAME.is_dir():
        pytest.skip("Assetto Corsa isn't installed here")
    cars = {file.parts[-3]: file.read_bytes() for file in GAME.glob("cars/*/ui/*ui_car.json")}
    tracks = {(f.parts[-3], ""): f.read_bytes() for f in GAME.glob("tracks/*/ui/*ui_track.json")}
    tracks |= {
        (f.parts[-4], f.parts[-2]): f.read_bytes() for f in GAME.glob("tracks/*/ui/*/*ui_track.json")
    }
    return cars, tracks


def test_every_installed_car_and_circuit_has_its_name() -> None:
    cars, tracks = installed()
    assert len(cars) > 50 and len(tracks) > 20
    found = [car_name(file, "") for file in cars.values()]
    found += [track_name(file, "") for file in tracks.values()]
    assert all(found)
    # The name is on a line of its own in every file, which is another way to read it.
    for name, file in zip(found, [*cars.values(), *tracks.values()], strict=True):
        assert name.encode() in file


def test_every_installed_car_and_circuit_has_its_own_number() -> None:
    cars, tracks = installed()
    numbers = [car_number(car) for car in cars] + [track_number(*track) for track in tracks]
    assert len(set(numbers)) == len(numbers)
    assert min(numbers) >= 1_000_000_000 and max(numbers) < 2_000_000_000
