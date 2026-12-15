"""The 100-point creative quality rubric and the art director's verdicts (ADR 0038).

The critic scores the finished image, not the written concept: it sees the pixels, the
product it is for, the audience and the brand, and none of the concept's explanation (its
title, description, message or the art director's stated purposes), so a clever paragraph
cannot inflate a weak image. Points per category are capped by their weight; the total is
added up here, never taken from the model.

The verdict ladder gives the art director real authority: when the idea itself is weak,
lighting and texture fixes are not offered. Verdicts the critic gives are checked against
the score and the low-effort guard, and can only be made stricter by them.

The target (80 for statement artwork) is a starting point, calibrated against the
person's own ratings with `calibrate()`.
"""

from __future__ import annotations

from statistics import mean
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RUBRIC_VERSION = "rubric-v1"

# category -> (label, maximum points, what earns them)
CATEGORIES: dict[str, tuple[str, int, str]] = {
    "visual_impact": ("Visual impact", 20,
                      "stops the eye; a strong subject, silhouette and contrast at a distance"),
    "originality": ("Originality", 15,
                    "not the first image anyone would make; no stock or generic AI imagery"),
    "artistic_execution": ("Artistic execution", 15,
                           "craft: drawing, anatomy, materials, rendering, finish"),
    "emotional_impact": ("Emotional impact", 15,
                         "the image itself makes the viewer feel something specific"),
    "composition": ("Composition", 10,
                    "focal point, hierarchy, movement, use of space and of the print area"),
    "visual_storytelling": ("Visual storytelling", 10,
                            "a moment, tension or meaning that can be read in the image"),
    "audience_brand": ("Audience and brand alignment", 10,
                       "right for who wears it and for the brand or direction"),
    "commercial_desirability": ("Commercial desirability", 5,
                                "someone would pay premium apparel prices for it"),
}  # fmt: skip
MAX_TOTAL = sum(m for _, m, _ in CATEGORIES.values())
assert MAX_TOTAL == 100  # noqa: S101

Verdict = Literal[
    "approve", "minor_refinement", "major_revision", "replace_composition",
    "replace_subject", "abandon",
]  # fmt: skip
VERDICTS: dict[str, tuple[str, str]] = {
    "approve": ("Approve", "keep it as it is"),
    "minor_refinement": ("Minor refinement",
                         "a good piece with one or two local problems a targeted fix solves"),
    "major_revision": ("Major revision",
                       "the idea holds but the rendering or several parts must be redone"),
    "replace_composition": ("Replace composition",
                            "the subject is right but the layout, viewpoint or staging fails"),
    "replace_subject": ("Replace subject",
                        "the emotion or theme is worth keeping, the subject carrying it is weak"),
    "abandon": ("Abandon and start again",
                "the underlying idea is weak; no adjustment of light, shadow or texture "
                "will save it"),
}  # fmt: skip
ORDER = tuple(VERDICTS)  # mildest first

DEFAULT_TARGET = 80
# Targets per ambition before calibration: statement pieces are held to the full bar.
TARGETS: dict[str, int] = {
    "statement": 80, "artistic": 78, "imaginative": 78, "experimental": 75,
    "commercial": 75, "minimalist": 72,
}  # fmt: skip


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visual_impact: int = Field(ge=0, le=20)
    originality: int = Field(ge=0, le=15)
    artistic_execution: int = Field(ge=0, le=15)
    emotional_impact: int = Field(ge=0, le=15)
    composition: int = Field(ge=0, le=10)
    visual_storytelling: int = Field(ge=0, le=10)
    audience_brand: int = Field(ge=0, le=10)
    commercial_desirability: int = Field(ge=0, le=5)


def total(rubric: dict[str, Any] | None) -> int | None:
    if not isinstance(rubric, dict):
        return None
    pts = 0
    for k, (_label, cap, _) in CATEGORIES.items():
        v = rubric.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return None
        pts += int(max(0, min(cap, round(float(v)))))
    return pts


def target_for(ambition: str, calibrated: int | None = None) -> int:
    """The pass mark for an ambition. A calibrated target is the statement-art target;
    the other ambitions move with it by the same amount."""
    base = TARGETS.get(ambition, DEFAULT_TARGET)
    if calibrated is not None and 40 <= calibrated <= 95:
        return int(max(40, min(95, base + calibrated - TARGETS["statement"])))
    return base


