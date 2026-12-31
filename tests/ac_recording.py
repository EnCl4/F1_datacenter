"""Recordings of made-up drives in Assetto Corsa, without the recorder.

The stand-in game drives, and this writes what the recorder would have written: the records of
design 4.2, one copy every 16 ms::

    with AcRecording(paths, uid="7", sectors_ms=(4000, 5000)) as recording:
        recording.drive(20)             # seconds
        recording.game.set(tyres_out=4)
        recording.restart_recorder(away_s=3)
"""

from __future__ import annotations

import itertools
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from rdc.capture.rawlog import RawLogWriter
from rdc.config import Paths
from rdc.wire.ac.copy import SIZES
from rdc.wire.ac.settings import ASSISTS_INI, RACE_INI, UI_CAR, UI_TRACK, pack_file
from rdc.wire.header import AC_COPY, AC_FILE, AC_LAYOUT, AC_STATE, pack_ac_header
from tests.ac_game import AcGame, MadeUpDrive

CAR, CIRCUIT = "rdc_test_car", "rdc_test_circuit"
STEP_S = 0.016
START = datetime(2026, 1, 2, 10, 0, 0, tzinfo=UTC)

ASSISTS = (
    b"[ASSISTS]\r\nABS=0\r\nTRACTION_CONTROL=1\r\nSTABILITY_CONTROL=50\r\nAUTO_SHIFTER=1\r\n"
    b"AUTO_CLUTCH=0\r\nAUTO_BLIP=1\r\nAUTO_BRAKE=0\r\nIDEAL_LINE=1\r\n"
)

_games = itertools.count()


def race_ini(*, cars: int = 1, car: str = CAR, online: int = 0) -> bytes:
    return (
        f"[RACE]\nTRACK={CIRCUIT}\nMODEL={car}\nCARS={cars}\nAI_LEVEL=90\n"
        f"[WEATHER]\nNAME=4_mid_clear\n[REMOTE]\nACTIVE={online}\n"
    ).encode()


def settings(**changed: bytes) -> dict[str, bytes]:
    """The four files of a drive. ``race``, ``assists``, ``car`` and ``track`` replace one."""
    return {
        RACE_INI: changed.get("race", race_ini()),
        ASSISTS_INI: changed.get("assists", ASSISTS),
        UI_CAR: changed.get("car", json.dumps({"name": "Test car GT"}).encode()),
        UI_TRACK: changed.get("track", json.dumps({"name": "Test circuit"}).encode()),
    }


class AcRecording:
    """One drive, and its recordings in the folder of ``paths``."""

    def __init__(
        self,
        paths: Paths,
        uid: str = "7001",
        *,
        files: dict[str, bytes] | None = None,
        memory_layout: int = AC_LAYOUT,
        shows: dict[str, object] | None = None,
        **drive: object,
    ) -> None:
        self.paths = paths
        self.uid = uid
        self.files = settings() if files is None else files
        self.memory_layout = memory_layout
        self.logs: list[Path] = []
        self.pit: tuple[bool, bool] | None = None
        """In the pit box and in the pit lane, whatever the made-up drive says."""
        self.game = AcGame(f"rdc_test_{os.getpid()}_recording_{next(_games)}")
        self.made_up = MadeUpDrive(
            self.game, **{"sectors_ms": (4_000, 5_000, 6_000), "track_length": 1000.0} | drive
        )
        self.game.set(**{"aid_tyre_rate": 1.0} | (shows or {}))  # before the first record
        self._clock_s = 0.0
        self._open()

    def __enter__(self) -> AcRecording:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._log.close()
        self.game.close()

    def _open(self) -> None:
        self._began_s = self._clock_s
        self._left = self.game.graphics.session_time_left
        self._number = 0
        at = START + timedelta(seconds=self._clock_s)
        path = self.paths.raw_dir / f"{at:%Y-%m-%dT%H-%M-%S}_{self.uid}.f1raw"
        self.logs.append(path)
        self._log = RawLogWriter(path, port=0)
        self._log.open()
        self._write(AC_STATE, 0, bytes(self.game.static))
        for name, content in self.files.items():
            self._write(AC_FILE, 0, pack_file(name, content))

    def _write(self, kind: int, number: int, body: bytes) -> None:
        seconds = (self._left - self.game.graphics.session_time_left) / 1000
        header = pack_ac_header(kind, int(self.uid), seconds, number, layout=self.memory_layout)
        self._log.write(header + body, self._clock_s - self._began_s)

    def copy(self) -> None:
        """The values as they are now, as the next copy."""
        if self.pit is not None:
            graphics = self.game.graphics
            graphics.is_in_pit, graphics.is_in_pit_lane = self.pit
        self._number += 1
        physics, graphics = bytes(self.game.physics), bytes(self.game.graphics)
        body = SIZES.pack(len(physics), len(graphics)) + physics + graphics
        self._write(AC_COPY, self._number, body)

    def drive(self, seconds: float, *, record: bool = True) -> None:
        """Without ``record`` the numbers of these copies are used up, so they are missing."""
        for _ in range(round(seconds / STEP_S)):
            self.made_up.advance(STEP_S)
            self._clock_s += STEP_S
            if record:
                self.copy()
            else:
                self._number += 1

    def drive_lap(self) -> None:
        """Until the game shows one more finished lap."""
        done = self.game.graphics.completed_laps
        while self.game.graphics.completed_laps == done:
            self.drive(STEP_S)

    def pause(self, seconds: int) -> None:
        self.made_up.pause()
        for _ in range(seconds):
            self._clock_s += 1
            self._number -= 1  # the number stands still
            self.copy()
        self.made_up.resume()

    def restart_recorder(self, away_s: float) -> None:
        """The game goes on, and a new recording of the same drive starts after ``away_s``."""
        self._log.close()
        self.drive_unseen(away_s)
        self._open()

    def drive_unseen(self, seconds: float) -> None:
        for _ in range(round(seconds / STEP_S)):
            self.made_up.advance(STEP_S)
            self._clock_s += STEP_S
