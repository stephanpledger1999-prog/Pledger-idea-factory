from pathlib import Path

import psycopg
import pytest

from idea_factory.db.migrations import MigrationError, apply_all, discover

pytestmark = pytest.mark.integration


def test_migrations_apply_to_empty_database_and_are_idempotent(db_url: str) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        # The template already applied everything; a second run applies nothing.
        assert apply_all(conn) == []
        count = conn.execute("SELECT count(*) FROM schema_migration").fetchone()
        assert count is not None
        assert count[0] == len(discover())


def test_changed_migration_is_rejected(db_url: str, tmp_path: Path) -> None:
    for mig in discover():
        (tmp_path / mig.name).write_text(mig.sql)
    first = sorted(tmp_path.glob("*.sql"))[0]
    first.write_text(first.read_text() + "\n-- edited\n")
    with psycopg.connect(db_url, autocommit=True) as conn, pytest.raises(MigrationError):
        apply_all(conn, tmp_path)


def test_migration_names_and_order() -> None:
    names = [m.name for m in discover()]
    assert names[0].startswith("0001_")
    assert names == sorted(names)
