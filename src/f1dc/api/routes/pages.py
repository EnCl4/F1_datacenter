"""Feature 008 routes: what the new pages ask (specs/008-new-pages/design.md, 4.1 to 4.4).

Thin and read-only: the rules live in ``f1dc.analysis``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from f1dc.analysis import library, race, zones
from f1dc.analysis.compare import LapRef
from f1dc.config import Paths

router = APIRouter()


def _paths(request: Request) -> Paths:
    return request.app.state.paths


@router.get("/sessions/{session_uid}/zones")
async def drive_zones(
    request: Request, session_uid: str, reference: str | None = None
) -> dict[str, Any]:
    """`reference` omitted -> the best lap of the drive."""
    chosen = None if reference is None else LapRef.parse(reference)
    return zones.drive_zones(_paths(request), session_uid, chosen)


@router.get("/sessions/{session_uid}/race")
async def drive_race(request: Request, session_uid: str) -> dict[str, Any]:
    return race.race(_paths(request), session_uid)


@router.get("/circuits")
async def circuits(request: Request) -> dict[str, Any]:
    return {"items": library.circuits(_paths(request))}


@router.get("/setups")
async def setups(request: Request) -> dict[str, Any]:
    return library.setups(_paths(request))
