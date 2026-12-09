"""Per-workflow execution routing with authorization rules (ADR 0016, section 2; acceptance E-12).

Rules:
1. A backend is usable only if it is authorized by a named person AND enabled.
2. A fallback with a different billing class than the primary is used only when the
   route sets allow_automatic_fallback (default off). A paid backend therefore never
   receives work automatically unless Stephan both authorized it and allowed it.
3. A backend whose usage gate is closed is skipped.
4. With no usable backend the work waits; it is never silently re-routed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Target:
    backend: str
    model: str
    effort: str | None
    billing_class: str


@dataclass(frozen=True)
class RouteDecision:
    workflow: str
    target: Target | None  # None: work waits
    reason: str
    skipped: tuple[str, ...] = field(default_factory=tuple)

    @property
    def waiting(self) -> bool:
        return self.target is None


@dataclass(frozen=True)
class Route:
    workflow: str
    primary_backend: str
    model: str
    effort: str | None = None
    fallbacks: tuple[dict[str, Any], ...] = ()
    allow_automatic_fallback: bool = False
    max_concurrency: int = 1
    timeout_s: int = 300


def authorize_backend(
    conn: psycopg.Connection,
    environment: str,
    backend: str,
    billing_class: str,
    *,
    authorized_by: str | None,
    enabled: bool,
    note: str = "",
) -> None:
    """Record a backend's authorization. Only a person's decision may authorize it."""
    authorized = authorized_by is not None
    with conn.transaction():
        conn.execute(
            """INSERT INTO backend_authorization
                 (environment, backend, billing_class, authorized, enabled,
                  authorized_by, authorized_at, note)
               VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() END, %s)
               ON CONFLICT (environment, backend) DO UPDATE SET
                 billing_class = EXCLUDED.billing_class, authorized = EXCLUDED.authorized,
                 enabled = EXCLUDED.enabled, authorized_by = EXCLUDED.authorized_by,
                 authorized_at = EXCLUDED.authorized_at, note = EXCLUDED.note""",
            (
                environment,
                backend,
                billing_class,
                authorized,
                enabled,
                authorized_by,
                authorized,
                note,
            ),
        )
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'backend.authorization', %s, %s)""",
            (
                environment,
                authorized_by or "system",
                backend,
                Jsonb({"authorized": authorized, "enabled": enabled, "class": billing_class}),
            ),
        )


def save_route(
    conn: psycopg.Connection, environment: str, route: Route, *, updated_by: str
) -> None:
    with conn.transaction():
        conn.execute(
            """INSERT INTO execution_route
                 (environment, workflow, primary_backend, model, effort, fallbacks,
                  allow_automatic_fallback, max_concurrency, timeout_s, updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (environment, workflow) DO UPDATE SET
                 primary_backend = EXCLUDED.primary_backend, model = EXCLUDED.model,
                 effort = EXCLUDED.effort, fallbacks = EXCLUDED.fallbacks,
                 allow_automatic_fallback = EXCLUDED.allow_automatic_fallback,
                 max_concurrency = EXCLUDED.max_concurrency, timeout_s = EXCLUDED.timeout_s,
                 updated_by = EXCLUDED.updated_by, updated_at = now()""",
            (
                environment,
                route.workflow,
                route.primary_backend,
                route.model,
                route.effort,
                Jsonb(list(route.fallbacks)),
                route.allow_automatic_fallback,
                route.max_concurrency,
                route.timeout_s,
                updated_by,
            ),
        )
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'route.save', %s, %s)""",
            (
                environment,
                updated_by,
                route.workflow,
                Jsonb(route.__dict__ | {"fallbacks": list(route.fallbacks)}),
            ),
        )


def resolve(
    conn: psycopg.Connection,
    environment: str,
    workflow: str,
    gate_open: Callable[[str], bool] = lambda backend: True,
) -> RouteDecision:
    route = conn.execute(
        """SELECT primary_backend, model, effort, fallbacks, allow_automatic_fallback
           FROM execution_route WHERE environment = %s AND workflow = %s""",
        (environment, workflow),
    ).fetchone()
    if route is None:
        return RouteDecision(workflow, None, "no route configured for this workflow")
    primary, model, effort, fallbacks, allow_cross = route
    auth = {
        r[0]: (r[1], r[2], r[3])
        for r in conn.execute(
            """SELECT backend, billing_class, authorized, enabled
               FROM backend_authorization WHERE environment = %s""",
            (environment,),
        )
    }
    candidates = [(primary, model, effort)] + [
        (f["backend"], f.get("model", model), f.get("effort", effort)) for f in fallbacks
    ]
    primary_class = auth.get(primary, (None,))[0]
    skipped: list[str] = []
    for i, (backend, m, e) in enumerate(candidates):
        info = auth.get(backend)
        if info is None or not info[1]:
            skipped.append(f"{backend}: not authorized")
            continue
        billing_class, _, enabled = info
        if not enabled:
            skipped.append(f"{backend}: disabled")
            continue
        if i > 0 and billing_class != primary_class and not allow_cross:
            skipped.append(
                f"{backend}: different billing class ({billing_class}); "
                "automatic fallback not allowed"
            )
            continue
        if not gate_open(backend):
            skipped.append(f"{backend}: usage gate closed")
            continue
        return RouteDecision(
            workflow,
            Target(backend, m, e, billing_class),
            "primary" if i == 0 else f"fallback {i}",
            tuple(skipped),
        )
    return RouteDecision(workflow, None, "no allowed backend available; work waits", tuple(skipped))
