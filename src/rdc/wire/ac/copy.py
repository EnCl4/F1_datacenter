"""One copy: the physics and the graphics area, read together."""

from __future__ import annotations

import ctypes
import struct
from typing import NamedTuple

from rdc.wire.ac.graphics import Graphics
from rdc.wire.ac.physics import Physics
from rdc.wire.base import PacketCodec
from rdc.wire.header import AC_COPY, AC_FORMAT, HEADER_SIZE
from rdc.wire.registry import register

#: The sizes of both areas, before their bytes.
SIZES = struct.Struct("<HH")


class Copy(NamedTuple):
    physics: Physics
    graphics: Graphics


@register
class CopyCodec(PacketCodec):
    packet_format = AC_FORMAT
    packet_id = AC_COPY
    wire_size = 929
    name = "AcCopy"

    @classmethod
    def computed_size(cls) -> int:
        return HEADER_SIZE + SIZES.size + ctypes.sizeof(Physics) + ctypes.sizeof(Graphics)

    @classmethod
    def decode(cls, buf: bytes | memoryview) -> Copy:
        """Raises ``ValueError`` if an area doesn't have the size of this layout."""
        body = memoryview(buf)[HEADER_SIZE:]
        if len(body) < SIZES.size:
            raise ValueError(f"a copy of {len(body)} bytes is too short")
        physics_size, graphics_size = SIZES.unpack_from(body)
        areas = body[SIZES.size :]
        if len(areas) != physics_size + graphics_size:
            raise ValueError(
                f"a copy has {len(areas)} bytes, but names {physics_size} and {graphics_size}"
            )
        return Copy(Physics.parse(areas[:physics_size]), Graphics.parse(areas[physics_size:]))
