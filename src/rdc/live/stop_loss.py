"""What a stop costs at each circuit in real Formula 1, in seconds (feature 010, D12).

Enzo's choice, 2026-12-28: the page starts with these until the race itself has shown what a
stop costs. The game differs from them by up to a few seconds, so the page names the source.

- Net time lost, 2022-2026 (F1 Chronicle, f1chronicle.com/f1-pit-stop-time-loss-data):
  Spa, Imola, Singapore and Losail.
- All others: time in the pit lane, 2024 (github.com/joconnor21/f1-pit-strategy). It includes
  the time that the same stretch takes on the track, so it is rather too high.

No value was found for Paul Ricard, Portimao, Hockenheim, Sochi, Hanoi and the short layouts.
"""

from __future__ import annotations

from typing import Final

#: track_id -> seconds
PUBLISHED: Final[dict[int, float]] = {
    0: 18.0,  # Melbourne
    2: 22.9,  # Shanghai
    3: 24.8,  # Bahrain
    4: 22.3,  # Catalunya
    5: 24.2,  # Monaco
    6: 24.8,  # Montreal
    7: 29.3,  # Silverstone
    9: 21.8,  # Hungaroring
    10: 18.4,  # Spa
    11: 24.7,  # Monza
    12: 27.9,  # Singapore
    13: 23.4,  # Suzuka
    14: 22.5,  # Abu Dhabi
    15: 24.2,  # Texas
    16: 25.6,  # Interlagos
    17: 21.7,  # Austria
    19: 22.7,  # Mexico
    20: 20.6,  # Baku
    26: 21.2,  # Zandvoort
    27: 28.1,  # Imola
    29: 22.2,  # Jeddah
    30: 22.6,  # Miami
    31: 21.3,  # Las Vegas
    32: 27.7,  # Losail
}

SOURCE: Final = "real F1, may be a few seconds off"
