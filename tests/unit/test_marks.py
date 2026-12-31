"""Which drive is saved and which unwanted (feature 009, design D2 and 5.1).

The rates are the ones measured: about 350 packets per second while driving, at most 23 in
the game's menus, none while paused. Assetto Corsa (feature 012): 62.5 copies per second while
driving, 1 in a pause.
"""

from __future__ import annotations

from rdc.capture.status import GAME_ASSETTO_CORSA, GAME_F1_23
from rdc.launcher.marks import Marks

A, B = "1111", "2222"
STEP = 0.5


class Game:
    """The statuses a recorder would write, one each half second, given to ``marks``."""

    def __init__(self, marks: Marks, since: float = 1000.0) -> None:
        self.marks, self.since = marks, since
        self.now, self.packets, self.uid = 0.0, 0.0, None
        self.game: str | None = None
        """None: a status of a recorder that only knew F1 23."""
        self.last: dict = {}

    def step(self, uid: str | None, per_second: float, steps: int = 1) -> None:
        for _ in range(steps):
            self.now += STEP
            self.packets += per_second * STEP
            self.uid = uid
            session = {"uid": uid} if uid else None
            if session and self.game:
                session["game"] = self.game
            self.last = {
                "state": "recording" if uid else "listening",
                "since": self.since,
                "updated_at": self.since + self.now,
                "packets": round(self.packets),
                "session": session,
            }
            self.marks.status(self.last, self.now)

    def drive(self, uid: str, steps: int = 4) -> None:
        self.step(uid, 350, steps)

    def pause(self, steps: int = 4) -> None:
        self.step(self.uid, 0, steps)

    def menu(self, steps: int = 4) -> None:
        self.step(self.uid, 23, steps)

    def press(self) -> None:
        self.marks.press(self.now + 0.1)

    def restart(self) -> None:
        """A recorder that is started again counts from 0."""
        self.since += 100
        self.packets = 0


def game() -> tuple[Marks, Game]:
    marks = Marks()
    return marks, Game(marks)


def test_saving_is_on_and_nothing_is_marked_at_the_start() -> None:
    marks = Marks()
    assert marks.saving
    assert marks.unwanted == frozenset()
    assert marks.drive is None
    assert not marks.arrives(0.0)


def test_a_drive_with_saving_on_is_saved() -> None:
    marks, g = game()
    g.drive(A)
    assert marks.arrives(g.now)
    assert marks.mark(A) is True
    assert marks.unwanted == frozenset()


def test_turning_off_while_driving_marks_the_drive_at_once() -> None:
    marks, g = game()
    g.drive(A)
    g.press()
    assert not marks.saving
    assert marks.mark(A) is False
    assert marks.unwanted == {A}


def test_turning_off_and_on_again_while_driving() -> None:
    marks, g = game()
    g.drive(A)
    g.press()
    g.drive(A)
    g.press()
    assert marks.mark(A) is True


def test_pause_and_go_on() -> None:
    marks, g = game()
    g.drive(A)
    g.pause()
    assert not marks.arrives(g.now)
    g.press()  # only the position changes
    assert marks.mark(A) is True
    g.pause()
    assert marks.mark(A) is True
    g.drive(A, 1)
    assert marks.mark(A) is False


def test_pause_saving_off_back_to_the_menu_without_going_on() -> None:
    marks, g = game()
    g.drive(A)
    g.pause()
    g.press()
    g.menu(20)
    assert marks.mark(A) is True
    assert marks.unwanted == frozenset()
    g.drive(B)  # the next one takes the position
    assert marks.mark(A) is True
    assert marks.mark(B) is False


def test_saving_on_after_the_end_saves_the_last_drive() -> None:
    marks, g = game()
    g.press()
    g.drive(A)
    assert marks.mark(A) is False
    g.menu()
    g.press()
    assert marks.saving
    assert marks.mark(A) is True


def test_saving_on_with_no_status_since_the_drive_saves_it() -> None:
    marks, g = game()
    g.press()
    g.drive(A)
    g.restart()
    g.step(None, 0)  # the new recorder listens: no drive named
    g.press()
    assert marks.mark(A) is True


def test_a_drive_that_ends_and_the_next_that_begins_within_one_poll() -> None:
    marks, g = game()
    g.drive(A)
    g.drive(B, 1)
    assert marks.mark(A) is True
    assert marks.mark(B) is True

    marks, g = game()
    g.drive(A)
    g.pause()
    g.press()
    g.drive(B, 1)  # the first status that names B already counts its data
    assert marks.mark(A) is True
    assert marks.mark(B) is False


def test_saving_on_for_the_next_drive_leaves_an_earlier_unwanted_one() -> None:
    marks, g = game()
    g.press()
    g.drive(A)
    g.drive(B)
    g.press()
    assert marks.mark(A) is False
    assert marks.mark(B) is True


