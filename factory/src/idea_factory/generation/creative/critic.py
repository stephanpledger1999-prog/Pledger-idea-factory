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
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import lenient
from idea_factory.generation.creative import rubric as rb

CRITIC_VERSION = "critique-v2"
# The creative overhaul (ADR 0038): the 100-point rubric, the visual desirability test and
# the art director's verdict, judged without the concept's explanation.
CRITIC_VERSION_V3 = "critique-v3"
# Evaluator prefixes of the observation-based critique (v3 adds the rubric).
CRITIC_VERSIONS = (CRITIC_VERSION, CRITIC_VERSION_V3)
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
    # ADR 0038
    rubric: rb.Rubric | None = None
    desirability: amb.Desirability | None = None
    verdict: rb.Verdict | None = None
    redirect: str = Field(default="", max_length=400)
    mundane_subject: bool | None = None


# What the critic may know about a piece when it scores it (ADR 0038): what was to be
# drawn and for what, never why (title, description, message, purposes), so the
# explanation cannot inflate the score.
BLIND_KEEP = (
    "subject", "style", "composition", "medium", "background", "product_applications",
    "audience",
)  # fmt: skip


def _brief_context(brief: dict[str, Any], *, blind: bool = False) -> dict[str, Any]:
    if blind:
        return {k: brief[k] for k in BLIND_KEEP if brief.get(k)}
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
    scoring: dict[str, Any] | None = None,
) -> str:
    """The critique instruction (the image is attached). `expected_text` None means the
    brief predates structured lettering. `check` is the fix being verified
    ({"fix": {...}, "preserve": [...]}), for the review of a refinement.

    `scoring` (ADR 0038: {"target", "minimal_ok"}) adds the 100-point rubric, the visual
    desirability test and the art director's verdict, and hides the concept's explanation
    (title, description, message, purposes, the study) from the critic."""
    blind = scoring is not None
    ctx = _brief_context(brief, blind=blind)
    if blind:
        study = ""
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
        ("What was to be drawn and for what (its explanation is withheld on purpose: judge "
         "the image a viewer would see):\n" if blind else "What it was meant to be:\n")
        + json.dumps(ctx, ensure_ascii=False)[:3000],
    ]  # fmt: skip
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
        + (
            "Be honest: name real weaknesses, and do not invent problems in a piece that works."
            if blind
            else "Do not give scores or numbers. Be honest: name real weaknesses, and do not "
            "invent problems in a piece that works."
        )
    )
    if scoring is not None:
        parts.append(
            rb.rubric_text()
            + "\nScore what you see. A plain everyday object, an empty place or a shadow "
            "as the whole image scores low on visual impact, originality and emotional "
            "impact however good its idea sounds"
            + (
                " (intentional minimalism is exempt here: judge the mark's craft)."
                if scoring.get("minimal_ok")
                else "."
            )
            + f" The target for this piece is {scoring.get('target', rb.DEFAULT_TARGET)} "
            "of 100; most generated images are not 80s.\n\n"
            + amb.desirability_text()
            + "\n\n"
            + rb.verdict_text()
            + "\nmundane_subject: true when an ordinary object or an empty place is the "
            "whole subject of the image."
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
        "Reply with only JSON in exactly this shape, with these keys and no others "
        + ("(also rubric, desirability, verdict, redirect and mundane_subject) " if blind else "")
        + "(severity is minor, major or critical; scope is region, whole, typography or "
        "color; dimension is one of the eleven keys above; box values are fractions "
        "from 0 to 1, or null):\n"
        + SHAPE
        + (',\n "fix_check": {"resolved": true, "regressions": [""], "note": ""}' if check else "")
        + (
            ',\n "direction_check": {"matches": true, "too_literal": false, '
            '"avoided_seen": [""], "off_settings": [""], "note": ""}'
            if direction
            else ""
        )
        + (SCORING_SHAPE if blind else "")
        + "}"
    )
    return "\n\n".join(parts)


# The answer's shape, spelled out: a model without schema enforcement (Codex) follows it.
SHAPE = (
    '{"seen": "",\n'
    ' "findings": [{"dimension": "composition", "observation": "", '
    '"assessment": "strong|works|mixed|weak|not_applicable", "why": "", "knowledge": [""], '
    '"improvement": ""}],\n'
    ' "preserve": [""],\n'
    ' "intentional_breaks": [{"rule": "", "effect": ""}],\n'
    ' "ai_habits": [""],\n'
    ' "text_found": "",\n'
    ' "spelling_ok": null,\n'
    ' "defects": [{"kind": "", "where": "", "severity": "minor", '
    '"box": {"x0": 0.0, "y0": 0.0, "x1": 1.0, "y1": 1.0}}],\n'
    ' "fixes": [{"target": "", "instruction": "", "scope": "region", '
    '"dimension": "execution", "priority": 1, "box": {"x0": 0.0, "y0": 0.0, "x1": 1.0, '
    '"y1": 1.0}}],\n'
    ' "summary": ""'
)


