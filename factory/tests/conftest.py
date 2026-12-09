"""Shared test configuration.

Integration tests need DATABASE_URL pointing at PostgreSQL 16 with pgvector
available (see infra/dev/README.md). They fail, not skip, when it is missing,
unless the run deselects them with `-m "not integration"`: a silent skip would
hide a broken database setup.
"""

import os

import pytest


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail(
            "DATABASE_URL is not set. Start the dev database with "
            "infra/dev/db.sh start, or deselect with -m 'not integration'."
        )
    return url
