"""Feature 013 -- which game the wheel shows: design 5.3, and wheel-interface.md, section 6."""

from __future__ import annotations

from itertools import pairwise

import pytest

from rdc.live.engine import LiveEngine
from rdc.live.frames import TYPE_CAR, TYPE_FAST, TYPE_SESSION
from rdc.live.service import FrameScheduler
from rdc.live.switch import F1_FORMAT, GameSwitch, all_games
from rdc.wire.ac.graphics import STATUS_LIVE, STATUS_PAUSE
from rdc.wire.header import AC_FORMAT
from tests import live_packets as make
from tests.live_two_games import (
    MadeUpAc,
    TwoGames,
    ac_copy,
    ac_state,
    check_rules,
    game_of,
)


@pytest.fixture
def both() -> TwoGames:
    return TwoGames()


def games_in(frames: list) -> set[int | None]:
    return {game_of(kind, frame) for _, kind, frame in frames}


def first(frames: list, kind: int, game: int | None) -> float:
    return next(at for at, k, f in frames if k == kind and game_of(k, f) == game)


# ---------------------------------------------------------------- one game


def test_nobody_drives(both: TwoGames) -> None:
    frames = both.run(3)
    assert games_in(frames) == {None}
    assert {kind for _, kind, _ in frames} == {TYPE_FAST, TYPE_SESSION}


def test_assetto_corsa_begins_with_session_then_fast_then_car(both: TwoGames) -> None:
    both.run(1)
    frames = both.run(2, ac=STATUS_LIVE)
    assert check_rules(both.frames) == [1]
    active = [kind for _, kind, f in frames if f.session_active]
    assert active[:3] == [TYPE_SESSION, TYPE_FAST, TYPE_CAR]
    assert active.count(TYPE_FAST) >= 50


def test_it_also_begins_so_if_the_wheel_got_nothing_before(both: TwoGames) -> None:
    both.run(1, ac=STATUS_LIVE)
    assert check_rules(both.frames) == [1]


def test_a_new_drive_of_the_same_game_begins_with_session(both: TwoGames) -> None:
    both.run(1, ac=STATUS_LIVE)
    both.ac_uid = 2
    frames = both.run(0.5, ac=STATUS_LIVE)  # no state first: the worst case
    assert [kind for _, kind, _ in frames][:2] == [TYPE_SESSION, TYPE_FAST]


def test_f1_23_keeps_its_order(both: TwoGames) -> None:
    """R6.1: the frames are those of the engine alone, at the same moments."""
    alone = TwoGames()
    alone.switch = LiveEngine()
    alone.scheduler = FrameScheduler(alone.switch, alone._sent)
    for games in (both, alone):
        games.run(1)
        games.run(3, f1=True)
        games.run(3)
        games.run(1, f1=True)
    assert both.frames == alone.frames
    assert check_rules(both.frames) == [0]


@pytest.mark.parametrize("game", [0, 1])
def test_the_game_is_told_again_every_two_seconds(both: TwoGames, game: int) -> None:
    """R2.12: a wheel that is switched on later learns it too."""
    drive = {"ac": STATUS_LIVE} if game else {"f1": True}
    frames = both.run(10, **drive)
    times = [at for at, kind, f in frames if kind == TYPE_SESSION and f.session_active]
    assert times[0] - 100 < 0.5 and 110 - times[-1] <= 2.1
    assert all(b - a <= 2.1 for a, b in pairwise(times))


# ---------------------------------------------------------------- pause and end


def test_a_pause_keeps_the_game_and_its_values_get_old(both: TwoGames) -> None:
    """R2.9, and design 5.3: as long as no other game is driven."""
    both.run(1, ac=STATUS_LIVE)
    began = both.now
    frames = both.run(10, ac=STATUS_PAUSE)
    assert games_in(frames) == {1}
    fast = [(at, f.data_age_ms) for at, kind, f in frames if kind == TYPE_FAST]
    assert next(at for at, age in fast if age > 200) - began <= 0.3
    assert all(b >= a for (_, a), (_, b) in pairwise(fast))
    assert fast[-1][1] > 9000
    frames = both.run(1, ac=STATUS_LIVE)
    assert games_in(frames) == {1}
    assert check_rules(both.frames) == [1]


@pytest.mark.parametrize("game", [0, 1])
def test_after_the_game_has_ended_nothing_is_active(both: TwoGames, game: int) -> None:
    """R2.9."""
    both.run(1, **({"ac": STATUS_LIVE} if game else {"f1": True}))
    ended = both.now
    frames = both.run(5)
    assert max(at for at, _, f in frames if f.session_active) - ended <= 2.5
    late = [(kind, f) for at, kind, f in frames if at - ended > 2.5]
    assert {kind for kind, _ in late} == {TYPE_FAST, TYPE_SESSION}