def test_the_same_session_again() -> None:
    marks, g = game()
    g.press()
    g.drive(A)
    g.drive(B)
    g.press()
    assert marks.mark(A) is False
    g.step(A, 0)  # back, but nothing arrives: its mark stays
    assert marks.mark(A) is False
    g.drive(A, 2)  # driven on with saving on: the end decides
    assert marks.mark(A) is True


def test_a_status_that_does_not_change_says_nothing_new() -> None:
    marks, g = game()
    g.drive(A)
    for extra in (0.1, 0.5, 1.0):
        marks.status(g.last, g.now + extra)
    assert marks.arrives(g.now + 1.0)  # read between two writes of the recorder
    assert marks.mark(A) is True
    for extra in (2.5, 5.0, 9.0):
        marks.status(g.last, g.now + extra)
    assert not marks.arrives(g.now + 9.0)
    marks.press(g.now + 9.0)
    assert marks.mark(A) is True  # so only the position changes


def test_a_recorder_started_again_keeps_position_and_marks() -> None:
    marks, g = game()
    g.press()
    g.drive(A)
    g.restart()
    g.drive(B, 1)  # its first status: no rate yet
    assert not marks.arrives(g.now)
    assert marks.mark(B) is None
    g.drive(B, 1)
    assert not marks.saving
    assert marks.unwanted == {A, B}


def test_a_recorder_started_again_gives_no_rate_from_the_two_counts() -> None:
    marks, g = game()
    g.drive(A, 2)
    g.since += 100
    g.packets += 10_000  # more than before, but another recorder's count
    g.press()
    g.step(B, 0)
    assert marks.mark(B) is None


def test_a_count_that_went_down_gives_no_rate() -> None:
    marks, g = game()
    g.drive(A)
    g.packets = 0
    g.step(B, 100)
    assert not marks.arrives(g.now)
    assert marks.mark(B) is None


def test_the_first_status_alone_marks_nothing() -> None:
    marks, g = game()
    g.press()
    g.drive(A, 1)
    assert marks.mark(A) is None
    assert marks.unwanted == frozenset()


def test_the_limit_is_100_packets_per_second() -> None:
    marks, g = game()
    g.press()
    g.step(A, 98, 4)
    assert marks.mark(A) is None
    g.step(A, 100, 1)
    assert marks.mark(A) is False


def test_stopped_error_and_broken_statuses_are_ignored() -> None:
    marks, g = game()
    g.drive(A)
    for status in (
        {"state": "stopped", "since": None, "session": None},
        {"state": "error", "since": None, "session": None, "packets": 0, "updated_at": 2000.0},
        {"state": "recording"},
        {"state": "recording", "updated_at": "x", "packets": None, "session": {"uid": B}},
        {},
    ):
        marks.status(status, g.now)
    assert marks.drive == A
    assert marks.arrives(g.now)
    assert marks.mark(A) is True
    assert marks.mark(B) is None


def test_listening_names_no_drive() -> None:
    marks, g = game()
    g.drive(A)
    g.step(None, 0)
    assert marks.drive is None
    assert marks.mark(A) is True


# ---------------------------------------------------------------- each game has its own limit


def ac() -> tuple[Marks, Game]:
    marks, g = game()
    g.game = GAME_ASSETTO_CORSA
    return marks, g


def test_a_drive_of_assetto_corsa_is_marked_at_its_rate() -> None:
    marks, g = ac()
    g.press()
    g.step(A, 62.5, 4)
    assert marks.arrives(g.now)
    assert marks.mark(A) is False
    g.step(A, 1)
    g.press()  # on again, in a pause
    assert marks.mark(A) is True


def test_a_paused_drive_of_assetto_corsa_is_not_marked() -> None:
    """Not by its own copies, nor with F1 23 in its menus at the same time."""
    marks, g = ac()
    g.step(A, 62.5, 4)
    for per_second in (1, 2, 25):
        g.step(A, per_second, 4)
        assert not marks.arrives(g.now)
    g.press()  # only the position changes
    assert marks.mark(A) is True
    g.step(A, 62.5, 1)
    assert marks.mark(A) is False


def test_the_limit_of_assetto_corsa_is_40_copies_per_second() -> None:
    marks, g = ac()
    g.press()
    g.step(A, 38, 4)
    assert marks.mark(A) is None
    g.step(A, 40, 1)
    assert marks.mark(A) is False


def test_the_limit_of_f1_23_did_not_move_with_it() -> None:
    marks, g = game()
    g.game = GAME_F1_23
    g.press()
    g.step(A, 62.5, 4)
    assert marks.mark(A) is None
    g.step(A, 100, 1)
    assert marks.mark(A) is False


def test_the_limit_follows_the_game_of_the_drive_that_is_named() -> None:
    marks, g = game()
    g.drive(A)
    g.pause()
    g.press()
    g.game = GAME_ASSETTO_CORSA
    g.step(B, 62.5, 2)
    assert (marks.mark(A), marks.mark(B)) == (True, False)
