"""Semantic similarity (ADR 0024): calibration on the benchmark, controlled backfill, model
switching, and that lexical figures are labelled as lexical."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest

from idea_factory import cli
from idea_factory.knowledge import semantic as sem
from idea_factory.knowledge.embeddings import (
    ACTIVE_KEY,
    EmbedderUnavailable,
    HashingEmbedder,
    active_embedder,
    active_model,
    get_embedder,
    register_embedder,
    thresholds_for,
)
from tests.integration.test_api import setup_db  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


class _Named(HashingEmbedder):
    """A stand-in 'second model' (hashing at another size) so tests need no download."""

    @property
    def name(self) -> str:
        return "test-model-64"


def test_benchmark_shows_the_hashing_model_misses_paraphrases() -> None:
    cal = sem.calibrate(get_embedder("hashing-v1-512"), sem.load_benchmark())
    # Paraphrased duplicates share few words: the lexical model scores them far below
    # variants that share most words. This is why its figures are not "semantic".
    assert cal.mean_by_label["duplicate"] < cal.mean_by_label["variant"] - 0.2
    assert cal.pairs >= 40
    assert not cal.auto_duplicates


def test_calibrate_backfill_and_use_a_model(setup_db: UUID) -> None:  # noqa: F811
    from idea_factory.api.context import database_url

    register_embedder(_Named(64))
    with psycopg.connect(database_url(), autocommit=True) as c:
        env = "development"
        model = "test-model-64"
        # Not calibrated: never used for duplicates, and can't be switched on.
        assert thresholds_for(c, env, model) is None
        with pytest.raises(sem.NotReady, match="calibrate"):
            sem.use(c, env, setup_db, model, "test")
        cal = sem.calibrate(get_embedder(model), sem.load_benchmark())
        sem.save_calibration(c, env, cal, "test")
        t = thresholds_for(c, env, model)
        assert t is not None
        assert t.duplicate == 1.01
        # Calibrated but not covering the ideas yet.
        with pytest.raises(sem.NotReady, match="backfill"):
            sem.use(c, env, setup_db, model, "test")
        statuses = c.execute("SELECT id, status FROM idea ORDER BY id").fetchall()
        assert sem.backfill(c, setup_db, get_embedder(model), limit=2) == 2
        n = sem.backfill(c, setup_db, get_embedder(model))  # continues where it stopped
        have, total = sem.coverage(c, setup_db, model)
        assert have == total
        assert total > 0
        assert n >= 1
        assert sem.backfill(c, setup_db, get_embedder(model)) == 0
        # Backfill marks nothing.
        assert c.execute("SELECT id, status FROM idea ORDER BY id").fetchall() == statuses
        sem.use(c, env, setup_db, model, "test")
        assert active_model(c, env) == model
        emb, th = active_embedder(c, env)
        assert emb.name == model
        assert th.duplicate == 1.01
        # The candidate report and relationship pass run and mark nothing either.
        sem.duplicate_candidates(c, setup_db, model, th)
        sem.relate(c, setup_db, model, th)
        assert c.execute("SELECT id, status FROM idea ORDER BY id").fetchall() == statuses


def test_unknown_or_uncalibrated_active_model_falls_back_to_hashing(
    setup_db: UUID,  # noqa: F811
) -> None:
    from idea_factory.api.context import database_url

    with psycopg.connect(database_url(), autocommit=True) as c:
        c.execute(
            """INSERT INTO setting (environment, key, value, updated_by)
               VALUES ('development', %s, '"local-bge-small-en-v1.5"', 'test')""",
            (ACTIVE_KEY,),
        )
        emb, _ = active_embedder(c, "development")
        assert emb.name == "hashing-v1-512"


def test_report_labels_lexical_similarity(
    setup_db: UUID,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli.main(["report", "--hours", "1"])
    out = capsys.readouterr().out
    assert "hashing-v1-512, lexical (shared words), not semantic" in out


def test_local_semantic_model_ranks_meaning() -> None:
    """The real local model (downloaded once). Skipped where it can't be fetched."""
    emb = get_embedder("local-bge-small-en-v1.5")
    try:
        cal = sem.calibrate(emb, sem.load_benchmark())
    except EmbedderUnavailable as e:
        pytest.skip(str(e))
    lexical = sem.calibrate(get_embedder("hashing-v1-512"), sem.load_benchmark())
    assert cal.ranking_accuracy > lexical.ranking_accuracy + 0.1
    assert cal.mean_by_label["duplicate"] > cal.mean_by_label["unrelated"] + 0.15


