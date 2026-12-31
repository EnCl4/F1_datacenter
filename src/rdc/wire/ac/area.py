"""What the three areas of Assetto Corsa's shared memory have in common.

The areas are plain C structures of 4-byte numbers and UTF-16 texts, aligned as the
compiler did it. So they are declared as ``ctypes`` structures instead of ``struct``
formats: the padding after a text comes by itself, every field has a name and an offset
that a test can compare, and 60 fields aren't unpacked when a caller needs three.
"""

from __future__ import annotations

import ctypes
from typing import Self

Int = ctypes.c_int32
Float = ctypes.c_float

#: One value for each wheel: front left, front right, rear left, rear right. Not the order
#: of F1 23, which starts at the rear.
Wheels = Float * 4
Vector = Float * 3


def text_type(length: int) -> type[ctypes.Array]:
    """A UTF-16 text of fixed length. Not ``c_wchar``, which has 4 bytes on other systems."""
    return ctypes.c_uint16 * length


class Area(ctypes.LittleEndianStructure):
    """Base of the areas. An instance is a copy: it doesn't refer to the bytes it came from."""

    @classmethod
    def parse(cls, buf: bytes | memoryview) -> Self:
        """Read an area. Another size means another layout, so it's refused."""
        if len(buf) != ctypes.sizeof(cls):
            raise ValueError(
                f"{cls.__name__}: {len(buf)} bytes, but this layout has {ctypes.sizeof(cls)}"
            )
        return cls.from_buffer_copy(buf)

    def text(self, field: str) -> str:
        """A text up to its end mark. What follows the mark is left over from older texts."""
        raw = bytes(getattr(self, field)).decode("utf-16-le", errors="replace")
        return raw.split("\0", 1)[0]
