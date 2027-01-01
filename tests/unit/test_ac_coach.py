"""Feature 013, T8 -- the numbers of the coach: design 4.4 and 5.6. Every drive, circuit and lap
here is made up; real ones aren't in the repository.

The circuit has five braking zones. A made-up lap differs from the usual one by what is given: the
time lost in each zone, and where the driver brakes, how slow he gets and where he is back on full
throttle.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import numpy as np
import pytest

if os.name != "nt":
    pytest.skip("needs Windows shared memory", allow_module_level=True)

from rdc.analysis import car, zones
from rdc.analysis.compare import LapRef
from rdc.games.ac_files import NOTHING, Circuit, Section
from rdc.ingest.pipeline import EXIT_OK, run_ingest
from rdc.live.ac import coach as module
from rdc.live.ac.coach import TyreLap, against_best, corners, names, pace
from rdc.store import catalog, layout
from tests.ac_recording import settings
from tests.unit.test_ac_engine import RACE, Drive, records_of
from tests.unit.test_ac_page import UID, Page

LENGTH, BASE_MS = 3000, 24_000
SLOW = (500, 1000, 1500, 2000, 2500)
BORDERS = (0, 750, 1250, 1750, 2250, LENGTH)
BRAKE_BEFORE_M, THROTTLE_AFTER_M, SLOWEST_KPH = 100, 50, 100.0

NAMED = Circuit(None, (
    Section("Hairpin", 0.1, 0.2), Section("Esses", 0.3, 0.4), Section("Esses 9", 0.45, 0.55),
    Section("Esses", 0.6, 0.7),
))
"""Zone 5 has no name, and zones 2 and 4 have the same one."""


@dataclass(frozen=True)
class Shape:
    """Zone, from 1 -> how it differs from the usual lap."""

    lost_ms: dict[int, int] = field(default_factory=dict)
    brake_later_m: dict[int, int] = field(default_factory=dict)
    faster_kph: dict[int, float] = field(default_factory=dict)
    throttle_later_m: dict[int, int] = field(default_factory=dict)
    slow: tuple[int, ...] = SLOW

    @property
    def time_ms(self) -> int:
        return BASE_MS + sum(self.lost_ms.values())

    def time_at(self, metre: np.ndarray) -> np.ndarray:
        lost = np.cumsum([0, *(self.lost_ms.get(z, 0) for z in range(1, 6))])
        return metre * (BASE_MS / LENGTH) + np.interp(metre, BORDERS, lost)

    def at(self, metre: np.ndarray) -> dict[str, np.ndarray]:
        speed = np.full(metre.shape, 300.0)
        brake, throttle = np.zeros(metre.shape), np.ones(metre.shape)
        for zone, slowest in enumerate(self.slow, 1):
            lowest = SLOWEST_KPH + self.faster_kph.get(zone, 0)
            speed = np.minimum(speed, lowest + 2 * np.abs(metre - slowest))
            begins = slowest - BRAKE_BEFORE_M + self.brake_later_m.get(zone, 0)
            ends = slowest + THROTTLE_AFTER_M + self.throttle_later_m.get(zone, 0)
            brake[(metre >= begins) & (metre <= slowest)] = 0.8
            throttle[(metre >= begins) & (metre < ends)] = 0.0
        return {"speed_kph": speed, "brake": brake, "throttle": throttle}

    def channels(self) -> zones.Channels:
        metre = np.arange(LENGTH + 1)
        return catalog.channels_by_metre(
            metre, {"time_ms": self.time_at(metre)} | self.at(metre.astype(float)))


USUAL = Shape()
ZONES = zones.zones_of(USUAL.channels()["speed_kph"])

MIXED = Shape(
    lost_ms={1: 120, 2: -80, 3: 250, 4: 40, 5: 60},
    brake_later_m={3: 10}, faster_kph={3: 5}, throttle_later_m={3: -20, 2: -7},
)


class Coached(Drive):
    shape = USUAL
    front_left: tuple[float, float] | None = None
    """Pressure and surface in the middle, on average."""
    _sway = 0.25
    _metres = np.arange(LENGTH + 1.0)

    def __init__(self, paths, **options) -> None:
        super().__init__(
            paths, track_length=float(LENGTH), sectors_ms=(8000, 8000, 8000), **options)

    def copy(self) -> None:
        metre = np.interp(self.made_up._lap_clock, self.shape.time_at(self._metres), self._metres)
        values = self.shape.at(np.array([metre]))
        self.place = float(metre / LENGTH)
        physics = self.game.physics
        if self.front_left is not None:
            psi, surface = self.front_left
            self._sway = -self._sway  # a value that never moves isn't simulated
            for wheel in range(4):
                physics.tyre_pressure[wheel] = psi + wheel + self._sway
                physics.tyre_temp_inner[wheel] = surface + 5 + wheel + self._sway
                physics.tyre_temp_middle[wheel] = surface + wheel + self._sway
                physics.tyre_temp_outer[wheel] = surface - 5 + wheel + self._sway
        physics.speed_kmh, physics.brake, physics.gas = (
            float(values[name][0]) for name in ("speed_kph", "brake", "throttle"))
        super().copy()

    def lap(self, shape: Shape = USUAL) -> None:
        """One lap, from just after the line to just after the next one."""
        self.shape = shape
        self.take_time(8000, 8000, shape.time_ms - 16_000)
        self.drive_lap()

    def tyres(self, psi: float, surface: float = 80.0) -> None:
        """Front left. Each other tyre has 1 more than the one before."""
        self.front_left = psi, surface


def ingest(paths) -> None:
    """The library as it would be if the drive had ended now."""
    assert run_ingest(paths, compress_logs=False, force=True) == EXIT_OK


class Seat:
    """A page that is open during a drive."""

    def __init__(self, folder: Path, circuit: Circuit = NAMED, **options) -> None:
        self.page = Page(folder, circuit)
        self.recording = Coached(self.page.paths, **options)
        self.played = 0

    def lap(self, shape: Shape = USUAL) -> dict:
        self.recording.lap(shape)
        return self.said()

    def said(self) -> dict | None:
        """What the page is told when all that was driven so far has arrived."""
        records = records_of(self.recording)
        if self.played == 0:  # an earlier lap is looked for in the background
            self.page.play(records[:10])
            self.played = 10
            while (look := self.page.hub._ac.drive.engine._past_lookup) and not look.done():
                time.sleep(0.005)
        self.page.play(records[self.played :])
        self.played = len(records)
        self.page.settle()
        return self.page.message("coach")

    def close(self) -> None:
        self.recording.__exit__()
        self.page.hub._ac.cancel()


@pytest.fixture
def seat(tmp_path: Path) -> Iterator[Seat]:
    seat = Seat(tmp_path)
    yield seat
    seat.close()


def on_the_lap_page(paths, lap: int, reference: LapRef) -> dict:
    """What the coach has to say, worked out from the answer of the Lap page."""
    answer = zones.drive_zones(paths, str(UID), reference)
    ours = next(row["zones"] for row in answer["laps"] if row["lap_number"] == lap)

    def minus(a: int | None, b: int | None) -> int | None:
        return None if a is None or b is None or abs(a - b) < 3 else a - b

    every = [
        {
            "zone": zone["number"], "at_m": zone["slowest_m"], "from_m": zone["start_m"],
            "to_m": zone["end_m"], "loss_ms": mine["loss_ms"],
            "brake_m": minus(mine["brake_start_m"], its["brake_start_m"]),
            "slowest_kph": minus(mine["slowest_kph"], its["slowest_kph"]),
            "throttle_m": minus(mine["full_throttle_m"], its["full_throttle_m"]),
        }
        for zone, mine, its in zip(answer["zones"], ours, answer["reference_zones"], strict=True)
    ]
    lost = sorted((c for c in every if c["loss_ms"] >= 30), key=lambda c: -c["loss_ms"])[:3]
    gained = sorted((c for c in every if c["loss_ms"] <= -30), key=lambda c: c["loss_ms"])
    return {"zones": len(every), "lost": lost, "best": gained[0] if gained else None}


def without_names(said: dict) -> dict:
    def strip(corner: dict | None) -> dict | None:
        return corner and {k: v for k, v in corner.items() if k != "name"}

    return {"zones": said["zones"], "lost": [strip(c) for c in said["lost"]],
            "best": strip(said["best"])}


# ---------------------------------------------------------------- two laps


def test_the_made_up_lap_has_five_zones() -> None:
    assert [(z.number, z.start_m, z.slowest_m, z.end_m) for z in ZONES] == [
        (i + 1, BORDERS[i], SLOW[i], BORDERS[i + 1]) for i in range(5)]


def test_known_differences_are_found_to_the_metre() -> None:
    """R8.1 and R8.2: braking 10 m later, 5 km/h more, full throttle 20 m earlier."""
    lost, best = corners(MIXED.channels(), USUAL.channels(), ZONES)
    assert [(c.zone, c.loss_ms) for c in lost] == [(3, 250), (1, 120), (5, 60)]
    assert (lost[0].brake_m, lost[0].slowest_kph, lost[0].throttle_m) == (10, 5, -20)
    assert (lost[0].at_m, lost[0].from_m, lost[0].to_m, lost[0].name) == (1500, 1250, 1750, None)
    assert {(c.brake_m, c.slowest_kph, c.throttle_m) for c in lost[1:]} == {(None,) * 3}
    assert (best.zone, best.loss_ms, best.throttle_m) == (2, -80, -7)


def test_two_equal_laps_have_nothing_to_say() -> None:
    assert corners(USUAL.channels(), USUAL.channels(), ZONES) == ((), None)


@pytest.mark.parametrize(("size", "told"), [(2, None), (3, 3), (-2, None), (-3, -3)])
def test_a_small_difference_is_left_out(size: int, told: int | None) -> None:
    other = Shape({1: 100}, {1: size}, {1: size}, {1: size})
    (corner,), _ = corners(other.channels(), USUAL.channels(), ZONES)
    assert (corner.brake_m, corner.slowest_kph, corner.throttle_m) == (told,) * 3


def test_30_ms_are_a_loss_or_a_gain() -> None:
    lost, best = corners(Shape({1: 29, 2: 30, 3: -29}).channels(), USUAL.channels(), ZONES)
    assert [c.zone for c in lost] == [2] and best is None
    _, best = corners(Shape({3: -30, 4: -31}).channels(), USUAL.channels(), ZONES)
    assert best.zone == 4


def test_equal_losses_stay_in_the_order_of_the_lap() -> None:
    lost, _ = corners(
        Shape(dict.fromkeys((1, 2, 4, 5), 70) | {3: 90}).channels(), USUAL.channels(), ZONES)
    assert [c.zone for c in lost] == [3, 1, 2]


@pytest.mark.parametrize("whose", ["lap", "reference"])
def test_a_gap_where_a_zone_begins_hides_what_was_lost(whose: str) -> None:
    both = {"lap": MIXED.channels(), "reference": USUAL.channels()}
    for values in both[whose].values():
        values[1240:1260] = np.nan
    assert corners(both["lap"], both["reference"], ZONES) is None


def test_a_gap_inside_a_zone_hides_only_what_was_there() -> None:
    lap = MIXED.channels()
    for values in lap.values():
        values[1380:1420] = np.nan  # where braking begins
    lost, _ = corners(lap, USUAL.channels(), ZONES)
    assert (lost[0].zone, lost[0].brake_m, lost[0].slowest_kph) == (3, None, 5)


def test_a_lap_that_is_shorter_than_the_zones() -> None:
    short = {name: values[:2900] for name, values in MIXED.channels().items()}
    assert corners(short, USUAL.channels(), ZONES) is None
    assert corners(USUAL.channels(), short, ZONES) is None


def test_a_circuit_without_zones() -> None:
    assert corners(USUAL.channels(), USUAL.channels(), ()) == ((), None)


# ---------------------------------------------------------------- names


def test_a_corner_has_the_name_of_the_game() -> None:
    """R8.3: a name that two zones have gets a number."""
    assert names(ZONES, NAMED.sections, LENGTH) == {
        1: "Hairpin", 2: "Esses 1", 3: "Esses 9", 4: "Esses 2"}
    assert names(ZONES, (), LENGTH) == names(ZONES, NAMED.sections, 0) == {}


def test_two_zones_in_one_section() -> None:
    assert names(ZONES, (Section("All", 0.0, 0.5),), LENGTH) == {1: "All 1", 2: "All 2"}


def test_a_section_over_the_line_and_two_that_overlap() -> None:
    sections = (Section("Line", 0.8, 0.2), Section("Long", 0.3, 0.9), Section("Short", 0.45, 0.55))
    assert names(ZONES, sections, LENGTH) == {
        1: "Line 1", 2: "Long 1", 3: "Short", 4: "Long 2", 5: "Line 2"}


# ---------------------------------------------------------------- pace


@pytest.mark.parametrize("per_lap_ms", [150, 0, -40])
def test_the_pace(per_lap_ms: int) -> None:
    """R8.7."""
    laps = [(n, 90_000 + n * per_lap_ms) for n in range(2, 6)]
    assert pace(laps) == per_lap_ms / 1000
    assert pace(laps[:3]) is None and pace([]) is None


def test_one_bad_lap_doesnt_change_the_pace() -> None:
    laps = [(n, 90_000 + 150 * n + (3000 if n == 6 else 0)) for n in range(1, 11)]
    assert pace(laps) == pytest.approx(0.15, abs=0.001)


def test_laps_that_dont_count_take_their_time_too() -> None:
    assert pace([(n, 90_000 + 100 * n) for n in (1, 2, 5, 9)]) == 0.1


# ---------------------------------------------------------------- tyres


def four(psi: float, mid: float) -> dict[str, tuple[float, ...]]:
    return {"psi": (psi,) * 4, "in_c": (mid + 5,) * 4, "mid_c": (mid,) * 4, "out_c": (None,) * 4}


def test_the_tyres_against_the_middle_of_the_best_laps() -> None:
    """R8.6, and the number of R8.11."""
    best = [TyreLap(90_000 + i, four(psi, mid))
            for i, (psi, mid) in enumerate([(26, 80), (25, 90), (27.04, 82), (24, 81)])]
    tyre = against_best(four(27.66, 97.0), best)[0]
    assert tyre.laps == 4
    assert (tyre.psi.lap, tyre.psi.best, tyre.psi.diff) == (27.7, 25.5, 2.2)
    assert (tyre.mid_c.lap, tyre.mid_c.best, tyre.mid_c.diff) == (97, 81.5, 15.5)
    assert (tyre.out_c.lap, tyre.out_c.best, tyre.out_c.diff) == (None,) * 3
    few = against_best(four(27.66, 97.0), best[:2])[3]
    assert (few.laps, few.psi.lap, few.psi.best, few.psi.diff) == (2, 27.7, None, None)


# ---------------------------------------------------------------- during a drive


def test_the_coach_after_each_lap(seat: Seat) -> None:
    """R8.1, R8.3, R8.5, R8.8: the whole message, and the numbers of the Lap page."""
    seat.recording.drive(5)
    assert seat.said() is None  # no lap has ended

    first = seat.lap()
    assert first | {"tyre": None, "tyres": None} == {
        "lap": 1, "reference": None, "differs": [], "why_none": "no_reference", "zones": None,
        "lost": [], "best": None, "pace_s": None, "pace_laps": 1, "tyre": None, "tyres": None}

    said = seat.lap(MIXED)
    assert (said["lap"], said["reference"], said["why_none"]) == (2, "lap 1 of this drive", None)
    assert said["differs"] == ["tyre age: 0 laps, now 1 lap"]
    assert [c["name"] for c in said["lost"]] == ["Esses 9", "Hairpin", None]
    assert [c["zone"] for c in said["lost"]] == [3, 1, 5]
    assert [c["loss_ms"] for c in said["lost"]] == pytest.approx([250, 120, 60], abs=3)
    worst = said["lost"][0]
    assert worst["brake_m"] == pytest.approx(10, abs=2)
    assert worst["slowest_kph"] == pytest.approx(5, abs=2)
    assert worst["throttle_m"] == pytest.approx(-20, abs=2)
    assert said["best"]["name"] == "Esses 1"

    ingest(seat.page.paths)
    assert without_names(said) == on_the_lap_page(seat.page.paths, 2, LapRef(str(UID), 1))


def test_a_new_best_lap_is_compared_with_the_one_before(seat: Seat) -> None:
    """The reference is the lap that was it during the lap, and the zones are those of the new
    best lap, as on the Lap page."""
    seat.lap(Shape({1: 200}))
    faster = Shape({2: -90, 4: 35}, slow=(500, 1012, 1500, 1990, 2500))
    said = seat.lap(faster)
    assert (said["reference"], said["why_none"]) == ("lap 1 of this drive", None)
    assert said["lost"] == [] or said["lost"][0]["zone"] == 4
    assert said["best"]["zone"] == 1
    ingest(seat.page.paths)
    assert zones.drive_zones(seat.page.paths, str(UID))["defined_by"]["lap_number"] == 2
    assert without_names(said) == on_the_lap_page(seat.page.paths, 2, LapRef(str(UID), 1))

    said = seat.lap(Shape({3: 300}))
    assert said["reference"] == "lap 2 of this drive"
    ingest(seat.page.paths)
    assert without_names(said) == on_the_lap_page(seat.page.paths, 3, LapRef(str(UID), 2))


def earlier_drive(folder: Path, *shapes: Shape, uid: str = "6001", **options) -> Page:
    page = Page(folder)
    with Coached(page.paths, uid=uid, **options) as d:
        for shape in shapes:
            d.lap(shape)
        d.drive(0.2)
    ingest(page.paths)
    return page


def test_an_earlier_drive_gives_the_reference_and_the_zones(tmp_path: Path) -> None:
    earlier_drive(tmp_path, USUAL, Shape({1: -400}, slow=(520, 1000, 1500, 2000, 2490)))
    seat = Seat(tmp_path)
    try:
        said = seat.lap(MIXED)  # from the first lap on, if it counts
        assert said["reference"].startswith("lap 2 on ") and said["why_none"] is None
        assert said["lost"][0]["at_m"] == pytest.approx(520, abs=2)
        ingest(seat.page.paths)
        assert without_names(said) == on_the_lap_page(seat.page.paths, 1, LapRef("6001", 2))

        # The recorder was started again, and the library has the drive already. Its own laps
        # there change nothing, and neither does a deleted reference that was read before.
        said = seat.lap(Shape({5: 80}))
        assert said["reference"] == "lap 1 of this drive"
        ingest(seat.page.paths)
        assert without_names(said) == on_the_lap_page(seat.page.paths, 2, LapRef(str(UID), 1))
    finally:
        seat.close()


def test_the_reference_was_deleted_meanwhile(tmp_path: Path) -> None:
    page = earlier_drive(tmp_path, USUAL)
    seat = Seat(tmp_path)
    try:
        seat.recording.drive(3)
        seat.said()
        shutil.rmtree(layout.session_dir(page.paths, "6001"))
        assert seat.lap(MIXED)["why_none"] == "no_reference"
        assert seat.page.hub._trouble.count == 0
    finally:
        seat.close()


def test_why_there_is_no_advice(seat: Seat) -> None:
    """R8.5. The lap's own reason comes first: without a reference, the lap becomes it."""
    d = seat.recording
    d.game.set(tyres_out=4)
    d.drive(1)
    d.game.set(tyres_out=0)
    assert seat.lap()["why_none"] == "off_track"
    assert seat.lap()["why_none"] == "no_reference"
    d.pit = (False, True)
    d.drive(1)
    d.pit = (False, False)
    said = seat.lap()
    assert (said["why_none"], said["reference"]) == ("pit", "lap 2 of this drive")
    assert said["lost"] == [] and said["best"] is None and said["tyres"] is None
    d.game.set(tyres_out=4)
    d.drive(1)
    d.game.set(tyres_out=0)
    said = seat.lap(MIXED)
    assert (said["why_none"], said["lost"]) == ("off_track", [])
    assert said["tyres"] is not None  # facts, and no advice
    d.drive(3)
    d.drive(2, record=False)
    said = seat.lap(MIXED)
    assert (said["why_none"], said["lost"], said["tyres"]) == ("incomplete", [], None)
    assert seat.lap(MIXED)["why_none"] is None


