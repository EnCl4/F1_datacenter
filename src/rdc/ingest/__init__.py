"""Ingest: raw logs in, derived rows out.

Runs in its own process, never inside the recorder (constitution principle II and VII).
Re-running it over an unchanged raw log produces identical output, which is what makes
reprocessing history routine rather than risky.
"""

from __future__ import annotations

from rdc.models import GAME_ASSETTO_CORSA, GAME_F1_23

#: The version for F1 23. Bumped whenever ingest would produce different output from the same
#: raw log. `rdc ingest --all` re-processes anything whose stored version is older, which is how
#: a parser improvement reaches sessions recorded months ago (FR-016).
INGEST_VERSION = "1.6.1"

#: Each game has its own, so that a change for one doesn't process the drives of the other again
#: (feature 013, design 5.1). Compare a stored version only with the one of that drive's game.
INGEST_VERSIONS = {GAME_F1_23: INGEST_VERSION, GAME_ASSETTO_CORSA: "1.7.0"}
