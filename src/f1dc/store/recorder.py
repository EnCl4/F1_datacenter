"""The recorder status, for programs that decide something by it (feature 009).

``read_status`` says "stopped" when it can't read the file, and Windows refuses to read a file
at the moment it is being replaced. Measured: 3% of the reads while it was written every 3 ms.
A drive the driver hasn't decided on would then be processed.

Standard library only, apart from the status itself.
"""

from __future__ import annotations

import time
from pathlib import Path

from f1dc.capture.status import read_status

TRIES = 10
EVERY_SECONDS = 0.01


def recorder_status(path: Path) -> dict:
    """As ``read_status``, but a file that is there is given time to become readable."""
    for _ in range(TRIES):
        status = read_status(path)
        if "updated_at" in status or status.get("stale") or is_gone(path):
            return status
        time.sleep(EVERY_SECONDS)
    return status


def is_gone(path: Path) -> bool:
    """``Path.exists`` also says no when Windows refuses to answer."""
    try:
        path.stat()
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False
