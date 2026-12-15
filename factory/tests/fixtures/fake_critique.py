"""Simulated answers for pipeline v2 calls (ADR 0032), shared by the fake CLIs.

Never contacts any service; answers are built from the prompt text only.
"""

from __future__ import annotations

import re


def catalog_keys(prompt: str) -> list[str]:
    """Keys of knowledge entries offered in a prompt (catalogue, digest or signals lines)."""
    keys = re.findall(r"^- ([a-z][a-z0-9_]+)(?:: [A-Z]| \()", prompt, re.M)
    keys += re.findall(r"\(([a-z][a-z0-9_]+)\): ", prompt)
    return list(dict.fromkeys(keys))


def study(prompt: str) -> dict:
    keys = catalog_keys(prompt)
    plain = [k for k in keys if not k.startswith("ai_")] or keys
    pins = re.search(r"The person asked to build on these entries: ([a-z0-9_, ]+)\. ", prompt)
    first = [k.strip() for k in pins.group(1).split(",")] if pins else []
    infl = list(dict.fromkeys([*first, *plain[:4]]))[:5]
    pits = [k for k in keys if k.startswith("ai_")][:2]
    return {
        "understanding": {
            "intent": "Graphics that make early, solitary training feel dignified, not loud.",
            "audience": "people who lift alone before work",
            "culture": "garage gyms, chalk, handwritten PR boards",
            "must_have": ["one clear focal point"],
            "must_avoid": ["generic flexing heroes"],
            "open_questions": [
                {
                    "question": "Front print or back print?",
                    "assumption": "back print, large, with a small front mark",
                }
            ],
            "success": "Someone who trains alone would wear it without explaining it.",
        },
        "influences": [{"key": k, "why": f"{k} gives the piece a reason to exist."} for k in infl],
        "directions": [
            {
                "name": "Quiet object",
                "idea": "One worn object carries the whole story of effort.",
                "keys": infl[:2] or plain[:1],
                "emotion": "quiet pride",
            },
            {
                "name": "Loud type",
                "idea": "The words are the image: lettering cut like a gym sign.",
                "keys": infl[1:3] or plain[:1],
                "emotion": "defiance",
            },
        ],
        "pitfalls": [{"key": k, "why": f"{k} is the default look for this subject."} for k in pits],
        "proposed_knowledge": [
            {
                "name": "Chalk dust as tone",
                "kind": "illustration",
                "summary": "Chalk dust drawn as stippled tone to suggest effort without sweat.",
                "why_it_works": "It reads instantly in this culture and prints as one ink colour.",
            }
        ],
    }


def critique(prompt: str) -> dict:
    """A fair critique: one weak dimension with a located region fix; a revision's review
    confirms the fix worked."""
    keys = catalog_keys(prompt)
    cite = [k for k in keys if not k.startswith("ai_")][:1]
    expected = re.search(r'The intended text is exactly: "([^"]*)"', prompt)
    revision = "This image is a revision made to fix one problem" in prompt
    dims = [
        "originality", "concept", "composition", "typography", "color", "impact",
        "execution", "emotion", "cohesion", "audience", "technical",
    ]  # fmt: skip
    findings = []
    for d in dims:
        weak = d == "execution" and not revision
        findings.append(
            {
                "dimension": d,
                "observation": f"The {d} reads clearly in the centre of the image.",
                "assessment": "weak" if weak else ("strong" if d == "concept" else "works"),
                "why": "A single focal point gives the eye somewhere to rest.",
                "knowledge": cite if d == "composition" else [],
                "improvement": "redraw the left hand cleanly" if weak else "",
            }
        )
    answer = {
        "seen": "A woodcut-style chalk cloud above a bent barbell on black, lettering below.",
        "findings": findings,
        "preserve": ["the large negative space", "the bone-white palette"],
        "intentional_breaks": [],
        "ai_habits": [] if revision else ["uniform over-detail in the background"],
        "text_found": expected.group(1) if expected else "",
        "spelling_ok": True if expected else None,
        "defects": []
        if revision
        else [
            {
                "kind": "malformed hand",
                "where": "left hand on the bar",
                "severity": "major",
                "box": {"x0": 0.2, "y0": 0.4, "x1": 0.45, "y1": 0.6},
            }
        ],
        "fixes": []
        if revision
        else [
            {
                "target": "the left hand",
                "instruction": "redraw the fingers so five fingers grip the bar",
                "scope": "region",
                "dimension": "execution",
                "priority": 1,
                "box": {"x0": 0.2, "y0": 0.4, "x1": 0.45, "y1": 0.6},
            }
        ],
        "summary": "A clear, quiet idea. The left hand needs redrawing.",
    }
    if revision:
        answer["fix_check"] = {"resolved": True, "regressions": [], "note": "The hand is fixed."}
    if "100-point rubric" in prompt:
        # ADR 0038: the rubric, the desirability test and the art director's verdict. A
        # first image whose subject names an iron plate is an ordinary object: replace it.
        # A recomposed image ("Art director's redirect") of anything scores higher.
        plain = "iron plate" in prompt.split("ART CRITIQUE.", 1)[-1][:1500] and not revision
        recomposed = "a fresh composition" in prompt
        pts = (
            {"visual_impact": 8, "originality": 6, "artistic_execution": 9,
             "emotional_impact": 5, "composition": 6, "visual_storytelling": 4,
             "audience_brand": 6, "commercial_desirability": 2}
            if plain
            else {"visual_impact": 17, "originality": 13, "artistic_execution": 13,
                  "emotional_impact": 13, "composition": 9, "visual_storytelling": 8,
                  "audience_brand": 8, "commercial_desirability": 4}
        )  # fmt: skip
        answer["rubric"] = pts
        answer["desirability"] = {
            k: (2 if plain else 4)
            for k in ("wear", "scroll_stop", "wordless", "identity", "linger", "emotion",
                      "premium", "imagination")
        }  # fmt: skip
        answer["verdict"] = "replace_subject" if plain else "approve"
        answer["redirect"] = "a titan bracing a falling column" if plain else ""
        answer["mundane_subject"] = plain
        _ = recomposed

    if "The person's art direction for this piece" in prompt:
        # ADR 0033: the first look follows the settings except for one avoided look.
        answer["direction_check"] = {
            "matches": revision,
            "too_literal": False,
            "avoided_seen": [] if revision else ["cartoon gym equipment"],
            "off_settings": [] if revision else ["gym_imagery"],
            "note": "Close to the settings." if revision else "A cartoon barbell is visible.",
        }
    return answer
