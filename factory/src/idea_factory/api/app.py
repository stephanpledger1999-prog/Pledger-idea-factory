"""The command center web app: JSON API plus the built interface, for one machine.

Run it with `uv run python -m idea_factory.api` (see the README). It listens on
127.0.0.1 only. There are no user accounts yet (acceptance F-0x, still open): anyone who
can use this computer can use the app. Two protections apply to every request:

- the Host header must name this machine (stops DNS-rebinding pages from reaching it);
- changes (POST, PUT, DELETE) need the `X-Factory-Client` header and, when the browser
  sends an Origin, an Origin on this machine. Other web sites cannot send that header
  without a CORS preflight, which this app never grants.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from idea_factory.api.artwork import router as artwork_router
from idea_factory.api.routes import router

CLIENT_HEADER = "x-factory-client"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


def _host_only(value: str) -> str:
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def _origin_host(origin: str) -> str:
    rest = origin.split("://", 1)[-1]
    return _host_only(rest.split("/", 1)[0])


def default_ui_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "interface" / "out"


def create_app(ui_dir: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Pledger Idea Factory command center",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        host = _host_only(request.headers.get("host", ""))
        if host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "this app only answers on this computer"}, 403)
        if request.method not in SAFE_METHODS:
            if request.headers.get(CLIENT_HEADER) != "command-center":
                return JSONResponse({"detail": "missing command center header"}, 403)
            origin = request.headers.get("origin")
            if origin and _origin_host(origin) not in LOCAL_HOSTS:
                return JSONResponse({"detail": "cross-site request refused"}, 403)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        return response

    app.include_router(router)
    app.include_router(artwork_router)

    ui = ui_dir if ui_dir is not None else Path(os.environ.get("FACTORY_UI_DIR", default_ui_dir()))
    if (ui / "index.html").is_file():
        app.mount("/_next", StaticFiles(directory=ui / "_next"), name="next-assets")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        def page(path: str) -> Response:
            # Static export writes flat pages: / -> index.html, /ideas and /ideas/ ->
            # ideas.html. Unknown paths get the 404 page, never another screen.
            root = ui.resolve()
            path = path.strip("/")
            candidates = (
                ("index.html",) if not path else (path, f"{path}.html", f"{path}/index.html")
            )
            for candidate in candidates:
                target = (root / candidate).resolve()
                if target.is_relative_to(root) and target.is_file():
                    return FileResponse(target)
            return FileResponse(root / "404.html", status_code=404)
    else:

        @app.get("/", include_in_schema=False)
        def missing_ui() -> JSONResponse:
            return JSONResponse(
                {"detail": f"the interface is not built yet ({ui}); run `npm run build` there"},
                503,
            )

    return app
