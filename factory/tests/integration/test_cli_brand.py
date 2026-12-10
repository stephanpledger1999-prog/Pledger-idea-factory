"""Brand incubation end to end (ADR 0014, 0018), against simulated CLIs."""

from __future__ import annotations

import json

import psycopg
import pytest

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_brand_has_identity_images_and_a_collection(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "incubate-brand", "--direction", "maritime workwear")
    assert out.returncode == 0, out.stdout + out.stderr
    result = json.loads(out.stdout)
    assert result["name"] == "Tidework"
    assert len(result["logos"]) == 3
    assert len(result["products"]) == 3
    assert len(json.loads(record.read_text())) == 6
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT name, lifecycle_stage FROM brand").fetchall() == [
            ("Tidework", "concept")
        ]
        concept = c.execute("SELECT concept FROM brand_concept").fetchone()
        assert concept is not None
        assert concept[0]["mission"].startswith("Make gear")
        assert {s["provenance"] for s in concept[0]["market_statements"]} <= {
            "assumption",
            "speculation",
        }
        modes = c.execute(
            "SELECT mode, count(*) FROM artwork WHERE brand_id IS NOT NULL GROUP BY mode "
            "ORDER BY mode"
        ).fetchall()
        assert modes == [("brand_logo", 3), ("brand_product", 3)]
        assert c.execute(
            "SELECT c.name, count(m.*) FROM collection c JOIN collection_member m "
            "ON m.collection_id = c.id GROUP BY c.name"
        ).fetchall() == [("First Light", 3)]
        # Append-only concept history.
        with pytest.raises(psycopg.Error):
            c.execute("UPDATE brand_concept SET version = 2")
    shown = _cli(db_url, fake_cli, "brand").stdout
    assert "Working name only" in shown
    assert "Collection: First Light (3 pieces)" in shown


def test_brand_without_any_image_is_not_done(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    from idea_factory.cli import EXIT_INCOMPLETE

    _ready(db_url, fake_cli)
    _codex(fake_cli, "noimage")  # every render finishes without an image
    out = _cli(db_url, fake_cli, "incubate-brand")
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    assert '"status": "no_images"' in out.stdout