SCORING_SHAPE = (
    ',\n "rubric": {'
    + ", ".join(f'"{k}": 0' for k in rb.CATEGORIES)
    + '},\n "desirability": {'
    + ", ".join(f'"{k}": 3' for k in amb.DESIRABILITY)
    + '},\n "verdict": "approve|minor_refinement|major_revision|replace_composition|'
    'replace_subject|abandon",\n "redirect": "",\n "mundane_subject": false'
)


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


# Names models use for the eleven dimensions -> the dimension.
DIMENSION_WORDS: dict[str, str] = {
    **{d: d for d in DIMENSIONS},
    **{v.lower(): k for k, v in LABELS.items()},
    "conceptual depth": "concept", "conceptual_depth": "concept", "concept depth": "concept",
    "idea": "concept", "meaning": "concept", "colour": "color", "color harmony": "color",
    "color_harmony": "color", "colour harmony": "color", "colour_harmony": "color",
    "palette": "color", "visual impact": "impact", "visual_impact": "impact",
    "emotional expression": "emotion", "emotional_expression": "emotion",
    "emotional impact": "emotion", "emotional_impact": "emotion", "mood": "emotion",
    "audience relevance": "audience", "audience_relevance": "audience",
    "technical quality": "technical", "technical_quality": "technical",
    "craft": "execution", "rendering": "execution", "type": "typography",
    "lettering": "typography", "text": "typography",
}  # fmt: skip
_SETTINGS = (
    "interpretation", "maturity", "intensity", "detail", "gym_imagery", "anime_influence",
    "garment",
)  # fmt: skip


def _finding(f: Any, dim: str | None = None) -> dict[str, Any] | None:
    if not isinstance(f, dict):
        return None
    dim = dim or lenient.word(lenient.first(f, "dimension", "criterion", "name"), DIMENSION_WORDS)
    observation = lenient.text(lenient.first(f, "observation", "finding", "note", "comment"), 400)
    assessment = lenient.word(
        lenient.first(f, "assessment", "verdict", "rating", "level"), lenient.ASSESSMENT
    )
    if dim is None or assessment is None or len(observation) < 10:
        return None
    return {
        "dimension": dim,
        "observation": observation,
        "assessment": assessment,
        "why": lenient.text(lenient.first(f, "why", "principle", "reason"), 300),
        "knowledge": lenient.strings(f.get("knowledge"), items=3, limit=80),
        "improvement": lenient.text(lenient.first(f, "improvement", "suggestion", "fix"), 300),
    }


def _rule_break(b: Any) -> dict[str, str] | None:
    if isinstance(b, str):
        # "Off-centre figure: the empty side carries the silence" -> rule and effect.
        parts = re.split(r"\s*(?::| \u2014 | \u2013 | - )\s*", b, maxsplit=1)
        rule, effect = (parts[0], parts[1]) if len(parts) == 2 else (b, b)
        b = {"rule": rule, "effect": effect}
    if not isinstance(b, dict):
        return None
    rule = lenient.text(lenient.first(b, "rule", "break", "name", "what"), 120)
    effect = lenient.text(lenient.first(b, "effect", "why", "reason", "description"), 240)
    if len(rule) < 3:
        return None
    if len(effect) < 5:
        effect = lenient.text(rule, 240)
    return {"rule": rule, "effect": effect} if len(effect) >= 5 else None


