"""Observation-based critique of the actual image (pipeline v2, ADR 0032).

The reviewer looks at the rendered pixels (an image-capable model with the file attached)
and writes a critique the way a demanding, fair art director would:

- first a neutral description of what is actually in the image (so judgement follows
  looking, not the brief);
- then, for each of eleven dimensions (originality, conceptual depth, composition,
  typography, colour harmony, visual impact, execution, emotional expression, cohesion,
  audience relevance, technical quality), a specific, located observation, an
  assessment in words, the principle that explains it (citing knowledge entries) and one
  concrete improvement;
- strengths any fix must preserve, rule-breaking that works on purpose, familiar
  AI-image habits, located defects (with a box as fractions of the image), and up to four
  targeted fixes.

There is no overall number: a single score would pretend to measure artistic quality
objectively. Counts of what was found (weak dimensions, major defects, misspellings,
AI habits) are reported as counts, and people's blind preference decides comparisons.

The same call can check a fix: given what the last critique asked for and what had to be
preserved, it says whether the problem is gone and whether anything got worse.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

CRITIC_VERSION = "critique-v2"
DIMENSIONS = (
    "originality", "concept", "composition", "typography", "color", "impact",
    "execution", "emotion", "cohesion", "audience", "technical",
)  # fmt: skip
LABELS = {
    "originality": "Originality",
    "concept": "Conceptual depth",
    "composition": "Composition",
    "typography": "Typography",
    "color": "Colour harmony",
    "impact": "Visual impact",
    "execution": "Execution",
    "emotion": "Emotional expression",
    "cohesion": "Cohesion",
    "audience": "Audience relevance",
    "technical": "Technical quality",
}
ASSESSMENTS = ("strong", "works", "mixed", "weak", "not_applicable")

Dimension = Literal[
    "originality", "concept", "composition", "typography", "color", "impact",
    "execution", "emotion", "cohesion", "audience", "technical",
]  # fmt: skip


class Box(BaseModel):
    """A region as fractions of the image: 0,0 is the top left, 1,1 the bottom right."""

    model_config = ConfigDict(extra="forbid")

    x0: float = Field(ge=0, le=1)
    y0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> Box:
        if self.x1 - self.x0 < 0.01 or self.y1 - self.y0 < 0.01:
            raise ValueError("box must have x1 > x0 and y1 > y0")
        return self


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: Dimension
    observation: str = Field(min_length=10, max_length=400)
    assessment: Literal["strong", "works", "mixed", "weak", "not_applicable"]
    why: str = Field(default="", max_length=300)
    knowledge: list[str] = Field(default_factory=list, max_length=3)
    improvement: str = Field(default="", max_length=300)


class Defect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=2, max_length=60)
    where: str = Field(default="", max_length=160)
    severity: Literal["minor", "major", "critical"]
    box: Box | None = None


class Fix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: str = Field(min_length=2, max_length=160)
    instruction: str = Field(min_length=5, max_length=400)
    scope: Literal["region", "whole", "typography", "color"]
    dimension: Dimension
    priority: int = Field(ge=1, le=3)
    box: Box | None = None


class RuleBreak(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str = Field(min_length=3, max_length=120)
    effect: str = Field(min_length=5, max_length=240)


class FixCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolved: bool
    regressions: list[str] = Field(default_factory=list, max_length=4)
    note: str = Field(default="", max_length=300)


class DirectionCheck(BaseModel):
    """Does the finished image match the person's art direction settings (ADR 0033)?"""

    model_config = ConfigDict(extra="forbid")

    matches: bool
    too_literal: bool = False
    avoided_seen: list[str] = Field(default_factory=list, max_length=6)
    off_settings: list[
        Literal[
            "interpretation", "maturity", "intensity", "detail", "gym_imagery",
            "anime_influence", "garment",
        ]
    ] = Field(default_factory=list, max_length=7)  # fmt: skip
    note: str = Field(default="", max_length=300)