def test_artwork_visual_similarity(setup_db: UUID, tmp_path: object) -> None:  # noqa: F811
    """Image vectors per master file; finds the colour version, refuses nothing silently.
    Uses a stand-in image embedder (edge grid) so no download is needed;
    the real CLIP model is exercised in test_local_image_model_*."""
    from pathlib import Path

    from PIL import Image, ImageDraw, ImageOps

    from idea_factory.api.context import database_url
    from idea_factory.knowledge import visual_similarity as vs
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    root = Path(str(tmp_path)) / "assets"

    class Grid:
        name = vs.IMAGE_MODEL

        def embed(self, paths: list[Path]) -> list[list[float]]:
            out = []
            for p in paths:
                im = ImageOps.grayscale(Image.open(p)).resize((16, 33))
                g = list(im.tobytes())
                # Edge strength (the same under inverted colours, different for new shapes)
                px = [abs(g[i] - g[i + 1]) + abs(g[i] - g[i + 16]) for i in range(len(g) - 16)]
                n = sum(x * x for x in px) ** 0.5 or 1.0
                out.append([x / n for x in px])
            return out

    def art(c: psycopg.Connection, title: str, img: Image.Image, parent: UUID | None) -> UUID:
        src = Path(str(tmp_path)) / f"{title}.png"
        img.save(src)
        stored = store_file(root, src)
        asset = record_asset(
            c,
            stored,
            AssetLineage(
                business_id=setup_db, kind="concept", brief=title, prompt=title,
                prompt_version="t", provider="test", license_terms="own", created_by="test",
            ),
        )  # fmt: skip
        row = c.execute(
            """INSERT INTO artwork (business_id, title, description, mode, style, subject,
                   master_asset_id, prompt, brief, provider, ip_basis, parent_artwork_id,
                   relation_to_parent, created_by)
               VALUES (%s, %s, '', 'fine_art', 'ink', 'wolf', %s, '', '{}', 'test',
                       'original', %s, %s, 'test') RETURNING id""",
            (setup_db, title, asset, parent, "variation" if parent else None),
        ).fetchone()
        assert row is not None
        return UUID(str(row[0]))

    base = Image.new("RGB", (256, 512), (240, 240, 240))
    ImageDraw.Draw(base).ellipse((40, 100, 220, 300), fill=(10, 10, 10))
    other = Image.new("RGB", (256, 512), (240, 240, 240))
    ImageDraw.Draw(other).rectangle((0, 380, 256, 512), fill=(10, 10, 10))
    with psycopg.connect(database_url(), autocommit=True) as c:
        a = art(c, "wolf", base, None)
        b = art(c, "wolf dark", ImageOps.invert(base), a)
        o = art(c, "stripes", other, None)
        n, problems = vs.embed_missing(c, setup_db, root, embedder=Grid())
        assert (n, problems) == (3, [])
        assert vs.embed_missing(c, setup_db, root, embedder=Grid())[0] == 0  # idempotent
        found = vs.similar(c, a)
        assert next(m.artwork_id for m in found) == b
        assert found[0].relation == "variation"
        assert found[-1].artwork_id == o
        dups = vs.duplicates(c, setup_db, threshold=0.9)
        assert [(d["a"], d["b"]) for d in dups] == [tuple(sorted((str(a), str(b))))]


def test_local_image_model_finds_the_resized_copy(tmp_path: object) -> None:
    from pathlib import Path

    from PIL import Image, ImageDraw

    from idea_factory.knowledge import visual_similarity as vs

    d = Path(str(tmp_path))
    im = Image.new("RGB", (512, 512), (240, 240, 240))
    ImageDraw.Draw(im).ellipse((150, 120, 360, 330), fill=(20, 20, 20))
    im.save(d / "a.png")
    im.resize((200, 200)).save(d / "small.png")
    stripes = Image.new("RGB", (512, 512), (30, 90, 200))
    for i in range(0, 512, 40):
        ImageDraw.Draw(stripes).rectangle((i, 0, i + 20, 512), fill=(250, 200, 0))
    stripes.save(d / "stripes.png")
    try:
        va, vb, vc = vs.ImageEmbedder().embed([d / "a.png", d / "small.png", d / "stripes.png"])
    except EmbedderUnavailable as e:
        pytest.skip(str(e))

    def cos(x: list[float], y: list[float]) -> float:
        return sum(p * q for p, q in zip(x, y, strict=True))

    assert cos(va, vb) >= vs.SAME_PICTURE
    assert cos(va, vc) < vs.LOOKS_ALIKE


def _calibrated_test_model(c: psycopg.Connection, env: str, business: UUID) -> str:
    register_embedder(_Named(64))
    model = "test-model-64"
    sem.save_calibration(c, env, sem.calibrate(get_embedder(model), sem.load_benchmark()), "t")
    sem.backfill(c, business, get_embedder(model))
    sem.backfill(c, business, get_embedder("hashing-v1-512"))
    return model


