"""Generation quality modes (ADR 0030).

Five plain-language modes decide how much creative development happens before and after
an image is made. Higher modes spend more reasoning and review calls, never more images
than the person asked for (refinement makes at most one extra render per piece, counted
against the run's call limit like everything else).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

QualityModeName = Literal[
    "quick", "balanced", "high_quality", "deep_exploration", "brand_consistent"
]


CANDIDATE_CAP = 36  # a batch of four pieces at most: 9 per piece
CANDIDATE_CHUNK = 12  # candidates per concept call (and per critique call)


@dataclass(frozen=True)
class QualityMode:
    name: str
    label: str
    help: str
    concept_stage: bool  # text concepts, critique and art direction before rendering
    concepts_per_piece: int
    alternatives: bool  # a second round of radically different alternatives
    director: bool  # vision review of every rendered piece
    refine: int  # targeted refinement renders per piece, at most
    brand_locked: bool = False
    # Pipeline v2 since the creative overhaul (ADR 0038): competing candidates written per
    # piece before one is chosen, and how many times per piece the art director may have
    # a rejected image recomposed or replaced by a spare concept.
    candidates_per_piece: int = 8
    redo: int = 1

    def candidate_count(self, pieces: int) -> int:
        """8 to 12 candidates per piece, at most CANDIDATE_CAP for a whole batch."""
        return max(8, min(CANDIDATE_CAP, pieces * self.candidates_per_piece))

    def candidate_calls(self, pieces: int) -> int:
        """Concept and critique calls for the candidates, written CANDIDATE_CHUNK at a time."""
        chunks = -(-self.candidate_count(pieces) // CANDIDATE_CHUNK)
        return 2 * chunks

    def concept_count(self, pieces: int) -> int:
        # At most 20 per call to keep the concept call focused, but never fewer than the
        # pieces asked for (a large direct request still gets one concept per piece).
        return max(6, min(max(20, pieces), pieces * self.concepts_per_piece))

    def reasoning_calls(self) -> int:
        """Text calls per batch before rendering."""
        if not self.concept_stage:
            return 1
        return 3 + (1 if self.alternatives else 0)

    def calls_per_piece(self) -> int:
        """Calls per rendered piece: the render, the review, and a refinement + its review."""
        return 1 + (1 if self.director else 0) + self.refine * (2 if self.director else 1)


MODES: dict[str, QualityMode] = {
    m.name: m
    for m in (
        QualityMode(
            "quick",
            "Quick exploration",
            "Straight to images from short briefs. Fastest, least developed.",
            concept_stage=False,
            concepts_per_piece=1,
            alternatives=False,
            director=False,
            refine=0,
            candidates_per_piece=0,
            redo=0,
        ),
        QualityMode(
            "balanced",
            "Balanced creation",
            "Writes and critiques several concepts first, renders only the best, then reviews "
            "each image.",
            concept_stage=True,
            concepts_per_piece=3,
            alternatives=False,
            director=True,
            refine=0,
        ),
        QualityMode(
            "high_quality",
            "High-quality design",
            "More concepts, detailed art direction, image review and one targeted fix when "
            "the review finds a clear problem.",
            concept_stage=True,
            concepts_per_piece=4,
            alternatives=False,
            director=True,
            refine=1,
            candidates_per_piece=10,
        ),
        QualityMode(
            "deep_exploration",
            "Deep creative exploration",
            "Many concepts across many strategies plus a round of radical alternatives "
            "before choosing. Best for discovering new directions.",
            concept_stage=True,
            concepts_per_piece=6,
            alternatives=True,
            director=True,
            refine=0,
            candidates_per_piece=12,
        ),
        QualityMode(
            "brand_consistent",
            "Brand-consistent generation",
            "Concepts stay inside the brand or project identity; related pieces may share "
            "style and palette on purpose.",
            concept_stage=True,
            concepts_per_piece=3,
            alternatives=False,
            director=True,
            refine=1,
            brand_locked=True,
        ),
    )
}
DEFAULT_MODE = "balanced"


def get(name: str | None) -> QualityMode:
    return MODES.get(name or DEFAULT_MODE, MODES[DEFAULT_MODE])
