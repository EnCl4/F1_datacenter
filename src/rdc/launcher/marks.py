"""Which drive of the recorder window is saved, and which unwanted (feature 009, design D2).

No window code: it gets each status and each press, with the time as an argument.

A drive is marked with the button's position only while its data arrives. In the game's menus
the status still names the drive that has ended, and turning saving off there means the next
drive. Turning saving on also marks that last drive, because in doubt a drive is kept. A
drive without a mark is kept too.
"""

from __future__ import annotations

from rdc.capture.status import (
    GAME_ASSETTO_CORSA,
    GAME_F1_23,
    STATE_LISTENING,
    STATE_RECORDING,
)

ARRIVES_PER_S = {GAME_F1_23: 100, GAME_ASSETTO_CORSA: 40}
"""Packets per second, for the game of the drive that the status names.

F1 23, measured: about 350 while driving, at most 23 in menus, none paused. Assetto Corsa: the
recorder takes 62.5 copies per second while driving and 1 in a pause. The status counts both
games together, so 40 is also above a paused drive with F1 23 in its menus."""

QUIET_S = 2.0
"""A status that hasn't changed for this long says nothing about data still arriving. The
recorder writes one every 0.5 s."""


class Marks:
    def __init__(self) -> None:
        self.saving = True
        """The position of the button."""
        self.drive: str | None = None
        """The session the last status named."""
        self._last: str | None = None
        self._saved: dict[str, bool] = {}
        self._seen: tuple[object, float, float] | None = None  # since, updated_at, packets
        self._fast = False
        self._changed_at = 0.0

    def status(self, status: dict, now: float) -> None:
        """A status of this window's recorder. ``now`` is a monotonic time in seconds."""
        if status.get("state") not in (STATE_LISTENING, STATE_RECORDING):
            return  # stopped, broken or unreadable: it says nothing about a drive
        since, at, packets = status.get("since"), status.get("updated_at"), status.get("packets")
        if not isinstance(at, int | float) or not isinstance(packets, int | float):
            return
        session = status.get("session")
        session = session if isinstance(session, dict) else {}
        needed = ARRIVES_PER_S.get(session.get("game"), ARRIVES_PER_S[GAME_F1_23])
        if self._seen is None or since != self._seen[0] or packets < self._seen[2]:
            self._fast = False  # the first one of a recorder: it counts from 0 again
        elif at <= self._seen[1]:
            return  # not written again since the last look
        else:
            self._fast = (packets - self._seen[2]) / (at - self._seen[1]) >= needed
        self._seen, self._changed_at = (since, at, packets), now

        uid = session.get("uid")
        self.drive = None if uid is None else str(uid)
        if self.drive is not None:
            self._last = self.drive
            if self._fast:
                self._saved[self.drive] = self.saving

    def press(self, now: float) -> None:
        self.saving = not self.saving
        if self.saving:
            if self._last is not None:
                self._saved[self._last] = True
        elif self.drive is not None and self.arrives(now):
            self._saved[self.drive] = False

    def arrives(self, now: float) -> bool:
        return self._fast and now - self._changed_at < QUIET_S

    def mark(self, uid: str) -> bool | None:
        """True: saved. False: unwanted. None: never marked, so it is kept."""
        return self._saved.get(uid)

    @property
    def unwanted(self) -> frozenset[str]:
        return frozenset(uid for uid, saved in self._saved.items() if not saved)
