"""Visual similarity of artwork with a local image model (ADR 0024).

CLIP ViT-B/32 (image tower, ONNX, run on the CPU through fastembed; ~350 MB downloaded
once) turns each artwork's master file into a vector. Uses:

- `similar(...)`: the artwork that looks most alike, for search and for "more like this";
- `duplicates(...)`: pairs that are almost certainly the same picture (a resize, a colour
  version, a re-export), for a person to review. Nothing is marked automatically.

Thresholds are provisional: measured on a small synthetic check (resized copy 0.99,
inverted colours 0.96, the same motif moved and recoloured 0.89, unrelated 0.55-0.75), not
yet on a labelled set of real artwork. They are settings so they can be calibrated.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql

from idea_factory.knowledge.embeddings import EmbedderUnavailable, model_cache_dir, to_pgvector

# "-flat": transparent art is flattened onto mid-grey first (see `_flatten`). Vectors
# stored under the earlier name read only the colour channels and are ignored.
IMAGE_MODEL = "local-clip-vit-b-32-flat"
BACKDROP = (128, 128, 128)
_MODEL_ID = "Qdrant/clip-ViT-B-32-vision"
DIMS = 512
SAME_PICTURE = 0.95  # provisional
LOOKS_ALIKE = 0.85  # provisional


class ImageEmbedder:
    def __init__(self) -> None:
        self._model: Any = None

    @property
    def name(self) -> str:
        return IMAGE_MODEL

    def embed(self, paths: list[Path]) -> list[list[float]]:
        if self._model is None:
            try:
                from fastembed import ImageEmbedding

                self._model = ImageEmbedding(_MODEL_ID, cache_dir=model_cache_dir())
            except Exception as exc:  # any download or load failure
                raise EmbedderUnavailable(f"{_MODEL_ID} could not be loaded: {exc}") from exc
        import tempfile

        out = []
        with tempfile.TemporaryDirectory() as tmp:
            flat = [_flatten(p, Path(tmp) / f"{i}.png") for i, p in enumerate(paths)]
            vectors = list(self._model.embed([str(p) for p in flat]))
        for v in vectors:
            row = [float(x) for x in v]
            norm = sum(x * x for x in row) ** 0.5 or 1.0
            out.append([x / norm for x in row])
        return out


def _flatten(src: Path, dest: Path) -> Path:
    """The picture as a person sees it. Ink separations and colour versions are
    transparent PNGs whose colour channels are one flat ink colour, with the design only in
    the alpha channel; read without alpha every white-ink file looks the same. Mid-grey
    keeps both white and black ink visible."""
    from PIL import Image

    with Image.open(src) as im:
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            base = Image.new("RGBA", rgba.size, (*BACKDROP, 255))
            Image.alpha_composite(base, rgba).convert("RGB").save(dest)
            return dest
    return src


_EMBEDDER = ImageEmbedder()


def embed_missing(
    conn: psycopg.Connection,
    business: UUID,
    asset_root: Path,
    *,
    limit: int = 200,
    embedder: Any = None,
) -> tuple[int, list[str]]:
    """Embed artwork whose current master has no vector from the model yet.
    Returns (embedded, problems)."""
    emb = embedder or _EMBEDDER
    rows = conn.execute(
        """SELECT w.id, a.storage_path, a.sha256 FROM artwork w
           JOIN asset a ON a.id = w.master_asset_id
           WHERE w.business_id = %s
             AND NOT EXISTS (SELECT 1 FROM artwork_embedding e WHERE e.artwork_id = w.id
                             AND e.model = %s AND e.sha256 = a.sha256)
           ORDER BY w.created_at LIMIT %s""",
        (business, emb.name, limit),
    ).fetchall()
    problems: list[str] = []
    todo = []
    for art_id, rel, sha in rows:
        path = asset_root / rel
        if path.is_file():
            todo.append((art_id, path, sha))
        else:
            problems.append(f"{art_id}: master file missing ({rel})")
    done = 0
    for i in range(0, len(todo), 16):
        chunk = todo[i : i + 16]
        for (art_id, _, sha), vec in zip(chunk, emb.embed([p for _, p, _ in chunk]), strict=True):
            conn.execute(
                """INSERT INTO artwork_embedding (artwork_id, business_id, model, sha256, dims,
                       vec) VALUES (%s, %s, %s, %s, %s, %s::vector) ON CONFLICT DO NOTHING""",
                (art_id, business, emb.name, sha, len(vec), to_pgvector(vec)),
            )
            done += 1
    return done, problems


@dataclass(frozen=True)
class Match:
    artwork_id: UUID
    title: str
    similarity: float
    relation: str | None  # 'derived' etc. when one is made from the other


_CURRENT = """JOIN artwork w ON w.id = e.artwork_id
              JOIN asset a ON a.id = w.master_asset_id AND a.sha256 = e.sha256"""


def similar(
    conn: psycopg.Connection, artwork_id: UUID, *, k: int = 12, model: str = IMAGE_MODEL
) -> list[Match]:
    row = conn.execute(
        f"SELECT e.business_id, e.vec::text FROM artwork_embedding e {_CURRENT} "  # noqa: S608
        "WHERE e.artwork_id = %s AND e.model = %s",
        (artwork_id, model),
    ).fetchone()
    if row is None:
        return []
    q = sql.SQL(
        """SELECT w.id, w.title, 1 - ((e.vec::vector({d})) <=> %s::vector({d})),
                  CASE WHEN w.parent_artwork_id = %s THEN w.relation_to_parent
                       WHEN w.id = (SELECT parent_artwork_id FROM artwork WHERE id = %s)
                       THEN 'parent' END
           FROM artwork_embedding e
           JOIN artwork w ON w.id = e.artwork_id
           JOIN asset a ON a.id = w.master_asset_id AND a.sha256 = e.sha256
           WHERE e.business_id = %s AND e.model = %s AND w.id <> %s
              AND w.status <> 'quarantined'
           ORDER BY (e.vec::vector({d})) <=> %s::vector({d}) LIMIT %s"""
    ).format(d=sql.Literal(DIMS))
    rows = conn.execute(
        q, (row[1], artwork_id, artwork_id, row[0], model, artwork_id, row[1], k)
    ).fetchall()
    return [Match(r[0], r[1], round(float(r[2]), 4), r[3]) for r in rows]


def duplicates(
    conn: psycopg.Connection,
    business: UUID,
    *,
    threshold: float = SAME_PICTURE,
    model: str = IMAGE_MODEL,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Pairs that look like the same picture, most alike first (versions of one artwork
    included, labelled, so a person sees them for what they are)."""
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT e.artwork_id FROM artwork_embedding e {_CURRENT} "  # noqa: S608
            "WHERE e.business_id = %s AND e.model = %s AND w.status <> 'quarantined'",
            (business, model),
        )
    ]
    seen: set[tuple[UUID, UUID]] = set()
    out: list[dict[str, Any]] = []
    for art in ids:
        for m in similar(conn, art, k=5, model=model):
            if m.similarity < threshold:
                break
            key = (min(art, m.artwork_id), max(art, m.artwork_id))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "a": str(key[0]),
                    "b": str(key[1]),
                    "similarity": m.similarity,
                    "relation": m.relation,
                }
            )
    out.sort(key=lambda d: -float(d["similarity"]))
    return out[:limit]