def test_a_lap_that_counts_can_have_a_gap(seat: Seat) -> None:
    """Half a second without a copy is 60 m. It matters where a zone begins, and at the line."""
    seat.lap()
    for seconds, missing, hides in ((5.8, 0.5, True), (23.45, 0.6, True), (23.4, 0.5, False)):
        seat.recording.drive(seconds)
        seat.recording.drive(missing, record=False)
        if seconds + missing < 24:
            seat.recording.drive_lap()
        said = seat.said()
        assert seat.page.message("laps")[-1]["counts"] is True
        assert (said["why_none"], said["zones"]) == (("incomplete", None) if hides else (None, 5))
        assert said["lost"] == []
    assert seat.lap(MIXED)["why_none"] is None


def test_the_first_lap_of_a_race_gets_no_advice(tmp_path: Path) -> None:
    """It begins standing, so its loss says nothing. Also with a reference from before."""
    earlier_drive(tmp_path, USUAL)
    seat = Seat(tmp_path, shows=RACE)
    try:
        said = seat.lap(MIXED)
        assert said["reference"].startswith("lap 1 on ")
        assert (said["why_none"], said["lost"]) == ("first_lap", [])
        assert seat.lap(MIXED)["why_none"] is None
    finally:
        seat.close()


def test_laps_that_nobody_saw(seat: Seat) -> None:
    seat.lap()
    seat.recording.drive(3)
    seat.recording.restart_recorder(60)
    said = seat.lap()
    assert said["why_none"] == "incomplete" and said["lap"] == seat.page.message("laps")[-1]["lap"]