class Critique(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seen: str = Field(min_length=10, max_length=700)
    findings: list[Finding] = Field(min_length=4, max_length=11)
    preserve: list[str] = Field(default_factory=list, max_length=6)
    intentional_breaks: list[RuleBreak] = Field(default_factory=list, max_length=3)
    ai_habits: list[str] = Field(default_factory=list, max_length=5)
    text_found: str = Field(default="", max_length=300)
    spelling_ok: bool | None = None
    defects: list[Defect] = Field(default_factory=list, max_length=12)
    fixes: list[Fix] = Field(default_factory=list, max_length=4)
    summary: str = Field(default="", max_length=600)
    fix_check: FixCheck | None = None
    direction_check: DirectionCheck | None = None


def _brief_context(brief: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "title", "description", "subject", "style", "mood", "composition", "visual_hierarchy",
        "message", "emotional_objective", "audience", "medium", "background",
        "product_applications",
    )  # fmt: skip
    out = {k: brief[k] for k in keep if brief.get(k)}
    if brief.get("decisions"):
        out["decisions"] = [
            {"aspect": d.get("aspect"), "choice": d.get("choice"), "purpose": d.get("purpose")}
            for d in brief["decisions"]
        ]
    return out


def prompt(
    brief: dict[str, Any],
    *,
    expected_text: str | None,
    brand: str = "",
    study: str = "",
    knowledge: str = "",
    check: dict[str, Any] | None = None,
    direction: str = "",
) -> str:
    """The critique instruction (the image is attached). `expected_text` None means the
    brief predates structured lettering. `check` is the fix being verified
    ({"fix": {...}, "preserve": [...]}), for the review of a refinement."""
    ctx = _brief_context(brief)
    if expected_text is None and brief.get("render_prompt"):
        ctx["render_prompt"] = brief["render_prompt"]
    text_line = (
        f'The intended text is exactly: "{expected_text}". Read every word in the image and '
        "compare letter by letter; set spelling_ok."
        if expected_text
        else "The piece should contain no text; report any text you see in text_found and "
        "leave spelling_ok null."
        if expected_text is not None
        else "The brief does not record its lettering separately: take any intended words "
        "from its render_prompt and check them letter by letter."
    )
    parts = [
        "ART CRITIQUE. Look carefully at the attached image as a demanding, fair art "
        "director and critic. Judge the image itself, not the brief: describe only what you "
        "can actually see.",
        "What it was meant to be:\n" + json.dumps(ctx, ensure_ascii=False)[:3000],
    ]
    if study:
        parts.append("What the person wanted and for whom:\n" + study[:1500])
    parts.append(text_line)
    if brand:
        parts.append(f"Brand identity it should stay consistent with: {brand[:800]}")
    if knowledge:
        parts.append(
            "Principles behind this piece and what to look for (cite keys in findings when "
            "one explains what you see):\n" + knowledge[:4000]
        )
    if direction:
        parts.append(
            "The person's art direction for this piece (compare the image with it):\n"
            + direction[:2000]
            + "\nFill direction_check: matches (true only if the image follows these "
            "settings), too_literal (it just illustrates the words or the obvious props), "
            "avoided_seen (looks from the avoid list you can actually see), off_settings "
            "(which settings it misses: interpretation, maturity, intensity, detail, "
            "gym_imagery, anime_influence, garment), note (one sentence). When it misses "
            "the direction, make fixes[0] the change that brings it closest without "
            "redrawing the whole piece."
        )
    parts.append(
        "Write:\n"
        "- seen: a neutral description of what is in the image (subject, layout, colours, "
        "marks, text), before any judgement.\n"
        "- findings: one per dimension ("
        + ", ".join(f"{k} = {v}" for k, v in LABELS.items())
        + "). observation: something specific and visible, with where it is (not a general "
        "statement). assessment: strong, works, mixed, weak, or not_applicable (typography "
        "without text, cohesion for a single unrelated piece). why: the principle that "
        "explains it, in plain words. knowledge: the keys that apply, if any. improvement: "
        "one concrete change, or empty when nothing needs to change.\n"
        "- preserve: the strengths any fix must keep.\n"
        "- intentional_breaks: rules the piece breaks on purpose that work (these are "
        "strengths, not faults).\n"
        "- ai_habits: familiar AI-image habits you can see (generic glow or aura, plastic "
        "rendering, uniform over-detail, default centred pose, style mush), or none.\n"
        "- defects: concrete faults (extra fingers, warped equipment, melted letters, halo "
        "around a cut-out, smudges, cropped elements) with where, severity and a box "
        "{x0, y0, x1, y1} as fractions of the image width and height (0,0 = top left) "
        "around the fault.\n"
        "- fixes: up to 4 targeted fixes that would most improve THIS image without "
        "redrawing it: region (one area, give its box), whole, typography (lettering "
        "only) or color; each tied to a dimension; priority 1 first. A strong piece may "
        "need none.\n"
        "- summary: two sentences a non-designer understands: what works and what would "
        "make it better.\n"
        "Do not give scores or numbers. Be honest: name real weaknesses, and do not invent "
        "problems in a piece that works."
    )
    if check:
        fix = check.get("fix") or {}
        parts.append(
            "This image is a revision made to fix one problem: "
            f"{fix.get('target', '')}: {fix.get('instruction', '')}. "
            + (
                "These strengths had to be preserved: " + "; ".join(check["preserve"]) + ". "
                if check.get("preserve")
                else ""
            )
            + "Fill fix_check: resolved = true only if that specific problem is gone; "
            "regressions = anything that got worse (a preserved strength lost, new "
            "defects); note = one sentence."
        )
    parts.append(
        'Reply with only JSON: {"seen": "", "findings": [...], "preserve": [...], '
        '"intentional_breaks": [...], "ai_habits": [...], "text_found": "", '
        '"spelling_ok": true|false|null, "defects": [...], "fixes": [...], "summary": ""'
        + (', "fix_check": {...}' if check else "")
        + (', "direction_check": {...}' if direction else "")
        + "}"
    )
    return "\n\n".join(parts)


def counts(review: dict[str, Any]) -> dict[str, int]:
    """What was found, counted (never a quality score)."""
    found = review.get("findings") or []
    return {
        "strong": sum(1 for f in found if f["assessment"] == "strong"),
        "works": sum(1 for f in found if f["assessment"] == "works"),
        "mixed": sum(1 for f in found if f["assessment"] == "mixed"),
        "weak": sum(1 for f in found if f["assessment"] == "weak"),
        "major_defects": sum(
            1 for d in review.get("defects") or [] if d["severity"] in ("major", "critical")
        ),
        "ai_habits": len(review.get("ai_habits") or []),
        "misspelled": 1 if review.get("spelling_ok") is False else 0,
        "off_direction": 1 if (review.get("direction_check") or {}).get("matches") is False else 0,
    }


def parse(data: Any, known_keys: set[str] | None = None) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    try:
        r = Critique.model_validate(data)
    except ValidationError:
        return None
    out: dict[str, Any] = r.model_dump()
    seen_dims: set[str] = set()
    findings = []
    for f in out["findings"]:
        if f["dimension"] in seen_dims:
            continue
        seen_dims.add(f["dimension"])
        if known_keys is not None:
            f["knowledge"] = [k for k in f["knowledge"] if k in known_keys]
        findings.append(f)
    out["findings"] = sorted(findings, key=lambda f: DIMENSIONS.index(f["dimension"]))
    out["overall"] = None
    out["counts"] = counts(out)
    out["version"] = CRITIC_VERSION
    return out


def knowledge_keys(review: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    for f in review.get("findings") or []:
        keys += f.get("knowledge") or []
    return list(dict.fromkeys(keys))


def needs_fix(review: dict[str, Any]) -> dict[str, Any] | None:
    """The one fix worth an automatic refinement, chosen from named problems (never from
    a score): wrong lettering first, then a major or critical defect, then a dimension
    assessed weak. Region fixes need a box (the mask is built from it)."""
    fixes = sorted(review.get("fixes") or [], key=lambda f: f["priority"])

    def usable(f: dict[str, Any]) -> bool:
        return f["scope"] != "region" or f.get("box") is not None

    if review.get("spelling_ok") is False:
        for f in fixes:
            if f["scope"] == "typography":
                return dict(f)
        return {
            "target": "the lettering",
            "instruction": "correct the lettering so every letter matches the intended text",
            "scope": "typography",
            "dimension": "typography",
            "priority": 1,
            "box": None,
        }
    majors = [d for d in review.get("defects") or [] if d["severity"] in ("major", "critical")]
    if majors:
        for f in fixes:
            if usable(f) and (
                f["dimension"] in ("execution", "technical") or f["scope"] == "region"
            ):
                return dict(f)
        d = next((d for d in majors if d.get("box")), None)
        if d is not None:
            return {
                "target": d["where"] or d["kind"],
                "instruction": f"repair the {d['kind']} so it looks correct and intentional",
                "scope": "region",
                "dimension": "execution",
                "priority": 1,
                "box": d["box"],
            }
    dc = review.get("direction_check") or {}
    if dc.get("matches") is False:
        # Missing the person's art direction is the next most important problem; the
        # critic puts the change that brings it closest first.
        for f in fixes:
            if usable(f):
                return dict(f)
    weak = {f["dimension"] for f in review.get("findings") or [] if f["assessment"] == "weak"}
    for f in fixes:
        if usable(f) and f["dimension"] in weak:
            return dict(f)
    return None


def kept(check_review: dict[str, Any] | None) -> bool:
    """Whether a revision replaces the original: its review confirms the problem is gone
    and nothing that had to be preserved got worse."""
    if not check_review:
        return False
    fc = check_review.get("fix_check") or {}
    return bool(fc.get("resolved")) and not fc.get("regressions")


def refine_instruction(fix: dict[str, Any], expected_text: str | None, preserve: list[str]) -> str:
    """A whole-image, lettering or colour fix: the image model edits the attached image."""
    keep = (
        f' Keep the lettering exactly "{expected_text}".'
        if expected_text and fix["scope"] != "typography"
        else ""
    )
    fix_text = (
        f' The text must read exactly "{expected_text}", spelled letter for letter.'
        if expected_text and fix["scope"] == "typography"
        else ""
    )
    strengths = " Preserve these strengths: " + "; ".join(preserve) + "." if preserve else ""
    return (
        "Edit the attached artwork. Keep everything else exactly as it is: the same "
        "composition, subject, pose, style, colours and every element not mentioned here."
        f" Change only this: {fix['target']}: {fix['instruction']}.{fix_text}{keep}"
        f"{strengths} Same size and aspect ratio. No signature or watermark."
    )
