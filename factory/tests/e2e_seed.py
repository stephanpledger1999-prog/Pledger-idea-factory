"""Seed a throwaway database with demo ideas for the browser tests (interface/e2e).

Run after `idea_factory.cli setup` on an empty database:
`uv run python tests/e2e_seed.py`. Deterministic, makes no external calls.
"""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

import psycopg
from PIL import Image, ImageDraw
from psycopg.types.json import Jsonb

from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
from idea_factory.knowledge.assets import store_file
from idea_factory.knowledge.colorways import make, record_version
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
        art = _artwork_with_versions(conn, business)
        _direction_run(conn, business, art)
        _board(conn, business)
        _dna(conn, business, art)
        _topics(conn, business)
        print(f"seeded {len(ideas)} ideas, 1 artwork with 2 versions, {len(TOPICS)} topics")


def _dna(conn: psycopg.Connection, business: Any, art: Any) -> None:
    """An analysed Artwork DNA for the wolf, as if a vision model had read the image."""
    from idea_factory.generation.creative import dna
    from idea_factory.knowledge import dna_store

    profile = dna.read_analysis(
        {
            "summary": "Bold engraved wolf emblem with heavy black linework.",
            "distributions": {
                "influences": {"Traditional engraving": 50, "Heraldry": 30, "Tattoo flash": 20},
                "textures": [
                    {"label": "Distressed ink", "share": 60, "evidence": "broken edges"},
                    {"label": "Halftone", "share": 40, "evidence": "dot shading"},
                ],
                "mediums": {"Pen and ink": 100},
                "typography": {"Blackletter": 100},
            },
            "intensities": {
                "contrast": {"value": 88, "evidence": "black on clear"},
                "symbolism": 65,
                "realism": 30,
            },
            "brief_match": {"followed": ["wolf emblem"], "extra": ["a crown"]},
        }
    )
    assert profile is not None
    dna_store.insert_dna(
        conn,
        business,
        artwork_id=art,
        asset_id=None,
        profile=profile,
        measured={"luminance_contrast": 92.4, "ink_coverage": 31.0},
        brief_text="wolf emblem",
        backend="codex_cli",
        model=None,
        by="e2e-seed",
    )


TOPICS = [
    ("Lone wolf grind", "beast_animal", "original", 5, 0),
    ("Iron temple", "iron_sport_culture", "original", 4, 2),
    ("Spartan shield wall", "history_warrior", "public_domain", 4, 0),
]


def _artwork_with_versions(conn: psycopg.Connection, business: Any) -> Any:
    """A drawn master (no image model) and two colour versions made the real way."""
    root = Path(os.environ["FACTORY_ASSET_ROOT"])
    root.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse((40, 40, 216, 216), fill=(201, 162, 75, 255), outline=(20, 20, 20, 255), width=8)
    draw.polygon([(128, 64), (184, 184), (72, 184)], fill=(180, 40, 40, 255))
    source = root / "_tmp" / "e2e-master.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    im.save(source)
    stored = store_file(root, source)
    art = record_artwork(
        conn,
        root,
        stored,
        ArtworkInput(
            business_id=business,
            title="Wolf emblem",
            description="A demo emblem for the browser tests.",
            mode="open_exploration",
            style="emblem",
            subject="wolf",
            prompt="drawn by the e2e seed",
            brief={"intent": "e2e"},
            provider="local",
            ip_basis="original",
            created_by="e2e-seed",
        ),
    )
    for kind in ("bw", "one_color_white"):
        out, op = make(root / stored.relpath, kind, root / "_tmp", ("#2b2b2b", "#c9a24b"), "dither")
        record_version(conn, root, art, out, op, created_by="e2e-seed")
    return art


# A finished run (no model call) whose one piece carries a slogan written beside the art, so
# the Create results and their actions can be shown. Its id is fixed for the browser test.
DIRECTION_RUN = "00000000-0000-4000-8000-0000000000e2"


BOARD = "00000000-0000-4000-8000-0000000000b0"


def _board(conn: psycopg.Connection, business: Any) -> None:
    """A concept board with seven concepts: six shown, one waiting under More (ADR 0039)."""
    conn.execute(
        """INSERT INTO creative_board (id, business_id, title, request, config, study,
               created_by) VALUES (%s, %s, 'Back print about training after heartbreak',
               '{}', %s, %s, 'e2e-seed')""",
        (
            BOARD,
            business,
            Jsonb({"output_types": ["artwork"], "quantity": 2}),
            Jsonb({"audience": "gym", "experiences": ["training after heartbreak"]}),
        ),
    )
    lenses = ["body_language", "mythological", "moment_before_after", "historical",
              "physical_transformation", "visual_contradiction", "human_behavior"]  # fmt: skip
    for i, lens in enumerate(lenses):
        concept = {
            "title": f"Board concept {i}",
            "visual_idea": f"A weathered marble figure, concept {i}.",
            "human_experience": "training after heartbreak",
            "hidden_meaning": "the body keeps what the heart lost",
            "why_wear": "people who train through grief recognise it",
            "lens": lens,
            "subject_study": {"gaze": "lowered", "hands": "taping the wrist"},
        }
        conn.execute(
            """INSERT INTO creative_concept (business_id, batch_key, ref, output_type, intent,
                   quality_mode, title, strategy, concept, fingerprint, version, score,
                   board_id, board_state, board_rank)
               VALUES (%s, 'e2e-board', %s, 'artwork', 'art', 'deep_exploration', %s,
                       'narrative', %s, '{}', 'e2e', %s, %s, %s, %s)""",
            (business, i, concept["title"], Jsonb(concept), 8 - i * 0.3, BOARD,
             "shown" if i < 6 else "more", i),
        )  # fmt: skip


def _direction_run(conn: psycopg.Connection, business: Any, art: Any) -> None:
    conn.execute(
        """INSERT INTO generation_run (id, business_id, config, status, requested_by,
               finished_at) VALUES (%s, %s, %s, 'done', 'e2e-seed', now())""",
        (DIRECTION_RUN, business, Jsonb({"output_types": ["apparel"], "quantity": 1})),
    )
    conn.execute(
        """INSERT INTO creative_concept (business_id, run_id, batch_key, ref, output_type,
               intent, quality_mode, title, strategy, concept, fingerprint, version, artwork_id)
           VALUES (%s, %s, 'e2e', 0, 'apparel', 'apparel', 'balanced', 'Wolf emblem',
                   'narrative', %s, '{}', 'e2e', %s)""",
        (business, DIRECTION_RUN, Jsonb({"slogan": {"text": "LONE WOLF PR"}}), art),
    )
    conn.execute(
        """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id, novelty)
           VALUES (%s, %s, 'apparel', %s, 'new_concept')""",
        (DIRECTION_RUN, business, art),
    )


def _topics(conn: psycopg.Connection, business: Any) -> None:
    for name, category, basis, resonance, used in TOPICS:
        spec = {
            "why_it_resonates": f"{name} speaks to lifters who show up every day.",
            "visual_motifs": ["chains", "sunrise"],
            "original_phrases": ["One more rep"],
            "original_route": f"An original emblem evoking {name.lower()}.",
        }
        conn.execute(
            """INSERT INTO art_topic (business_id, niche, name, category, spec, ip_basis,
                   resonance, used_count) VALUES (%s, 'gym_apparel', %s, %s, %s, %s, %s, %s)""",
            (business, name, category, Jsonb(spec), basis, resonance, used),
        )


if __name__ == "__main__":
    main()