def test_names_come_when_the_files_are_read(tmp_path: Path) -> None:
    seat = Seat(tmp_path)
    go = threading.Event()
    seat.page.hub._ac._load_circuit = lambda *_: go.wait(20) and NAMED
    try:
        for shape in (USUAL, MIXED):
            seat.recording.lap(shape)
        records = records_of(seat.recording)
        seat.page.play(records)
        while seat.page.hub._ac.drive.coach.working:
            time.sleep(0.005)
            seat.page.turn(0)
        assert [c["name"] for c in seat.page.message("coach")["lost"]] == [None] * 3
        go.set()
        seat.page.settle()
        assert [c["name"] for c in seat.page.message("coach")["lost"]] == [
            "Esses 9", "Hairpin", None]
    finally:
        seat.close()


def test_a_circuit_without_names(tmp_path: Path) -> None:
    seat = Seat(tmp_path, NOTHING)
    try:
        seat.lap()
        said = seat.lap(MIXED)
        assert [(c["name"], c["zone"], c["at_m"]) for c in said["lost"]] == [
            (None, 3, pytest.approx(1500, abs=2)), (None, 1, pytest.approx(500, abs=2)),
            (None, 5, pytest.approx(2500, abs=2))]
    finally:
        seat.close()


# ---------------------------------------------------------------- pace and tyres of a drive


