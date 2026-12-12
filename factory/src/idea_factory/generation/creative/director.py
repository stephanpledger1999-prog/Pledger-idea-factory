"""Visual quality director: a vision review of the rendered artwork itself (ADR 0030).

The image model looks at the actual pixels (Codex with the image attached, analysis only)
and scores composition, originality, aesthetics, emotional impact, typography and
spelling, hierarchy, anatomy or structure, artifacts, background, brief compliance, brand
consistency and likely manufacturing suitability, each with an explanation, and suggests
specific edits instead of a full regeneration. Technical readiness is measured separately
(`knowledge.technical`); a high score here is not production readiness.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.creative import lenient

DIRECTOR_VERSION = "director-v1"
CRITERIA = (
    "composition", "originality", "aesthetic", "emotional_impact", "typography",
    "visual_hierarchy", "anatomy_structure", "artifacts", "background", "brief_compliance",
    "brand_consistency", "manufacturing_suitability",
)  # fmt: skip
LABELS = {
    "composition": "Composition",
    "originality": "Originality",
    "aesthetic": "Aesthetic quality",
    "emotional_impact": "Emotional impact",
    "typography": "Typography and spelling",
    "visual_hierarchy": "Visual hierarchy",
    "anatomy_structure": "Anatomy and structure",
    "artifacts": "Free of artifacts",
    "background": "Background",
    "brief_compliance": "Follows the brief",
    "brand_consistency": "Brand consistency",
    "manufacturing_suitability": "Suits manufacturing",
}
WEIGHTS = {
    "composition": 1.2, "originality": 1.3, "aesthetic": 1.3, "emotional_impact": 1.0,
    "typography": 1.1, "visual_hierarchy": 0.9, "anatomy_structure": 1.0, "artifacts": 0.9,
    "background": 0.6, "brief_compliance": 1.1, "brand_consistency": 0.8,
    "manufacturing_suitability": 0.7,
}  # fmt: skip
REFINE_BELOW = 7.0


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: str = Field(min_length=2, max_length=160)  # the element or region
    instruction: str = Field(min_length=5, max_length=400)
    scope: Literal["region", "whole", "typography", "color"]
    priority: int = Field(ge=1, le=3)  # 1 = fix first


class Defect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=2, max_length=60)
    where: str = Field(default="", max_length=160)
    severity: Literal["minor", "major", "critical"]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scores: dict[str, int | None]
    explanations: dict[str, str] = Field(default_factory=dict)
    text_found: str = Field(default="", max_length=300)
    spelling_ok: bool | None = None
    defects: list[Defect] = Field(default_factory=list, max_length=12)
    suggested_edits: list[Edit] = Field(default_factory=list, max_length=6)
    summary: str = Field(default="", max_length=600)


def prompt(brief: dict[str, Any], *, expected_text: str | None, brand: str = "") -> str:
    """The analysis instruction (the image is attached). `expected_text` None means the
    brief predates structured lettering: the intended words are unknown, so the original
    render instructions go along and no "no text" rule is imposed."""
    b = {
        k: brief.get(k)
        for k in (
            "title", "description", "subject", "style", "mood", "composition",
            "visual_hierarchy", "message", "emotional_objective", "audience",
            "product_applications", "background",
        )
        if brief.get(k)
    }  # fmt: skip
    if expected_text is None and brief.get("render_prompt"):
        b["render_prompt"] = brief["render_prompt"]
    text_line = (
        f'The intended text is exactly: "{expected_text}". Read every word in the image and '
        "compare letter by letter."
        if expected_text
        else "The piece should contain no text; report any text you see."
        if expected_text is not None
        else "The brief does not record its lettering separately: take any intended words "
        "from its render_prompt, check them letter by letter, and do not penalise text the "
        "brief asked for."
    )
    return (
        "VISUAL QUALITY REVIEW. Look carefully at the attached image as a demanding art "
        "director and judge the image itself, not the brief.\n\n"
        "Brief it was made from:\n"
        + json.dumps(b, ensure_ascii=False)[:2500]
        + "\n\n"
        + text_line
        + "\n"
        + (f"Brand identity to stay consistent with: {brand[:800]}\n" if brand else "")
        + "\nScore 1-10 (10 = professional studio quality; be strict, typical AI output is 5-6): "
        + ", ".join(CRITERIA)
        + ". Use null for typography when there is no text and none was intended, and null "
        "for brand_consistency when no brand is given. artifacts and anatomy_structure: 10 "
        "means none found. For every score give a one-sentence explanation in explanations. "
        "List concrete defects (extra fingers, warped barbell, melted letters, smudges, halo "
        "around the cut-out, cropped elements) with where they are. suggested_edits: up to 4 "
        "specific edits that would most improve THIS image without redrawing it (scope "
        "region = one area, whole = overall adjustment, typography = lettering only, color = "
        "palette only), priority 1 first. summary: two sentences a non-designer understands.\n"
        "Reply with only JSON in exactly this shape, with these keys and no others "
        "(scores are whole numbers 1-10 or null; severity is minor, major or critical; "
        'scope is region, whole, typography or color): {"scores": {"composition": 7}, '
        '"explanations": {"composition": ""}, "text_found": "", "spelling_ok": null, '
        '"defects": [{"kind": "", "where": "", "severity": "minor"}], '
        '"suggested_edits": [{"target": "", "instruction": "", "scope": "whole", '
        '"priority": 1}], "summary": ""}'
    )


def normalize(data: dict[str, Any]) -> dict[str, Any]:
    """The model's answer mapped onto the Review shape (see lenient.py): scores given as
    text, as decimals or as {"score", "explanation"} objects; defects and edits in the
    shapes Codex writes; unknown keys dropped."""
    scores: dict[str, int | None] = {}
    explanations: dict[str, str] = {}
    raw = data.get("scores")
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = str(k).strip().lower().replace(" ", "_")
            if key not in CRITERIA:
                continue
            if isinstance(v, dict):
                if v.get("explanation") or v.get("why"):
                    explanations[key] = lenient.text(v.get("explanation") or v.get("why"), 400)
                v = v.get("score", v.get("value"))
            n = lenient.number(v)
            scores[key] = round(n) if n is not None else None
    ex = data.get("explanations")
    if isinstance(ex, dict):
        for k, v in ex.items():
            key = str(k).strip().lower().replace(" ", "_")
            if key in CRITERIA and v:
                explanations[key] = lenient.text(v, 400)
    edits_raw = data.get("suggested_edits", data.get("fixes", data.get("edits")))
    defects = [lenient.defect(x) for x in _items(data.get("defects"))]
    edits = [lenient.fix(x, i) for i, x in enumerate(_items(edits_raw))]
    return {
        "scores": scores,
        "explanations": explanations,
        "text_found": lenient.text(data.get("text_found"), 300),
        "spelling_ok": lenient.boolean(data.get("spelling_ok")),
        "defects": [{k: v for k, v in d.items() if k != "box"} for d in defects if d][:12],
        "suggested_edits": [e for e in edits if e][:6],
        "summary": lenient.text(data.get("summary"), 600),
    }


def _items(v: Any) -> list[Any]:
    if v in (None, "", "none"):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def parse(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict) or not isinstance(data.get("scores"), dict):
        return None
    try:
        r = Review.model_validate(normalize(data))
    except ValidationError:
        return None
    scores: dict[str, int | None] = {}
    for k in CRITERIA:
        v = r.scores.get(k)
        scores[k] = max(1, min(10, int(v))) if isinstance(v, int) else None
    out: dict[str, Any] = r.model_dump()
    out["scores"] = scores
    out["overall"] = overall(scores, out["defects"], r.spelling_ok)
    out["version"] = DIRECTOR_VERSION
    return out


def overall(
    scores: dict[str, int | None], defects: list[dict[str, Any]], spelling_ok: bool | None
) -> float:
    pairs = [(float(v), WEIGHTS[k]) for k, v in scores.items() if v is not None]
    if not pairs:
        return 0.0
    base = sum(v * w for v, w in pairs) / sum(w for _, w in pairs)
    base -= sum({"minor": 0.1, "major": 0.4, "critical": 1.0}[d["severity"]] for d in defects)
    if spelling_ok is False:
        base -= 1.0
    return round(max(0.0, min(10.0, base)), 2)


def refinement(review: dict[str, Any]) -> dict[str, Any] | None:
    """The one edit worth an automatic refinement render: whole-image, typography or
    colour fixes when the piece scored below the bar. Region edits need a person to mark
    the area in the Studio, so they are suggested, not applied."""
    if review.get("overall", 10) >= REFINE_BELOW:
        return None
    edits = sorted(review.get("suggested_edits", []), key=lambda e: e["priority"])
    for e in edits:
        if e["scope"] in ("whole", "typography", "color"):
            return dict(e)
    return None


def refine_instruction(edit: dict[str, Any], expected_text: str | None) -> str:
    keep = (
        f' Keep the lettering exactly "{expected_text}".'
        if expected_text and edit["scope"] != "typography"
        else ""
    )
    fix_text = (
        f' The text must read exactly "{expected_text}", spelled letter for letter.'
        if expected_text and edit["scope"] == "typography"
        else ""
    )
    return (
        "Edit the attached artwork. Keep everything else exactly as it is: the same "
        "composition, subject, pose, style, colours and every element not mentioned here."
        f" Change only this: {edit['target']}: {edit['instruction']}.{fix_text}{keep} "
        "Same size and aspect ratio. No signature or watermark."
    )
