"""Shared test configuration.

Integration tests need DATABASE_URL pointing at PostgreSQL 16 with pgvector
available (see infra/dev/README.md). They fail, not skip, when it is missing,
unless the run deselects them with `-m "not integration"`: a silent skip would
hide a broken database setup.

Each integration test gets its own database, cloned from a migrated template, so
tests (including concurrency tests) never share state.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from idea_factory.db.migrations import apply_all


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail(
            "DATABASE_URL is not set. Start the dev database with "
            "infra/dev/db.sh start, or deselect with -m 'not integration'."
        )
    return url


def _with_db(url: str, dbname: str) -> str:
    """Same server and credentials, another database, as a postgresql:// URL."""
    parts = urlsplit(url)
    if parts.scheme not in ("postgresql", "postgres"):
        raise ValueError("DATABASE_URL must be a postgresql:// URL")
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", parts.query, ""))


@pytest.fixture(scope="session")
def template_db(database_url: str) -> Iterator[str]:
    name = f"if_tmpl_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = _with_db(database_url, name)
    with psycopg.connect(url, autocommit=True) as conn:
        apply_all(conn)
    yield name
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def db_url(database_url: str, template_db: str) -> Iterator[str]:
    """URL of a fresh, fully migrated database for one test."""
    name = f"if_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template_db}"')
    yield _with_db(database_url, name)
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def conn(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as c:
        yield c
