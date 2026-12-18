"""The command center web app: JSON API plus the built interface, for one machine.

Run it with `uv run python -m idea_factory.api` (see the README). It listens on
127.0.0.1 only. Sign-in (see `api/auth.py`) is off until an operator sets a passphrase;
then every API request needs a signed session. Requests that arrive under any other host
name (phone access through `tailscale serve`) are refused until sign-in is on.
Two more protections apply to every request:

- the Host header must name this machine (stops DNS-rebinding pages from reaching it);
- changes (POST, PUT, DELETE) need the `X-Factory-Client` header and, when the browser
  sends an Origin, an Origin on this machine. Other web sites cannot send that header
  without a CORS preflight, which this app never grants.

Phone access: `FACTORY_ALLOWED_HOSTS` may name extra exact host names (comma separated),
such as this PC's private Tailscale name. `tailscale serve` then forwards HTTPS from the
owner's own signed-in devices to 127.0.0.1; the app itself still listens only on
127.0.0.1. Wildcards are refused so DNS rebinding stays blocked.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from idea_factory.api import auth
from idea_factory.api.art_knowledge import router as art_knowledge_router
from idea_factory.api.artwork import router as artwork_router
from idea_factory.api.auth import router as auth_router
from idea_factory.api.boards import router as boards_router
from idea_factory.api.brand_studio import router as brand_studio_router
from idea_factory.api.creative import router as creative_router
from idea_factory.api.directions import router as directions_router
from idea_factory.api.dna import router as dna_router
from idea_factory.api.equipment import router as equipment_router
from idea_factory.api.generation import router as generation_router
from idea_factory.api.graph import router as graph_router
from idea_factory.api.home import router as home_router
from idea_factory.api.notifications import router as notifications_router
from idea_factory.api.projects import router as projects_router
from idea_factory.api.quality import router as quality_router
from idea_factory.api.routes import router
from idea_factory.api.showcase import router as showcase_router
from idea_factory.api.studio import router as studio_router
from idea_factory.api.studio_edit import router as studio_edit_router
from idea_factory.api.studio_layers import router as studio_layers_router
from idea_factory.api.supervisor import router as scheduler_router
from idea_factory.api.topics import router as topics_router
from idea_factory.api.visual_styles import router as visual_styles_router

CLIENT_HEADER = "x-factory-client"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
ALLOWED_HOSTS_ENV = "FACTORY_ALLOWED_HOSTS"
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_NAME = re.compile(rf"^{_LABEL}(?:\.{_LABEL})+$")


def allowed_hosts(raw: str | None = None) -> frozenset[str]:
    """This machine's names plus the exact names in FACTORY_ALLOWED_HOSTS."""
    value = os.environ.get(ALLOWED_HOSTS_ENV, "") if raw is None else raw
    extra = set()
    for item in value.split(","):
        name = item.strip().lower().rstrip(".")
        if not name:
            continue
        if not _HOST_NAME.match(name):
            raise ValueError(
                f"{ALLOWED_HOSTS_ENV}: {item.strip()!r} is not an exact host name "
                "(no wildcards, ports, schemes or paths)"
            )
        extra.add(name)
    return frozenset(LOCAL_HOSTS | extra)


def _host_only(value: str) -> str:
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def _origin_host(origin: str) -> str:
    rest = origin.split("://", 1)[-1]
    return _host_only(rest.split("/", 1)[0])


PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "forwarded", "tailscale-user-login")
LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "testclient"}


def is_remote(request: Request, host: str) -> bool:
    """A request from another device: a non-local Host, a proxy (tailscale serve adds
    forwarding headers, whatever Host the client claims), or a non-loopback peer."""
    if host not in LOCAL_HOSTS:
        return True
    if any(h in request.headers for h in PROXY_HEADERS):
        return True
    client = request.client.host if request.client else ""
    return client not in LOOPBACK_CLIENTS


def default_ui_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "interface" / "out"


