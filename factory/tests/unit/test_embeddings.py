"""Hashing embedder: deterministic, normalized, and lexically sensible."""

from __future__ import annotations

import math

from hypothesis import given
from hypothesis import strategies as st

from idea_factory.knowledge.embeddings import HashingEmbedder, to_pgvector


def _cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@given(st.text(min_size=1, max_size=200))
def test_unit_length_and_deterministic(text: str) -> None:
    e = HashingEmbedder(64)
    (a,) = e.embed([text])
    (b,) = e.embed([text])
    assert a == b
    norm = math.sqrt(sum(v * v for v in a))
    assert norm == 0 or math.isclose(norm, 1.0, rel_tol=1e-9)


def test_similar_text_scores_higher_than_unrelated() -> None:
    e = HashingEmbedder()
    base, reworded, other = e.embed(
        [
            "Engraved walnut anniversary cutting board with names and wedding date",
            "Walnut cutting board engraved with the couple's names and anniversary date",
            "Glow in the dark hiking trail markers for scout troops",
        ]
    )
    assert _cos(base, reworded) > 0.5
    assert _cos(base, other) < 0.3


def test_pgvector_literal() -> None:
    assert to_pgvector([1.0, 0.5, -0.25]) == "[1,0.5,-0.25]"
