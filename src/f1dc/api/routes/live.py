"""Feature 010: the event stream of the live page (specs/010-live-page/design.md, 4.2 and 4.3).

The live part starts with the first page that asks, and isn't even loaded before that.
"""

from __future__ import annotations

import asyncio
import importlib
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter()

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


@router.get("/live")
async def live(request: Request) -> StreamingResponse:
    """`text/event-stream` without an end. Only for this computer: another website could give
    its own name the address of this one, and would then be allowed to read the answer."""
    from f1dc.api.main import ApiError

    if not _is_loopback(request.headers.get("host", "")):
        raise ApiError("not_this_computer", "The live page is only for this computer", status=403)

    state = request.app.state
    if state.live_hub is None:
        hub = await asyncio.to_thread(importlib.import_module, "f1dc.live.hub")
        if state.live_hub is None:  # another page may have been quicker
            state.live_hub = hub.Hub(state.paths)
            state.live_hub.start()
    return StreamingResponse(
        state.live_hub.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store"},
    )


def _is_loopback(host: str) -> bool:
    try:
        return urlsplit(f"//{host}").hostname in LOOPBACK
    except ValueError:
        return False
