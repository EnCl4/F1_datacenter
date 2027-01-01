"""Assetto Corsa parsers (packet format 1, a number that no game uses).

Importing this package registers the parsers into
:data:`rdc.wire.registry.default_registry`, and checks their sizes, as for F1 23. The bytes
after the header are copies of the game's shared memory, and of its settings files.

The sizes below are those of the areas in the recorded test drive of version 1.16.4.
"""

from __future__ import annotations

from rdc.wire.ac.copy import Copy, CopyCodec
from rdc.wire.ac.graphics import Graphics
from rdc.wire.ac.physics import Physics
from rdc.wire.ac.settings import FileCodec, SavedFile
from rdc.wire.ac.static import StateCodec, Static

CODECS = (StateCodec, CopyCodec, FileCodec)

#: Sizes of the areas in the test drive, for the contract test.
OBSERVED_AREA_SIZES = {"physics": 592, "graphics": 304, "static": 684}

__all__ = [
    "CODECS",
    "OBSERVED_AREA_SIZES",
    "Copy",
    "CopyCodec",
    "FileCodec",
    "Graphics",
    "Physics",
    "SavedFile",
    "StateCodec",
    "Static",
]
