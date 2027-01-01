"""Render the wheel serial contract with the bytes of its examples filled in.

The contract page (specs/004-live-wheel-feed/contracts/serial-protocol.md) carries a
placeholder line where the bytes of each example belong. The bytes come from the real
encoder, never from a hand-typed copy, so the published document cannot disagree with
what the PC sends. ``write`` produces docs/wheel-protocol.md for the firmware team.
"""

from __future__ import annotations

from pathlib import Path

from rdc.live.frames import (
    EXAMPLE_FAST,
    EXAMPLE_SEQ,
    EXAMPLE_SESSION,
    FastFrame,
    SessionFrame,
    encode,
)

#: The word in the placeholder line -> the name of the frame, and the frame.
_EXAMPLES = {
    "EXAMPLE-BYTES": ("FAST", EXAMPLE_FAST),
    "EXAMPLE-SESSION": ("SESSION", EXAMPLE_SESSION),
}
_BYTES_PER_LINE = 16
_CONTRACT = (
    Path(__file__).resolve().parents[3]
    / "specs"
    / "004-live-wheel-feed"
    / "contracts"
    / "serial-protocol.md"
)


def example_hex(frame: FastFrame | SessionFrame = EXAMPLE_FAST) -> str:
    """An example frame as uppercase hex, 16 bytes per line."""
    raw = encode(frame, EXAMPLE_SEQ)
    lines = [
        " ".join(f"{b:02X}" for b in raw[i : i + _BYTES_PER_LINE])
        for i in range(0, len(raw), _BYTES_PER_LINE)
    ]
    return "\n".join(lines)


def render() -> str:
    """The contract text with the placeholder of each example replaced by its bytes."""
    lines = _CONTRACT.read_text(encoding="utf-8").split("\n")
    for marker, (name, frame) in _EXAMPLES.items():
        matches = [i for i, line in enumerate(lines) if marker in line]
        if len(matches) != 1:
            raise ValueError(f"expected one {marker} marker in {_CONTRACT}, found {len(matches)}")
        size = len(encode(frame, EXAMPLE_SEQ))
        lines[matches[0] : matches[0] + 1] = [
            "```text",
            *example_hex(frame).split("\n"),
            "```",
            "",
            f"Example {name} frame, SEQ {EXAMPLE_SEQ}: {size} bytes, as sent by the PC.",
        ]
    return "\n".join(lines)


def write(path: Path | str) -> None:
    """Write render() to ``path``, creating no directories."""
    Path(path).write_text(render(), encoding="utf-8", newline="\n")