def change_tyres(seat: Seat, name: str) -> dict:
    """A lap with a stop on its way, and new tyres after it."""
    d = seat.recording
    d.drive(3)
    d.pit = (True, True)
    d.drive(1)
    d.game.set(tyre_compound=name, tyre_wear=[99.0] * 4)
    d.drive(1)
    d.pit = (False, False)
    return seat.lap()


def test_the_pace_begins_again_with_new_tyres(seat: Seat) -> None:
    """R8.7."""
    for n in range(4):
        said = seat.lap(Shape({1: 150 * n}))
        assert (said["pace_s"], said["pace_laps"]) == (None if n < 3 else 0.15, n + 1)
    said = change_tyres(seat, "Other (O)")
    assert said["why_none"] == "pit" and said["pace_s"] == 0.15
    for n in range(4):
        said = seat.lap()
        assert (said["pace_s"], said["pace_laps"]) == (None if n < 3 else 0, n + 1)


def test_the_tyres_of_a_drive_against_its_best_laps(seat: Seat) -> None:
    """R8.6 and R8.11: as calculated by hand, and as the library gives them afterwards."""
    d = seat.recording
    for lap, (psi, slower) in enumerate([(24, 300), (25, 0), (26, 100)], 1):
        d.tyres(psi)
        said = seat.lap(Shape({1: slower}))
        assert said["tyre"] == "Test tyre (TT)"
        left = said["tyres"][0]
        assert (left["laps"], left["psi"]["lap"]) == (lap, pytest.approx(psi, abs=0.1))
        if lap < 3:
            assert left["psi"]["best"] is left["psi"]["diff"] is left["mid_c"]["best"] is None
    assert left["psi"]["best"] == pytest.approx(25, abs=0.1)

    d.tyres(28, 97)
    said = seat.lap(Shape({1: 900}))  # the best three are in the middle still
    rear = said["tyres"][3]
    assert set(rear) == {"laps", "psi", "in_c", "mid_c", "out_c"} and rear["laps"] == 4
    assert rear["psi"] == {"lap": 31.0, "best": pytest.approx(28.5, abs=0.1),
                           "diff": pytest.approx(2.5, abs=0.1)}
    assert rear["mid_c"] == {"lap": 100.0, "best": pytest.approx(83, abs=0.1),
                             "diff": pytest.approx(17, abs=0.1)}
    assert (rear["in_c"]["lap"], rear["out_c"]["lap"]) == (105, 95)

    ingest(seat.page.paths)
    rows = car.lap_car(seat.page.paths, str(UID))[:4]
    for wheel, tyre in zip(("fl", "fr", "rl", "rr"), said["tyres"], strict=True):
        for name, column in (("psi", "pressure_avg"), ("in_c", "tyre_surface_in_avg"),
                             ("mid_c", "tyre_surface_avg"), ("out_c", "tyre_surface_out_avg")):
            values = [row[f"{column}_{wheel}"] for row in rows]
            lap, best = round(values[3], 1), round(median(values), 1)
            assert tyre[name] == {"lap": lap, "best": best, "diff": round(lap - best, 1)}


