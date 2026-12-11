"""Per-request database context for the command center API.

Every request gets its own connection. Business data is read and written inside one
transaction that runs as the restricted `factory_app` role with `app.business_id` set,
so the row-level security policies of ADR 0015 apply to the app exactly as they apply
to workers. A request that fails rolls back as a whole.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import Depends, HTTPException, Request

from idea_factory.ops.environment import assert_database_matches, current_environment

DEFAULT_OPERATORS = ["Stephan", "Dani"]
DEFAULT_REVIEW_CAPACITY = 10
DEFAULT_CEILING_USD = 200


@dataclass
class Ctx:
    conn: psycopg.Connection
    env: str
    business_id: UUID
    # The operator signed in on this request's session; None while sign-in is off.
    signed_in: str | None = None

    def setting(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute(
            "SELECT value FROM setting WHERE environment = %s AND key = %s", (self.env, key)
        ).fetchone()
        return default if row is None else row[0]

    def operators(self) -> list[str]:
        value = self.setting("app.operators", DEFAULT_OPERATORS)
        return [str(v) for v in value] if isinstance(value, list) else DEFAULT_OPERATORS

    def actor(self, name: str) -> str:
        """The person acting. Must be one of the configured operators, and the signed-in
        operator when sign-in is on."""
        clean = name.strip()
        if clean not in self.operators():
            raise HTTPException(403, f"{clean or 'nobody'} is not a configured operator")
        if self.signed_in is not None and clean != self.signed_in:
            raise HTTPException(
                403, f"you are signed in as {self.signed_in}; changes are recorded under that name"
            )
        # What this person makes by hand is not "new" for them, only for the others
        # (notification triggers, migration 0015). Transaction-local.
        self.conn.execute("SELECT set_config('app.notify_actor', %s, true)", (clean,))
        return clean

    def audit(self, actor: str, action: str, subject: str, details: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb

        self.conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, %s, %s, %s)""",
            (self.env, actor, action, subject, Jsonb(details)),
        )


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(503, "DATABASE_URL is not set on the machine running the app")
    return url


def open_ctx(request: Request) -> Iterator[Ctx]:
    """FastAPI dependency: one scoped transaction per request."""
    env = current_environment()
    try:
        conn = psycopg.connect(database_url(), autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        raise HTTPException(503, f"cannot reach the database: {exc}".strip()) from exc
    with conn:
        assert_database_matches(conn, env)
        row = conn.execute(
            "SELECT value FROM setting WHERE environment = %s AND key = 'slice.business_id'",
            (env,),
        ).fetchone()
        if row is None:
            raise HTTPException(503, "the factory is not set up yet: run the `setup` command")
        business_id = UUID(str(row[0]))
        with conn.transaction():
            conn.execute("SET LOCAL ROLE factory_app")
            conn.execute("SELECT set_config('app.business_id', %s, true)", (str(business_id),))
            yield Ctx(conn, env, business_id, getattr(request.state, "operator", None))


# Function scope: the transaction commits (or rolls back) before the response is sent, so a
# page that reloads right after a write reads the new rows, and a failed commit is an error
# response, not a 200. FastAPI's default for yield dependencies (request scope) commits
# after the response. `scope` exists since FastAPI 0.121; Sonar's model of Depends predates it.
DB = Annotated[Ctx, Depends(open_ctx, scope="function")]  # NOSONAR(S930)
