"""Seed a throwaway database with demo ideas for the browser tests (interface/e2e).

Run after `idea_factory.cli setup` on an empty database:
`uv run python tests/e2e_seed.py`. Deterministic, makes no external calls.
"""

from __future__ import annotations

import os
import random

import psycopg

from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea
from idea_factory.knowledge.themes import assign_themes

THEMES = ["Memorial keepsakes", "Church hospitality", "Grand openings", "Gym and fitness"]
OBJECTS = ["slate coaster", "walnut sign", "acrylic plaque", "leather tag", "tumbler"]
SIGNATURES = ["keepsake|name|one|segment", "sign|text|one|broad"]
KINDS = ["similar_to", "variant_of", "duplicate_of"]


def main() -> None:
    rng = random.Random(4)  # noqa: S311 - repeatable demo scores, not security
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        row = conn.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert row is not None, "run `idea_factory.cli setup` first"
        business = row[0]
        env = os.environ.get("FACTORY_ENV", "development")
        ideas: list[tuple[object, str]] = []
        for i in range(24):
            theme = THEMES[i % len(THEMES)]
            title = f"Engraved {OBJECTS[i % len(OBJECTS)]} for {theme.lower()} #{i}"
            idea = create_idea(
                conn,
                business_id=business,
                environment=env,
                lane=list(Lane)[i % len(Lane)],
                content=IdeaContent(title=title, summary=title + ".", body={}),
                origin=Origin(created_by="e2e-seed"),
            )
            assign_themes(conn, idea, [theme], actor="e2e-seed")
            ideas.append((idea, theme))
            signature = SIGNATURES[i % len(SIGNATURES)]
            conn.execute(
                "INSERT INTO idea_structure (idea_id, business_id, archetype, personalization,"
                " object_count, audience_specificity, value_driver, novelty_axis, signature,"
                " labelled_by, prompt_version) VALUES (%s, %s, %s, 'name', 'one', 'segment',"
                " 'memory', 'material', %s, 'e2e-seed', 'v1')",
                (idea, business, signature.split("|")[0], signature),
            )
        for k in range(1, len(ideas)):
            (a, _), (b, _) = ideas[k - 1], ideas[k]
            conn.execute(
                "INSERT INTO idea_edge (source_id, target_id, business_id, kind, score, created_by)"
                " VALUES (%s, %s, %s, %s, %s, 'e2e-seed') ON CONFLICT DO NOTHING",
                (a, b, business, KINDS[k % len(KINDS)], round(rng.uniform(0.6, 0.98), 3)),
            )
        print(f"seeded {len(ideas)} ideas")


if __name__ == "__main__":
    main()
