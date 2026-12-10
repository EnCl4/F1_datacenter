"""Render the wheel serial contract with its worked example bytes filled in.

The contract page (specs/004-live-wheel-feed/contracts/serial-protocol.md) carries a
placeholder line where the example frame's bytes belong. The bytes come from the real
encoder, never from a hand-typed copy, so the published document cannot disagree with
what the PC sends. ``write`` produces docs/wheel-protocol.md for the firmware team.
"""

from __future__ import annotations

from pathlib import Path

from f1dc.live.frames import EXAMPLE_FAST, EXAMPLE_SEQ, encode

_MARKER = "EXAMPLE-BYTES"
_BYTES_PER_LINE = 16
_CONTRACT = (
    Path(__file__).resolve().parents[3]
    / "specs"
    / "004-live-wheel-feed"
    / "contracts"
    / "serial-protocol.md"
)


def example_hex() -> str:
    """The worked example frame as uppercase hex, 16 bytes per line."""
    raw = encode(EXAMPLE_FAST, EXAMPLE_SEQ)
    lines = [
        " ".join(f"{b:02X}" for b in raw[i : i + _BYTES_PER_LINE])
        for i in range(0, len(raw), _BYTES_PER_LINE)
    ]
    return "\n".join(lines)


def render() -> str:
    """The contract text with the EXAMPLE-BYTES comment replaced by the example."""
    text = _CONTRACT.read_text(encoding="utf-8")
    lines = text.split("\n")
    matches = [i for i, line in enumerate(lines) if _MARKER in line]
    if len(matches) != 1:
        raise ValueError(f"expected one {_MARKER} marker in {_CONTRACT}, found {len(matches)}")
    frame_len = len(encode(EXAMPLE_FAST, EXAMPLE_SEQ))
    block = [
        "```text",
        *example_hex().split("\n"),
        "```",
        "",
        f"Example FAST frame, SEQ {EXAMPLE_SEQ}: {frame_len} bytes, as sent by the PC.",
    ]
    lines[matches[0] : matches[0] + 1] = block
    return "\n".join(lines)


def write(path: Path | str) -> None:
    """Write render() to ``path``, creating no directories."""
    Path(path).write_text(render(), encoding="utf-8", newline="\n")
