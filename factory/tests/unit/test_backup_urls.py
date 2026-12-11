"""Container backups pass the URL's parts to pg_dump/pg_restore separately, decoded."""

from __future__ import annotations

from idea_factory.ops import backup


def test_container_tools_get_decoded_user_password_and_database() -> None:
    url = "postgresql://fac%40tory:p%40ss%3Aword@127.0.0.1:5432/idea%5Ffactory"
    cmd = backup._in_container("idea-factory-db", url, "pg_dump")
    assert cmd[-2:] == ["--username", "fac@tory"]
    assert cmd[3:5] == ["-e", "PGPASSWORD"]
    assert backup._pg_env(url)["PGPASSWORD"] == "p@ss:word"
    assert backup._dbname(url) == "idea_factory"


def test_no_password_means_no_pgpassword_forwarded() -> None:
    cmd = backup._in_container("db", "postgresql://factory@127.0.0.1/x", "pg_restore")
    assert "PGPASSWORD" not in cmd
    assert cmd[-2:] == ["--username", "factory"]
