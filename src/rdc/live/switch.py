"""Which game the wheel shows (feature 013, design 4.2 and 5.3).

There is one engine for each game, and each gets only the records of its own game: the first two
bytes of a record name it. ``GameSwitch`` holds the engines and looks like one of them, so the
scheduler, the live service and replay don't know that there are more.

* The game in which the car is driven is shown. It stays until it wasn't driven for 2 s and
  another one is: two open games can't take the wheel from each other.
* A pause changes nothing, as long as no other game is driven.
* Between two games, nobody drives until the wheel was told so with one FAST and one SESSION.
* Each frame comes from one engine, so it never has values of two games.

Like the engines, it has no clock of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Protocol

from rdc.config import Paths
from rdc.live.ac.engine import AcEngine, first_records
from rdc.live.ac.reference import make_provider
from rdc.live.engine import LiveEngine
from rdc.live.frames import CarFrame, FastFrame, SessionFrame
from rdc.wire.header import AC_FORMAT, peek_dispatch

F1_FORMAT = 2023


class Driven(Protocol):
    def driving(self, now: float) -> bool:
        """Whether the car was driven in the last 2 s."""
        ...


def driven_instead[T: Driven](shown: T | None, games: Iterable[T], now: float) -> T | None:
    """The game that takes the place of the shown one (D4), for the wheel and the live page."""
    if shown is not None and shown.driving(now):
        return None
    return next((game for game in games if game is not shown and game.driving(now)), None)


class Engine(Protocol):
    """What makes the frames of one game."""

    game: int
    """The number on the wheel: 0 F1 23, 1 Assetto Corsa."""
    session_changed: bool
    """A SESSION frame is due. ``session_frame`` takes it back."""

    def feed(self, payload: bytes, now: float) -> bool:
        """Take one record. True: send a FAST frame."""
        ...

    def active(self, now: float) -> bool:
        """Whether a drive runs, also in a pause."""
        ...

    def driving(self, now: float) -> bool:
        """Whether the car was driven in the last 2 s. Then the drive is also active."""
        ...

    def fast_frame(self, now: float) -> FastFrame: ...

    def car_frame(self, now: float) -> CarFrame: ...

    def session_frame(self, now: float) -> SessionFrame: ...


class GameSwitch:
    def __init__(self, engines: Mapping[int, Engine]) -> None:
        """Packet format -> engine. The one of F1 23 is always there."""
        self._engines = dict(engines)
        self._f1 = self._engines[F1_FORMAT]
        self.shown: Engine = self._f1
        """Before the first drive it is F1 23, which then says that nobody drives."""
        self._nobody = LiveEngine()  # never gets a packet, so all its frames are inactive
        self._next: Engine | None = None
        """The game that comes after ``_nobody``."""
        self._told: set[str] = set()

    def _engine_of(self, payload: bytes) -> Engine | None:
        key = peek_dispatch(payload)  # None: too short for any game
        if key and key[0] == AC_FORMAT:
            return self._engines.get(AC_FORMAT)
        return self._engines.get(key[0], self._f1) if key else self._f1

    def _choose(self, now: float) -> None:
        if self._next is not None:
            if self._told != {"fast", "session"}:
                return
            self.shown, self._next = self._next, None
        if (engine := driven_instead(self.shown, self._engines.values(), now)) is not None:
            self._next = engine
            self.shown = self._nobody
            self.shown.session_changed = True
            self._told.clear()

    # ------------------------------------------------------------------ as an engine

    @property
    def game(self) -> int:
        return self.shown.game

    @property
    def session_changed(self) -> bool:
        return self.shown.session_changed

    @session_changed.setter
    def session_changed(self, value: bool) -> None:
        self.shown.session_changed = value

    def feed(self, payload: bytes, now: float) -> bool:
        engine = self._engine_of(payload)
        if engine is None:
            return False
        wants_frame = engine.feed(payload, now)
        self._choose(now)
        return wants_frame and engine is self.shown

    def active(self, now: float) -> bool:
        self._choose(now)
        return self.shown.active(now)

    def driving(self, now: float) -> bool:
        self._choose(now)
        return self.shown.driving(now)

    def fast_frame(self, now: float) -> FastFrame:
        self._told.add("fast")
        return self.shown.fast_frame(now)

    def car_frame(self, now: float) -> CarFrame:
        return self.shown.car_frame(now)

    def session_frame(self, now: float) -> SessionFrame:
        self._told.add("session")
        return self.shown.session_frame(now)


def all_games(
    engine: LiveEngine | GameSwitch,
    paths: Paths | None = None,
    *,
    lookup_in_background: bool = False,
) -> GameSwitch:
    """The engines of all games, for the live service and replay, from the one of F1 23. A switch
    stays as it is.

    ``paths``: the data folder, where Assetto Corsa finds earlier laps and the start of a drive
    that began before the live service. Without it, both are left out.
    """
    if isinstance(engine, GameSwitch):
        return engine
    if paths is None:
        ac = AcEngine()
    else:
        ac = AcEngine(
            make_provider(paths),
            lambda uid: first_records(paths, uid),
            lookup_in_background=lookup_in_background,
        )
    return GameSwitch({F1_FORMAT: engine, AC_FORMAT: ac})