def segment_file(path: str) -> str | None:
    """Where the static export keeps a client-navigation segment file.

    Next 16 prefetches each page's segment as `/logs/__next.logs.__PAGE__.txt`, but the
    export writes it as `logs/__next.logs/__PAGE__.txt` (static hosts are expected to map
    one to the other). Answering those requests with the 404 page left the router with a
    failed segment, which showed as a blank main panel on in-app navigation until a full
    reload (Brand Incubator, Activity Log, 2026-12-10).
    """
    head, _, name = path.rpartition("/")
    if not name.startswith("__next.") or not name.endswith(".txt"):
        return None
    parts = name.removeprefix("__next.").removesuffix(".txt").split(".")
    if len(parts) < 2 or any(not p for p in parts):
        return None
    nested = f"__next.{parts[0]}/" + "/".join(parts[1:]) + ".txt"
    return f"{head}/{nested}" if head else nested


def create_app(ui_dir: Path | None = None, hosts: frozenset[str] | None = None) -> FastAPI:
    known = hosts if hosts is not None else allowed_hosts()
    app = FastAPI(
        title="Pledger Idea Factory command center",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=_lifespan,
    )

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        host = _host_only(request.headers.get("host", "")).lower()
        if host not in known:
            return JSONResponse({"detail": "this app only answers on this computer"}, 403)
        if request.method not in SAFE_METHODS:
            if request.headers.get(CLIENT_HEADER) != "command-center":
                return JSONResponse({"detail": "missing command center header"}, 403)
            origin = request.headers.get("origin")
            if origin and _origin_host(origin).lower() not in known:
                return JSONResponse({"detail": "cross-site request refused"}, 403)
        request.state.operator = None
        path = request.url.path
        remote = is_remote(request, host)
        if path.startswith("/api/") and (remote or path not in auth.OPEN_PATHS):
            try:
                cfg = await run_in_threadpool(auth.CONFIG.get)
            except Exception:  # noqa: BLE001 - fail closed: no data without a sign-in check
                return JSONResponse({"detail": "cannot check sign-in: database unreachable"}, 503)
            if remote and not cfg.enabled and path != "/api/auth/status":
                # Reaching the app from another device (phone access) needs sign-in: set a
                # passphrase on this computer first. Only the status check answers, so
                # the app can say so.
                return JSONResponse(
                    {
                        "detail": "remote access needs sign-in: set a passphrase in Settings "
                        "on the factory computer first",
                        "remote_needs_sign_in": True,
                    },
                    403,
                )
            if path in auth.OPEN_PATHS:
                pass
            elif cfg.enabled:
                who = cfg.operator(request.cookies.get(auth.COOKIE))
                if who is None:
                    return JSONResponse({"detail": "sign in first"}, 401)
                request.state.operator = who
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
    app.include_router(auth_router)
    app.include_router(artwork_router)
    app.include_router(creative_router)
    app.include_router(directions_router)
    app.include_router(visual_styles_router)
    app.include_router(graph_router)
    app.include_router(home_router)
    app.include_router(topics_router)
    app.include_router(projects_router)
    app.include_router(generation_router)
    app.include_router(equipment_router)
    app.include_router(studio_router)
    app.include_router(studio_edit_router)
    app.include_router(showcase_router)
    app.include_router(studio_layers_router)
    app.include_router(brand_studio_router)
    app.include_router(boards_router)
    app.include_router(quality_router)
    app.include_router(art_knowledge_router)
    app.include_router(dna_router)
    app.include_router(notifications_router)
    app.include_router(scheduler_router)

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
            segment = segment_file(path)
            if segment:
                candidates = (segment, *candidates)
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


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    # Closing the app (Ctrl+C, a clean stop) ends its jobs too; a hard kill is covered by
    # the worker watching the app's process (ops/parent_watch.py).
    from idea_factory.api.jobs import JOBS

    await run_in_threadpool(JOBS.shutdown)
