"""Development and production separation (ADR 0011; acceptance G-10).

- The process environment comes from FACTORY_ENV (default: development).
- Production secrets are only ever read from variables prefixed FACTORY_PROD_. A
  development process refuses to start if any such variable is visible to it.
- Each database records the environment it belongs to (setting `deployment.environment`).
  A process refuses a database marked for another environment.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

import psycopg
from psycopg.types.json import Jsonb

PROD_PREFIX = "FACTORY_PROD_"
VALID = ("development", "production")


class EnvironmentViolation(RuntimeError):
    pass


def current_environment(env: Mapping[str, str] | None = None) -> str:
    value = (env if env is not None else os.environ).get("FACTORY_ENV", "development")
    if value not in VALID:
        raise EnvironmentViolation(f"FACTORY_ENV must be one of {VALID}, not {value!r}")
    return value


def assert_process_safe(env: Mapping[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    name = current_environment(source)
    if name == "development":
        leaked = sorted(k for k in source if k.startswith(PROD_PREFIX))
        if leaked:
            raise EnvironmentViolation(
                f"development process can see production variables: {', '.join(leaked)}"
            )
    return name


def mark_database(conn: psycopg.Connection, environment: str, *, actor: str) -> None:
    """Record which environment a database belongs to. Refuses to change an existing mark."""
    if environment not in VALID:
        raise EnvironmentViolation(f"unknown environment {environment!r}")
    existing = database_environment(conn)
    if existing is not None and existing != environment:
        raise EnvironmentViolation(f"database is already marked {existing}")
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by)
           VALUES (%s, 'deployment.environment', %s, %s) ON CONFLICT DO NOTHING""",
        (environment, Jsonb(environment), actor),
    )


def database_environment(conn: psycopg.Connection) -> str | None:
    rows = conn.execute(
        "SELECT DISTINCT value #>> '{}' FROM setting WHERE key = 'deployment.environment'"
    ).fetchall()
    if len(rows) > 1:
        raise EnvironmentViolation("database carries conflicting environment marks")
    return rows[0][0] if rows else None


def assert_database_matches(conn: psycopg.Connection, process_environment: str) -> None:
    marked = database_environment(conn)
    if marked is None:
        raise EnvironmentViolation("database has no environment mark; refusing to use it")
    if marked != process_environment:
        raise EnvironmentViolation(
            f"{process_environment} process refused a database marked {marked}"
        )