# ---------------------------------------------------------------- two games


def test_from_one_game_to_the_other_and_back_ten_times(both: TwoGames) -> None:
    """R2.10 and R2.12."""
    both.run(3, f1=True)
    for _ in range(10):
        for game, drive in ((1, {"ac": STATUS_LIVE}), (0, {"f1": True})):
            began = both.now
            frames = both.run(5, **drive)
            assert first(frames, TYPE_SESSION, game) - began <= 2.5
            assert first(frames, TYPE_FAST, game) - began <= 2.5
    assert check_rules(both.frames) == [0, 1] * 10 + [0]


@pytest.mark.parametrize("pause_s", [0.5, 30])
def test_the_driven_game_shows_while_the_other_one_is_paused(
    both: TwoGames, pause_s: float
) -> None:
    """R2.11, both ways. F1 23 sends nothing in a pause, Assetto Corsa one copy per second."""
    both.run(3, f1=True)
    both.run(pause_s)
    frames = both.run(5, ac=STATUS_LIVE)
    assert games_in(frames[-50:]) == {1}
    frames = both.run(8, f1=True, ac=STATUS_PAUSE)
    assert games_in(frames[-50:]) == {0}
    both.run(5, f1=True, ac=STATUS_PAUSE)
    frames = both.run(5, ac=STATUS_LIVE)
    assert games_in(frames[-50:]) == {1}
    assert check_rules(both.frames) == [0, 1, 0, 1]


def test_if_both_are_driven_the_first_one_stays(both: TwoGames) -> None:
    for game, drive in ((0, {"f1": True}), (1, {"ac": STATUS_LIVE})):
        both.run(5, **drive)
        frames = both.run(20, f1=True, ac=STATUS_LIVE)
        assert games_in(frames) == {game}
        # Each at its own rate: the records of the other game don't make frames of this one.
        rate = sum(kind == TYPE_FAST for _, kind, _ in frames) / 20
        assert rate == pytest.approx((20, 62.5)[game], rel=0.05)
    assert check_rules(both.frames) == [0, 1]


def test_the_other_game_takes_over_only_after_two_seconds(both: TwoGames) -> None:
    for drive, other in (({"f1": True}, 1), ({"ac": STATUS_LIVE}, 0)):
        both.run(5, **drive)
        both.run(3, f1=True, ac=STATUS_LIVE)
        left = both.now
        frames = both.run(4, **({"ac": STATUS_LIVE} if other else {"f1": True}))
        assert 1.9 <= first(frames, TYPE_FAST, None) - left <= 2.3
        assert 1.9 <= first(frames, TYPE_SESSION, other) - left <= 2.5
    check_rules(both.frames)


def test_after_a_drive_has_ended_the_other_game_still_gets_its_gap(both: TwoGames) -> None:
    both.run(2, ac=STATUS_LIVE)
    both.run(20)
    both.run(2, f1=True)
    both.run(20)
    both.run(2, ac=STATUS_LIVE)
    assert check_rules(both.frames) == [1, 0, 1]


# ---------------------------------------------------------------- which engine gets a record


def test_without_an_engine_records_of_assetto_corsa_do_nothing() -> None:
    """Each engine is registered by itself."""
    only = TwoGames(ac=False)
    only.run(2, f1=True)
    frames = only.run(5, f1=True, ac=STATUS_LIVE)
    assert games_in(frames) == {0}
    frames = only.run(5, ac=STATUS_LIVE)
    late = [f for at, _, f in frames if at > only.now - 2.5]
    assert late and not any(f.session_active for f in late)


def test_each_engine_gets_only_its_own_records() -> None:
    class Listening:
        game, session_changed = 0, False

        def __init__(self) -> None:
            self.got: list[bytes] = []

        def feed(self, payload: bytes, now: float) -> bool:
            self.got.append(payload)
            return True

        def active(self, now: float) -> bool:
            return False

        driving = active

    f1, ac = Listening(), Listening()
    switch = GameSwitch({F1_FORMAT: f1, AC_FORMAT: ac})
    # Another number goes to F1 23, as before: that engine decides what it can read.
    mine = [make.session(1.0), make.header(1, 1.0, format_=2024), b"", b"\1", b"\1\0"]
    its = [ac_state(), ac_copy(1)]
    for payload in mine + its:
        switch.feed(payload, 1.0)
    assert (f1.got, ac.got) == (mine, its)


def test_a_switch_is_made_only_once() -> None:
    engine = LiveEngine()
    switch = all_games(engine)
    assert switch.shown is engine and (switch.game, engine.game) == (0, 0)
    assert all_games(switch) is switch
    assert MadeUpAc().game == 1