def normalize(data: dict[str, Any]) -> dict[str, Any]:
    """The model's answer mapped onto the Critique shape (see lenient.py): unknown keys
    dropped, common variants read, items that cannot be read dropped one by one."""
    raw = data.get("findings")
    found: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        # {"composition": {...}, ...} instead of a list.
        for k, v in raw.items():
            f = _finding(v, lenient.word(k, DIMENSION_WORDS)) if isinstance(v, dict) else None
            if f:
                found.append(f)
    elif isinstance(raw, list):
        found = [f for f in (_finding(x) for x in raw) if f]
    out: dict[str, Any] = {
        "seen": lenient.text(lenient.first(data, "seen", "description", "observed"), 700),
        "findings": found[:11],
        "preserve": lenient.strings(data.get("preserve"), items=6),
        "intentional_breaks": [
            b for b in (_rule_break(x) for x in _items(data.get("intentional_breaks"))) if b
        ][:3],
        "ai_habits": lenient.strings(data.get("ai_habits"), items=5),
        "text_found": lenient.text(data.get("text_found"), 300),
        "spelling_ok": lenient.boolean(data.get("spelling_ok")),
        "defects": [d for d in (lenient.defect(x) for x in _items(data.get("defects"))) if d][:12],
        "fixes": [
            f
            for f in (
                lenient.fix(x, i, dimensions=DIMENSION_WORDS)
                for i, x in enumerate(_items(data.get("fixes")))
            )
            if f
        ][:4],
        "summary": lenient.text(data.get("summary"), 600),
    }
    fc = data.get("fix_check")
    if isinstance(fc, dict) and lenient.boolean(fc.get("resolved")) is not None:
        out["fix_check"] = {
            "resolved": lenient.boolean(fc.get("resolved")),
            "regressions": lenient.strings(fc.get("regressions"), items=4),
            "note": lenient.text(fc.get("note"), 300),
        }
    dc = data.get("direction_check")
    if isinstance(dc, dict) and lenient.boolean(dc.get("matches")) is not None:
        off = [
            s.strip().lower().replace(" ", "_")
            for s in lenient.strings(dc.get("off_settings"), items=7, limit=40)
        ]
        out["direction_check"] = {
            "matches": lenient.boolean(dc.get("matches")),
            "too_literal": bool(lenient.boolean(dc.get("too_literal"))),
            "avoided_seen": lenient.strings(dc.get("avoided_seen"), items=6, limit=120),
            "off_settings": [s for s in dict.fromkeys(off) if s in _SETTINGS],
            "note": lenient.text(dc.get("note"), 300),
        }
    # ADR 0038: the rubric, the desirability test and the art director's verdict.
    rub = _points(data.get("rubric") or data.get("scores"), RUBRIC_WORDS, rb.CATEGORIES)
    if rub is not None:
        out["rubric"] = rub
    des = _points(data.get("desirability"), DESIRABILITY_WORDS, None)
    if des is not None:
        out["desirability"] = des
    v = lenient.word(lenient.first(data, "verdict", "decision", "recommendation"), VERDICT_WORDS)
    if v:
        out["verdict"] = v
    out["redirect"] = lenient.text(lenient.first(data, "redirect", "new_direction"), 400)
    ms = lenient.boolean(data.get("mundane_subject"))
    if ms is not None:
        out["mundane_subject"] = ms
    return out


RUBRIC_WORDS: dict[str, str] = {
    **{k: k for k in rb.CATEGORIES},
    **{v[0].lower(): k for k, v in rb.CATEGORIES.items()},
    "impact": "visual_impact", "execution": "artistic_execution", "craft": "artistic_execution",
    "emotion": "emotional_impact", "storytelling": "visual_storytelling",
    "audience": "audience_brand", "brand": "audience_brand", "alignment": "audience_brand",
    "audience_and_brand_alignment": "audience_brand", "commercial": "commercial_desirability",
    "desirability": "commercial_desirability",
}  # fmt: skip
DESIRABILITY_WORDS: dict[str, str] = {k: k for k in amb.DESIRABILITY}
VERDICT_WORDS: dict[str, str] = {
    **{k: k for k in rb.VERDICTS},
    **{v[0].lower(): k for k, v in rb.VERDICTS.items()},
    "approved": "approve", "accept": "approve", "keep": "approve",
    "minor": "minor_refinement", "refine": "minor_refinement", "minor revision": "minor_refinement",
    "major": "major_revision", "revise": "major_revision", "rework": "major_revision",
    "recompose": "replace_composition", "new composition": "replace_composition",
    "new subject": "replace_subject", "reject": "abandon", "start again": "abandon",
    "abandon concept": "abandon", "start over": "abandon",
}  # fmt: skip


def _points(
    v: Any, words: dict[str, str], caps: dict[str, tuple[str, int, str]] | None
) -> dict[str, int] | None:
    """A {key: number} block read leniently; None unless every key is present. `caps`
    clamps rubric points to each category's maximum (else 1..5 for the test)."""
    if isinstance(v, list):
        v = {
            str(lenient.first(x, "category", "name", "key", "question") or ""): lenient.first(
                x, "points", "score", "value", "answer"
            )
            for x in v
            if isinstance(x, dict)
        }
    if not isinstance(v, dict):
        return None
    got: dict[str, int] = {}
    for k, x in v.items():
        key = lenient.word(str(k), words)
        n = lenient.number(x.get("points") if isinstance(x, dict) else x)
        if key is None or n is None:
            continue
        hi = caps[key][1] if caps else 5
        lo = 0 if caps else 1
        got[key] = int(max(lo, min(hi, round(n))))
    want = caps.keys() if caps else words.values()
    return got if all(k in got for k in want) else None


def _items(v: Any) -> list[Any]:
    if v in (None, "", "none"):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def parse(data: Any, known_keys: set[str] | None = None) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    try:
        r = Critique.model_validate(normalize(data))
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
    out["version"] = CRITIC_VERSION_V3 if out.get("rubric") is not None else CRITIC_VERSION
    out["score"] = rb.total(out.get("rubric"))
    out["desirability_share"] = amb.desirability_score(out.get("desirability"))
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
