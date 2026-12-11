"""Every request's transaction commits before its response is sent.

A dependency with ``yield`` defaults to request scope, whose exit code (our COMMIT) runs
after the response has gone out. A page that reloads right after a write could then read
the old rows: the Art Topics page kept a retired topic in its active list this way. Function
scope commits first, and a failed commit becomes an error response instead of a 200.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from idea_factory.api import app as app_module
from idea_factory.api.context import open_ctx


def _ctx_scopes(dep: Dependant) -> list[str | None]:
    found: list[str | None] = [dep.scope] if dep.call is open_ctx else []
    for sub in dep.dependencies:
        found += _ctx_scopes(sub)
    return found


def test_every_route_commits_before_responding() -> None:
    routers = [r for r in vars(app_module).values() if isinstance(r, APIRouter)]
    assert len(routers) >= 10
    checked = 0
    for route in (route for r in routers for route in r.routes):
        if not isinstance(route, APIRoute):
            continue
        for scope in _ctx_scopes(route.dependant):
            checked += 1
            where = f"{sorted(route.methods or ())} {route.path}"
            assert scope == "function", f"{where} commits after its response"
    assert checked > 50
