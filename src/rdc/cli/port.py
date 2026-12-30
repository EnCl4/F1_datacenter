"""Take the library's port, or recognise the library that already has it (feature 007).

Standard library only: this runs before the server and its libraries are loaded, so that the
browser can be opened at once. A request that arrives meanwhile waits in the socket.
"""

from __future__ import annotations

import errno
import json
import socket
import sys
from pathlib import Path

#: "Somebody has it": in use, or held exclusively by another program (10013 on Windows).
_TAKEN = {errno.EADDRINUSE, errno.EACCES, getattr(errno, "WSAEACCES", errno.EACCES)}


def take_port(host: str, port: int) -> socket.socket | None:
    """A listening socket, or None if the port is taken."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Without this, Windows may let two programs share the port.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
        sock.listen(128)
    except OSError as exc:
        sock.close()
        if exc.errno in _TAKEN:
            return None
        raise
    return sock


def is_our_library(host: str, port: int, data_dir: Path, timeout_s: float = 5.0) -> bool:
    """True if GET /api/health answers with status "ok" and the same data_dir."""
    import urllib.request  # only here: it would delay the browser on every start

    # No proxy: the question is for this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{port}/api/health", timeout=timeout_s) as answer:
            health = json.load(answer)
        return health["status"] == "ok" and Path(health["data_dir"]).resolve() == data_dir.resolve()
    except Exception:  # whatever answers there, if it isn't clearly this library, it isn't
        return False