def test_both_checks_together_still_mark_a_word_for_word_copy(setup_db: UUID) -> None:  # noqa: F811
    from idea_factory.api.context import database_url
    from idea_factory.knowledge.embeddings import (
        Thresholds,
        embed_idea,
        link_idea,
        method,
        with_lexical,
    )
    from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea

    env = "development"
    with psycopg.connect(database_url(), autocommit=True) as c:
        model = _calibrated_test_model(c, env, setup_db)

        def idea(title: str) -> UUID:
            return create_idea(
                c,
                business_id=setup_db,
                environment=env,
                lane=Lane.ESTABLISHED,
                content=IdeaContent(
                    title=title,
                    summary="Engraved walnut keepsake box for a retiring firefighter crew.",
                    body={},
                ),
                origin=Origin(created_by="t"),
            )

        original = idea("Firefighter crew keepsake box")
        for e in (get_embedder(model), get_embedder("hashing-v1-512")):
            link_idea(c, original, e, thresholds_for(c, env, e.name) or Thresholds())

        # Semantic only: the calibrated model never marks duplicates (no 90% precision).
        sem.set_method(c, env, setup_db, "semantic", model, "t")
        assert method(c, env) == "semantic"
        emb, t = active_embedder(c, env)
        assert with_lexical(c, env, emb) == []
        copy1 = idea("Firefighter crew keepsake box")
        embed_idea(c, copy1, get_embedder("hashing-v1-512"))  # as the workflow always does
        link_idea(c, copy1, emb, t)
        status = c.execute("SELECT status FROM idea WHERE id = %s", (copy1,)).fetchone()
        assert status == ("active",)

        # Both: the word-overlap pass runs after it and marks the copy.
        sem.set_method(c, env, setup_db, "both", model, "t")
        assert method(c, env) == "both"
        emb, t = active_embedder(c, env)
        assert emb.name == model
        extra = with_lexical(c, env, emb)
        assert [e.name for e, _ in extra] == ["hashing-v1-512"]
        copy2 = idea("Firefighter crew keepsake box")
        link_idea(c, copy2, emb, t)
        for e, et in extra:
            link_idea(c, copy2, e, et)
        status = c.execute("SELECT status FROM idea WHERE id = %s", (copy2,)).fetchone()
        assert status == ("duplicate",)
        # One similarity edge per pair, whichever check found it first.
        pairs = c.execute(
            """SELECT source_id, target_id, count(*) FROM idea_edge
               WHERE source_id = %s AND kind IN ('similar_to', 'variant_of')
               GROUP BY 1, 2 HAVING count(*) > 1""",
            (copy2,),
        ).fetchall()
        assert pairs == []

        # Word overlap only switches the semantic model off and "both" with it.
        sem.set_method(c, env, setup_db, "lexical", model, "t")
        assert (method(c, env), active_model(c, env)) == ("lexical", "hashing-v1-512")
        with pytest.raises(sem.NotReady, match="semantic model"):
            sem.set_method(c, env, setup_db, "both", "hashing-v1-512", "t")


def test_similarity_choice_from_the_app(setup_db: UUID, tmp_path: object) -> None:  # noqa: F811
    from pathlib import Path

    from fastapi.testclient import TestClient

    from idea_factory.api.app import create_app
    from idea_factory.api.context import database_url

    h = {"X-Factory-Client": "command-center"}
    with psycopg.connect(database_url(), autocommit=True) as c:
        model = _calibrated_test_model(c, "development", setup_db)
    ui = Path(str(tmp_path)) / "no-ui"
    with TestClient(create_app(ui_dir=ui), base_url="http://127.0.0.1") as client:
        got = client.get("/api/similarity").json()
        assert got["method"] == "lexical"
        names = {mm["name"]: mm for mm in got["models"]}
        assert names["hashing-v1-512"]["kind"] == "lexical"
        # Only operators may change it.
        r = client.put("/api/similarity", json={"actor": "Nobody", "method": "both"}, headers=h)
        assert r.status_code == 403
        r = client.put(
            "/api/similarity",
            json={"actor": "Stephan", "method": "both", "model": model},
            headers=h,
        )
        assert r.status_code == 200, r.text
        assert (r.json()["method"], r.json()["active_model"]) == ("both", model)
        assert "and lexical" in client.get("/api/metrics").json()["similarity_basis"]
        r = client.put(
            "/api/similarity", json={"actor": "Stephan", "method": "semantic"}, headers=h
        )
        assert (r.json()["method"], r.json()["active_model"]) == ("semantic", model)
        r = client.put(
            "/api/similarity",
            json={"actor": "Stephan", "method": "both", "model": "nope"},
            headers=h,
        )
        assert r.status_code == 422