def rubric_text() -> str:
    return "Score the image on this 100-point rubric (whole points, at most the maximum):\n" + (
        "\n".join(f"- {k} (max {m}): {how}" for k, (_l, m, how) in CATEGORIES.items())
    )


def verdict_text() -> str:
    return (
        "verdict, the art director's decision (you have the authority to reject):\n"
        + "\n".join(f"- {k}: {how}" for k, (_l, how) in VERDICTS.items())
        + "\nIf the underlying idea or subject is weak, say so: do not offer lighting, "
        "shadow or texture fixes for a weak idea. redirect: for major_revision, "
        "replace_composition or replace_subject, one concrete instruction for the new "
        "version (the new composition or the new subject, keeping what is worth keeping); "
        "empty otherwise."
    )


def stricter(a: str, b: str) -> str:
    return a if ORDER.index(a) >= ORDER.index(b) else b


def decide(
    verdict: str | None,
    score: int | None,
    *,
    target: int,
    mundane: bool = False,
    minimal_allowed: bool = False,
) -> dict[str, Any]:
    """The verdict that stands: the critic's, made stricter (never milder) by the score and
    the low-effort guard. {verdict, reasons}."""
    v = verdict if verdict in VERDICTS else "approve"
    reasons: list[str] = []
    if score is not None:
        if score < target - 40:
            floor = "abandon"
        elif score < target - 25:
            floor = "replace_subject"
        elif score < target - 15:
            floor = "major_revision"
        elif score < target:
            floor = "minor_refinement"
        else:
            floor = "approve"
        if ORDER.index(floor) > ORDER.index(v):
            reasons.append(f"score {score} against a target of {target}")
            v = floor
    if mundane and not minimal_allowed and ORDER.index(v) < ORDER.index("replace_subject"):
        reasons.append("an ordinary object is the whole subject")
        v = "replace_subject"
    return {"verdict": v, "reasons": reasons}


def action(verdict: str) -> str:
    """What the pipeline does with a verdict: keep, fix (a targeted refinement),
    recompose (a fresh render of the same concept with the critic's redirect), or replace
    (the piece is set aside and the next spare concept is rendered when one is left)."""
    return {
        "approve": "keep",
        "minor_refinement": "fix",
        "major_revision": "recompose",
        "replace_composition": "recompose",
        "replace_subject": "replace",
        "abandon": "replace",
    }.get(verdict, "keep")


# Calibration ------------------------------------------------------------------------------
# A person's rating of a piece, as one number 0..100 on the same scale as the rubric.
RATING_POINTS: dict[str, int] = {
    "favorite": 92, "would_wear": 85, "approved": 85, "keep": 80, "accepted": 80,
    "vote_win": 75, "vote_tie": 60, "vote_loss": 45,
    "too_generic": 40, "weak_slogan": 60, "too_cluttered": 50, "wrong_style": 45,
    "rejected": 30, "too_literal": 40, "too_cartoony": 40, "childish": 35, "too_simple": 40,
}  # fmt: skip


def calibrate(pairs: list[tuple[int, int]], *, current: int = DEFAULT_TARGET) -> dict[str, Any]:
    """Compare rubric totals with the person's ratings ((rubric, rating) pairs, both 0..100).

    Returns the mean offset (rating - rubric), the correlation, and a suggested target:
    the lowest rubric total among the pieces the person rated as liked (rating >= 80),
    nudged to sit above most disliked ones. Fewer than 6 pairs: no suggestion."""
    out: dict[str, Any] = {"pairs": len(pairs), "current": current, "suggested": None}
    if len(pairs) < 2:
        return out
    rub = [p[0] for p in pairs]
    rat = [p[1] for p in pairs]
    out["mean_offset"] = round(mean(r - s for s, r in pairs), 1)
    mr, ma = mean(rub), mean(rat)
    cov = sum((s - mr) * (r - ma) for s, r in pairs)
    vr = sum((s - mr) ** 2 for s in rub) ** 0.5
    va = sum((r - ma) ** 2 for r in rat) ** 0.5
    out["correlation"] = round(cov / (vr * va), 2) if vr and va else None
    if len(pairs) < 6:
        return out
    liked = sorted(s for s, r in pairs if r >= 80)
    disliked = sorted(s for s, r in pairs if r < 60)
    if not liked:
        return out
    # The 25th percentile of liked pieces, but not below the 75th of disliked ones.
    lo = liked[len(liked) // 4]
    hi = disliked[(3 * len(disliked)) // 4] + 1 if disliked else 0
    out["suggested"] = int(max(50, min(92, max(lo, hi))))
    return out
