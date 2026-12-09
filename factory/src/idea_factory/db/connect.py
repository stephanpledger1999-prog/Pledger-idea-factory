"""Database connections."""

from __future__ import annotations

import os

import psycopg


def connect(url: str | None = None, *, autocommit: bool = True) -> psycopg.Connection:
    """Open a connection. Ledger and control functions manage their own transactions."""
    dsn = url or os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(dsn, autocommit=autocommit)