def test_only_laps_with_the_same_tyre_are_the_best_ones(seat: Seat) -> None:
    d = seat.recording
    for n in range(3):
        d.tyres(25 + n)
        assert seat.lap()["tyres"][0]["laps"] == n + 1
    said = change_tyres(seat, "Other (O)")
    assert said["tyres"] is None and said["tyre"] == "Test tyre (TT)"
    said = seat.lap()
    assert (said["tyre"], said["tyres"][0]["laps"], said["tyres"][0]["psi"]["best"]) == (
        "Other (O)", 1, None)
    change_tyres(seat, "Test tyre (TT)")
    assert seat.lap()["tyres"][0]["laps"] == 4


def test_the_best_laps_of_earlier_drives(tmp_path: Path) -> None:
    """The same circuit, car and tyre. The five fastest, from all drives."""
    page = Page(tmp_path)
    with Coached(page.paths, uid="6001") as d:
        for n, psi in enumerate((20, 21, 22, 23)):
            d.tyres(psi)
            d.lap(Shape({1: 100 * n}))
        d.drive(0.2)
    others = (
        {"uid": "6002", "car": "rdc_other_car"}, {"uid": "6003", "layout": "short"},
        {"uid": "6004", "shows": {"tyre_compound": "Other (O)"}},
    )
    for other in others:
        with Coached(page.paths, **other) as d:
            d.tyres(50)
            d.lap(Shape({1: -500}))
            d.drive(0.2)
    ingest(page.paths)
    seat = Seat(tmp_path)
    try:
        for n, best in ((1, 22.0), (2, 22.0)):
            seat.recording.tyres(30)
            left = seat.lap(Shape({1: 150 + n}))["tyres"][0]
            # 20, 21, 22 and 30, and then 20, 21, 30, 30 and 22: 23 is too slow
            assert left["laps"] == 5
            assert left["psi"]["best"] == pytest.approx(best, abs=0.1)
        ingest(page.paths)
        assert seat.lap(Shape({1: 900}))["tyres"][0]["psi"]["best"] == pytest.approx(22, abs=0.1)
    finally:
        seat.close()


