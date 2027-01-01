"""Feature 003 routes: car and race data, and the only write routes.

Read routes are thin wrappers over ``rdc.analysis.car``. The constitution allows the UI two
writes: deleting a session, and removing the note of a deleted one (1.4.0). Both are thin:
every check of a delete -- including the typed confirmation -- lives in ``rdc.store.delete``,
so the server decides, not the page.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request

from rdc.analysis import car as car_data
from rdc.config import Paths
from rdc.ingest.ac.names import FIRST_NUMBER
from rdc.models import GAME_ASSETTO_CORSA, GAME_F1_23
from rdc.store import layout
from rdc.store.delete import DeleteError, delete_session
from rdc.store.lock import WriteLockBusy, write_lock
from rdc.store.notes import NotesUnreadable, read_notes, remove_note
from rdc.wire.f1_2023.enums import session_type_name, track_name

router = APIRouter()


def _paths(request: Request) -> Paths:
    return request.app.state.paths


@router.get("/sessions/{session_uid}/car")
async def car(request: Request, session_uid: str) -> dict[str, Any]:
    return {"laps": car_data.lap_car(_paths(request), session_uid)}


@router.get("/sessions/{session_uid}/excursions")
async def excursions(request: Request, session_uid: str) -> dict[str, Any]:
    return {"items": car_data.excursions(_paths(request), session_uid)}


@router.get("/sessions/{session_uid}/field")
async def field(request: Request, session_uid: str) -> dict[str, Any]:
    return car_data.field(_paths(request), session_uid)


@router.get("/sessions/{session_uid}/timeline")
async def timeline(request: Request, session_uid: str) -> dict[str, Any]:
    return car_data.timeline(_paths(request), session_uid)


@router.get("/sessions/{session_uid}/tyre-sets")
async def tyre_sets(request: Request, session_uid: str) -> dict[str, Any]:
    return {"items": car_data.tyre_sets(_paths(request), session_uid)}


@router.delete("/sessions/{session_uid}")
async def delete(request: Request, session_uid: str, confirm: str | None = None) -> dict[str, Any]:
    """Permanently delete a session and its recording. `confirm` must be the circuit name."""
    return delete_session(_paths(request), session_uid, confirm).to_dict()


@router.get("/deleted-drives")
async def deleted_drives(request: Request) -> dict[str, Any]:
    """The notes of deleted drives, newest first. A drive that is in the library, for example
    because a part of it was kept, is shown there and not here (feature 009, R7.9)."""
    paths = _paths(request)
    try:
        notes = read_notes(paths)
    except NotesUnreadable as exc:
        raise DeleteError("notes_unreadable", str(exc), 500) from exc
    there = layout.readable_session_dirs(paths)
    notes.sort(key=lambda n: datetime.fromisoformat(n.started_at).timestamp(), reverse=True)
    return {
        "items": [
            asdict(n)
            | {
                "game": GAME_ASSETTO_CORSA if n.track_id >= FIRST_NUMBER else GAME_F1_23,
                "track_name": n.track_name or track_name(n.track_id),
                "session_type_name": n.session_type_name or session_type_name(n.session_type),
            }
            for n in notes
            if n.session_uid not in there
        ]
    }


@router.delete("/deleted-drives/{session_uid}")
async def remove(request: Request, session_uid: str) -> dict[str, Any]:
    """Remove a note for good. The page asks first (R7.8)."""
    paths = _paths(request)
    try:
        with write_lock(paths, f"remove the note of {session_uid}"):
            if not remove_note(paths, session_uid):
                raise DeleteError("note_not_found", "There is no note of this drive.", 404)
    except WriteLockBusy as exc:
        raise DeleteError(
            "busy",
            f"Recordings are being processed by {exc.holder}; try again when it finishes",
            409,
        ) from exc
    except NotesUnreadable as exc:
        raise DeleteError("notes_unreadable", str(exc), 500) from exc
    except OSError as exc:
        raise DeleteError(
            "remove_failed", f"The note couldn't be removed ({exc}). It is still there.", 500
        ) from exc
    return {"removed": True}
