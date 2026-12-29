"""T059 -- the local read-only API.

There are no write routes, and that is a design property rather than an omission: the
write path belongs exclusively to ingest, which keeps the derived store single-writer
(plan, Constitution Check VII). Starring a session is therefore a CLI action.

Bound to loopback. No authentication, because the service is local and single-user.
"""

from __future__ import annotations

import mimetypes
import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from f1dc.analysis.compare import CompareError
from f1dc.api.processing import Processing
from f1dc.api.routes import analysis as analysis_routes
from f1dc.api.routes import car as car_routes
from f1dc.api.routes import live as live_routes
from f1dc.api.routes import pages as pages_routes
from f1dc.api.routes import sessions as sessions_routes
from f1dc.config import Paths
from f1dc.store.delete import DeleteError

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"

# Windows-specific, and it silently breaks the whole UI if missed.
#
# Python's mimetypes module seeds itself from the Windows registry, where .js is commonly
# registered as text/plain. Browsers enforce strict MIME checking on ES modules, so the
# bundle is refused and the page renders blank with only a console error to show for it.
# Registering the correct types explicitly makes the served frontend independent of
# whatever the local registry happens to say.
#
# init() must run FIRST: it is otherwise called lazily on the first lookup and re-reads
# the registry, discarding anything added beforehand.
mimetypes.init()
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


LAST_ANSWERS_S = 2
"""How long the library waits for its last answers when it ends."""


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def create_app(paths: Paths) -> FastAPI:
    app = FastAPI(
        title="F1 Data Center",
        description="Read-only access to captured F1 23 sessions.",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.paths = paths
    app.state.processing = None  # nothing is processed unless `serve` is asked to
    app.state.live_hub = None  # it starts with the first live page

    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(CompareError)
    async def _compare_error(_request: Request, exc: CompareError) -> JSONResponse:
        # Same error shape as every other route; 409 messages are shown verbatim in the UI.
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    app.include_router(sessions_routes.router, prefix="/api")
    app.include_router(analysis_routes.router, prefix="/api")
    app.include_router(car_routes.router, prefix="/api")
    app.include_router(pages_routes.router, prefix="/api")
    app.include_router(live_routes.router, prefix="/api")

    @app.exception_handler(DeleteError)
    async def _delete_error(_request: Request, exc: DeleteError) -> JSONResponse:
        body: dict = {"error": {"code": exc.code, "message": exc.message}}
        if exc.report is not None:  # partial_delete: say exactly what went and what did not
            body.update(exc.report.to_dict())
        return JSONResponse(status_code=exc.status, content=body)

    if FRONTEND_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        async def _index() -> FileResponse:
            return FileResponse(FRONTEND_DIR / "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        async def _spa(path: str) -> FileResponse:
            """Single-page app: unknown paths fall through to the shell."""
            candidate = FRONTEND_DIR / path
            if candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(FRONTEND_DIR / "index.html")

    return app


class _WithoutPandas:
    """Makes ``import pandas`` fail as if it weren't installed.

    DuckDB and pyarrow load it on the first query if they find it, which takes about 0.8 s.
    Nothing here uses it, and it isn't a dependency.
    """

    @staticmethod
    def find_spec(name: str, _path: object = None, _target: object = None) -> None:
        if name == "pandas":
            raise ModuleNotFoundError("pandas isn't used here", name=name)


class _NotePage:
    """Notes that somebody has asked for the page: any request that isn't for the API or for
    a file the page loads. A second `f1dc` asking whether the library is running, and a page
    left open from before asking for the status, don't count."""

    def __init__(self, app, asked: threading.Event) -> None:
        self.app = app
        self.asked = asked

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and not scope["path"].startswith(("/api/", "/assets/")):
            self.asked.set()
        await self.app(scope, receive, send)


def serve(
    paths: Paths,
    sock: socket.socket,
    *,
    process_new: bool = False,
    allow_sync_root: bool = False,
    open_summary: Callable[[str], None] | None = None,
    after_drive: float | None = None,
    wait_for_recorder: bool = False,
) -> int:
    """Serve the library on *sock*, which `f1dc.cli.port.take_port` already has listening.

    With ``process_new``, new recordings are processed while it serves (feature 007), and
    ``open_summary`` is called with the drive to show when a recorder has stopped. With
    ``after_drive``, the library was started for that summary: it ends by itself if there is
    none and nobody has asked for the page (feature 008, design 5.1). With
    ``wait_for_recorder``, nothing is processed while the recorder is open (feature 010, D6).
    """
    sys.meta_path.insert(0, _WithoutPandas())

    import uvicorn

    host, port = sock.getsockname()[:2]
    if not FRONTEND_DIR.is_dir():
        print(
            f"note: no built frontend at {FRONTEND_DIR}; the API is still available at "
            f"http://{host}:{port}/api/docs"
        )
    print(f"serving http://{host}:{port}/  (data: {paths.data_dir})")

    app = create_app(paths)
    page_asked = threading.Event()
    if after_drive is not None:
        app.add_middleware(_NotePage, asked=page_asked)

    class Server(uvicorn.Server):
        async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
            if app.state.live_hub is not None:
                app.state.live_hub.end_pages()  # it would wait for an open live page
            await super().shutdown(sockets)

    # The limit is for a live page that hangs: what was sent to it never arrives.
    server = Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=LAST_ANSWERS_S))

    def nothing_to_show() -> None:
        if after_drive is not None and not page_asked.is_set():
            server.should_exit = True

    processing = None
    if process_new:
        processing = app.state.processing = Processing(
            paths,
            allow_sync_root=allow_sync_root,
            open_summary=open_summary,
            after_drive=after_drive,
            nothing_to_show=nothing_to_show,
            wait_for_recorder=wait_for_recorder,
        )
        processing.start(lambda: server.started)
    try:
        server.run(sockets=[sock])
    finally:
        if app.state.live_hub is not None:
            app.state.live_hub.stop()
        if processing is not None:
            processing.stop()
    return 0