def test_a_car_without_values_of_the_tyres(tmp_path: Path) -> None:
    """A value that never moves isn't simulated. It isn't 0, and not the value either."""
    seat = Seat(tmp_path)
    try:
        for _ in range(3):
            said = seat.lap()
        nothing = {"lap": None, "best": None, "diff": None}
        assert said["tyres"] == [
            {"laps": 3, "psi": nothing, "in_c": nothing, "mid_c": nothing, "out_c": nothing}] * 4
    finally:
        seat.close()


# ---------------------------------------------------------------- threads


def worked_on(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    laps, answer = [], module.LapCoach._answer

    def remember(self, work):
        laps.append(work.said.lap)
        return answer(self, work)

    monkeypatch.setattr(module.LapCoach, "_answer", remember)
    return laps


def test_a_page_opened_later_works_on_the_last_lap_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R3.8 for the coach, also after the finish of a race."""
    seat = Seat(tmp_path, shows=RACE | {"number_of_laps": 6})
    try:
        for n, shape in enumerate((USUAL, Shape({1: 90}), USUAL, MIXED, Shape({2: 40}))):
            seat.recording.tyres(25 + n)
            seat.lap(shape)
        seat.recording.drive(2)
        wanted = seat.said()
        laps = worked_on(monkeypatch)
        later = Page(tmp_path, NAMED)
        later.play(records_of(seat.recording)[-10:])
        assert later.hub._ac.reading
        later.settle()
        assert later.message("coach") == wanted and wanted["lap"] == 5
        assert laps == [5]

        seat.lap(MIXED)
        seat.recording.drive(3)  # after the finish
        wanted = seat.said()
        assert seat.page.message("race")["finished"] and wanted["lap"] == 6
        laps.clear()
        later = Page(tmp_path, NAMED)
        later.play(records_of(seat.recording)[-10:])
        later.settle()
        assert later.message("coach") == wanted and wanted["lost"] and laps == [6]
    finally:
        seat.close()


def test_nothing_waits_for_the_coach(seat: Seat, monkeypatch: pytest.MonkeyPatch) -> None:
    """The other messages go on, and an answer about an older lap isn't told."""
    go, answer, laps = threading.Event(), module.LapCoach._answer, []

    def slowly(self, work):
        laps.append(work.said.lap)
        go.wait(20)
        return answer(self, work)

    seat.lap()
    monkeypatch.setattr(module.LapCoach, "_answer", slowly)
    for shape in (MIXED, Shape({2: 99})):
        seat.recording.lap(shape)
    seat.recording.drive(0.2)
    records = records_of(seat.recording)
    seat.page.play(records[seat.played :])
    seat.played = len(records)
    assert seat.page.message("coach")["lap"] == 1
    assert seat.page.message("fast")["lap"] == 4 and len(seat.page.message("laps")) == 3
    before = seat.page.hub._ac.drive.coach.changes
    go.set()
    seat.page.settle()
    assert seat.page.message("coach")["lap"] == 3 and laps == [2, 3]
    assert seat.page.hub._ac.drive.coach.changes == before + 1


@pytest.mark.parametrize("where", ["_keep", "_answer"])
def test_if_the_coach_fails_the_page_goes_on(
    seat: Seat, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    seat.lap()
    with monkeypatch.context() as broken:
        broken.setattr(module.LapCoach, where, lambda *_: 1 / 0)
        assert seat.lap(MIXED) is None  # and not what was said about the lap before
        assert seat.page.hub._trouble.count == 1 and len(seat.page.message("laps")) == 2
    assert seat.lap(MIXED)["why_none"] is None


def test_a_new_drive_begins_without_a_coach(seat: Seat) -> None:
    seat.lap()
    assert seat.lap(MIXED)["lost"]
    with Coached(seat.page.paths, uid="7002", files=settings()) as d:
        d.drive(1)
        seat.page.began = seat.page.now
        seat.page.play(records_of(d))
        seat.page.settle()
    assert seat.page.message("drive")["uid"] == "7002" and seat.page.message("coach") is None


def test_nothing_else_is_said(seat: Seat) -> None:
    """R8.9 and R8.10: no locked or spinning wheels, no limit of the steering, no strategy, and
    no word about what is right."""
    seat.lap()
    said = seat.lap(MIXED)
    assert set(said) == {"lap", "reference", "differs", "why_none", "zones", "lost", "best",
                         "pace_s", "pace_laps", "tyre", "tyres"}
    assert set(said["lost"][0]) == {"zone", "name", "at_m", "from_m", "to_m", "loss_ms",
                                    "brake_m", "slowest_kph", "throttle_m"}
