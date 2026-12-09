"""Checks that the development database matches ADR 0003: PostgreSQL 16 + pgvector."""

import psycopg
import pytest

pytestmark = pytest.mark.integration


def test_postgres_major_version_is_16(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        row = conn.execute("SHOW server_version_num").fetchone()
    assert row is not None
    assert int(row[0]) // 10000 == 16


def test_pgvector_extension_works(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        row = conn.execute("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector").fetchone()
    assert row is not None
    assert row[0] == pytest.approx(1.0)
