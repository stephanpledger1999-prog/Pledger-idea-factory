"""Simulated `claude` CLI for contract tests. Never contacts any service.

Usage: fake_claude.py <scenario> <record_path> [claude args...]
Writes the received argv, environment variable names and stdin to record_path.
"""

import json
import os
import signal
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import fake_critique  # noqa: E402

scenario, record_path, *argv = sys.argv[1:]
stdin = sys.stdin.read()
images: list[dict] = []
if "--input-format" in argv and argv[argv.index("--input-format") + 1] == "stream-json":
    # One user message per line; the prompt is its text block, images are counted.
    msg = json.loads(stdin.splitlines()[0])
    blocks = msg["message"]["content"]
    images = [b for b in blocks if b.get("type") == "image"]
    stdin = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
Path(record_path).write_text(
    json.dumps(
        {
            "argv": argv,
            "env_keys": sorted(os.environ),
            "stdin": stdin,
            "cwd": os.getcwd(),
            "images": [
                {"media_type": b["source"]["media_type"], "bytes": len(b["source"]["data"])}
                for b in images
            ],
        }
    )
)


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def init(api_key_source: str = "none") -> None:
    emit(
        {
            "type": "system",
            "subtype": "init",
            "session_id": "sess-1",
            "model": "claude-sonnet-5-5",
            "apiKeySource": api_key_source,
            "tools": ["StructuredOutput"],
            "claude_code_version": "2.1.340",
        }
    )


def rate(status: str, kind: str, util: float, overage: bool = False, resets_ms: int | None = None):
    info = {"status": status, "rateLimitType": kind, "utilization": util, "isUsingOverage": overage}
    if resets_ms is not None:
        info["resetsAt"] = resets_ms
    emit({"type": "rate_limit_event", "rate_limit_info": info, "session_id": "sess-1"})


def result(structured=None, is_error=False, api_error=None, text="done") -> None:
    r = {
        "type": "result",
        "subtype": "success",
        "is_error": is_error,
        "result": text,
        "session_id": "sess-1",
        "total_cost_usd": 0.0123,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "api_error": api_error,
    }
    if structured is not None:
        r["structured_output"] = structured
    emit(r)


now_ms = int(time.time() * 1000)

if scenario.startswith("idea_batch:") and "Rubric (1 to 5 each)" in stdin:
    import re

    refs = [int(r) for r in re.findall(r"^ref (\d+):", stdin, re.M)]

    def score(r: int) -> dict:
        v = 5 if r % 2 == 0 else 2
        return {
            "ref": r,
            "originality": v,
            "desirability": v,
            "creative_quality": v,
            "clarity": v,
            "commercial_potential": v,
            "feasibility": v,
            "rationale": "Simulated score for the test.",
        }

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"scores": [score(r) for r in refs]})
elif scenario.startswith("idea_batch:") and stdin.startswith("EXCLUSION CHECK."):
    # Simulated semantic check: files items into areas, discovers an area, and judges
    # meaning beyond words (a "black sea" scene counts as horror here).
    import re

    rules = re.findall(r"^- ([a-z0-9_ ]+?): .*\[(strict|soft)\]", stdin, re.M)
    items = re.findall(r"^ref (\d+): (.*)$", stdin, re.M)
    out = []
    for ref, text in items:
        low = text.lower()
        v = {"ref": int(ref), "areas": [], "new_areas": [], "violations": []}
        if "lantern" in low:
            v["areas"] = ["lantern_art"]
            v["new_areas"] = [{"name": "Lantern art", "parent": "fine_art"}]
        elif "barbell" in low or "lifter" in low or "gym" in low:
            v["areas"] = ["gym_apparel"]
        else:
            v["areas"] = ["home_decor"]
        for slug, _strength in rules:
            if slug == "horror" and "black sea" in low:
                v["violations"].append(
                    {
                        "rule": "horror",
                        "severity": "core",
                        "reason": "a dread-filled night sea scene is horror",
                    }
                )
        out.append(v)
    if Path(scenario.split(":", 1)[1]).with_suffix(".noverdict").exists():
        out = []  # a schema-valid answer that skips every item
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"items": out})
elif scenario.startswith("idea_batch:") and stdin.startswith("MANUFACTURING PLAN."):
    # Simulated production engineer: picks processes from words in each item and uses the
    # first selected unit (or a named machine) as primary equipment.
    import re

    keys = re.findall(r"; key ([a-z]+:[^)]+)\)", stdin)
    items = re.findall(r"^ref (\d+): (.*)$", stdin, re.M)
    plans = []
    for ref, text in items:
        low = text.lower()
        primary = keys[0] if keys else "xTool P2S 55W"
        if "pvc" in low:
            procs, mats, sup = ["laser_cutting"], ["PVC"], []
        elif any(w in low for w in ("hoodie", "tee", "shirt", "hat", "apparel")):
            procs, mats, sup = ["dtf_transfer", "heat_pressing"], ["Cotton"], ["heat press"]
        elif "patch" in low:
            procs, mats, sup = ["embroidery"], ["Cotton"], []
        else:
            procs, mats, sup = ["laser_engraving"], ["Hardwood"], []
        if "router" in low:
            primary = "CNC router"
            procs = ["cnc_routing"]
        plan = {
            "ref": int(ref),
            "primary_equipment": [{"ref": primary, "name": primary, "requirement": "required"}],
            "supporting_equipment": [{"ref": x, "name": x, "requirement": "required"} for x in sup],
            "processes": procs,
            "sequence": [
                {
                    "order": n + 1,
                    "process": p,
                    "equipment": primary if n == 0 else sup[0],
                    "materials": mats,
                }
                for n, p in enumerate(procs)
            ],
            "materials": mats,
            "production_time_minutes": 20,
            "production_cost_usd": 4.5,
            "manual_labor": "weeding and pressing",
            "food_contact_processes": procs[:1] if "coaster" in low else [],
            "children_product": "kids" in low,
            "verification_needed": ["test on scrap"],
        }
        if "giant" in low:
            plan["object_size_mm"] = {"x_mm": 2000, "y_mm": 1000}
        plans.append(plan)
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"plans": plans})
elif scenario.startswith("idea_batch:") and stdin.startswith("EQUIPMENT RESEARCH."):
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "manufacturer": "Acme",
            "model": "Puffer 3000",
            "category": "heat_transfer",
            "equipment_type": "Puff vinyl press",
            "summary": "A simulated research answer.",
            "processes": ["heat_pressing", "not_a_process"],
            "specs": [
                {"field": "working_area", "value": "400 x 500 mm", "confidence": "medium"},
                {"field": "purchase_price", "value": "about $900", "confidence": "low"},
            ],
            "documentation_hints": ["manufacturer manual"],
            "caveats": "unverified",
        }
    )
elif scenario.startswith("idea_batch:") and stdin.startswith("Write the creative profile"):
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    seen = "Visual analysis of the actual images" in stdin
    result(
        structured={
            "summary": (
                "Relentless strength culture in heavy ink: personal records, discipline "
                "and grit." + (" (from the images)" if seen else " (text only)")
            ),
            "subject_matter": ["powerlifting", "personal records"],
            "styles": ["bold ink illustration"],
            "composition": "low angle, centered hero figure",
            "color_palette": ["black", "blood red", "white"],
            "emotional_tone": "relentless, defiant",
            "visual_identity": "heavy black linework with red accents",
            "typography": "distressed condensed caps",
            "recurring_symbols": ["barbell", "skull plate"],
            "themes": ["discipline", "sacrifice"],
            "characters": [],
            "design_language": "high contrast, screen-print friendly",
            "creative_philosophy": "pain is the price of a record",
            "target_audience": "powerlifters and serious gym-goers",
            "commercial_applications": ["back print tee", "hoodie", "cap"],
            "relationships": "",
            "reference_conflicts": ["one reference is typographic, another figurative"],
            "gaps": ["no headwear yet", "no women's cuts"],
            "related_directions": [
                "breaking a personal record",
                "overcoming exhaustion",
                "mental resilience",
            ],
            "feedback_summary": "",
        }
    )
elif scenario.startswith("idea_batch:") and stdin.startswith("NAME SCREENING"):
    import re

    lines = re.findall(r"^- (brand_name|slogan|product_name): (.+)$", stdin, re.M)
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "items": [
                {
                    "subject": s,
                    "kind": k,
                    "risk": "medium" if k == "brand_name" else "low",
                    "findings": ["Simulated: similar phrases are common in gym apparel."],
                }
                for k, s in lines
            ]
        }
    )
elif scenario.startswith("idea_batch:") and "Invent one complete, original brand" in stdin:
    vis = {
        "description": "A clean mark built from a stylised tide line and a lantern.",
        "render_prompt": "Flat vector logo of a lantern over a tide line, the word "
        "'TIDEWORK' in a wide serif, deep teal and brass, plain background, no mockup.",
    }
    concept = {
        "working_name": "Tidework",
        "tagline": "Gear for people who work the water",
        "category": "Maritime workwear and goods",
        "audience": "Commercial fishers, deckhands and harbor workers aged 25 to 55.",
        "insight": "Working-water people want gear that looks like it respects the job.",
        "positioning": "Durable workwear with harbor heritage graphics, priced for crews.",
        "mission": "Make gear that crews are proud to wear on and off the boat.",
        "vision": "The brand every harbor town recognises on the dock and in the bar.",
        "goals": ["Launch 5 products", "Sell through two harbor shops", "Reach 500 buyers"],
        "values": [
            {"name": "Grit", "meaning": "Built for salt, sun and long shifts."},
            {"name": "Crew", "meaning": "Made for the whole crew, not one hero."},
            {"name": "Tide", "meaning": "Respect the water and its rhythm."},
        ],
        "personality": ["steady", "dry humor", "proud"],
        "voice": "Short, plain sentences with dock-side humor and no marketing fluff.",
        "voice_examples": ["Built for the 4 a.m. start.", "Salt-tested. Crew-approved."],
        "palette": [
            {"hex": "#0f3d3e", "name": "Deep Teal", "role": "primary"},
            {"hex": "#b08d57", "name": "Brass", "role": "accent"},
            {"hex": "#f2efe6", "name": "Sailcloth", "role": "background"},
        ],
        "typography": "Wide slab serif for headlines, condensed sans for body text.",
        "visual_direction": "Harbor heritage: rope, lanterns, charts, worn brass.",
        "logo_concepts": [
            {"name": n, **vis} for n in ("Wordmark", "Lantern symbol", "Harbor emblem")
        ],
        "product_designs": [
            {"name": n, "product_type": t, **vis}
            for n, t in (("Deck hoodie", "hoodie"), ("Crew cap", "cap"), ("Tide mug", "mug"))
        ],
        "collection_name": "First Light",
        "collection_story": "Everything a crew needs for the first light shift.",
        "market_statements": [
            {"statement": "Harbor shops stock local workwear brands.", "provenance": "assumption"},
            {"statement": "Crews would pay more for gear with pride.", "provenance": "speculation"},
        ],
    }
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured=concept)
elif scenario.startswith("idea_batch:") and stdin.startswith("SLOGAN WRITING."):
    import re

    m = re.search(r"Write (\d+) new slogan", stdin)
    k = int(m.group(1)) if m else 3
    lines = [
        "CHALK UP, SHUT UP",
        "RACK IT RIGHT",
        "BAR BENDS FIRST",
        "SLEEP. EAT. DEADLIFT.",
        "NO SPOTTER NEEDED",
        "PR OR NAP",
        "LIGHT WEIGHT, BABY",
    ]
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "slogans": [{"text": lines[i % len(lines)], "why": "gym slang"} for i in range(k)]
        }
    )
elif scenario.startswith("idea_batch:") and stdin.startswith("BRAND SECTION."):
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "text": "Every crack is a chapter: we train for the reasons nobody photographs.",
            "items": [],
            "swatches": [],
            "fonts": [],
            "why": "Shorter and tied to the stone imagery.",
        }
    )
elif scenario.startswith("idea_batch:") and "Write the development packet" in stdin:
    packet = {
        "refined_concept": "A brass-inlaid walnut lantern box that holds a family's handwritten "
        "recipes, engraved with the family name and a hand-drawn crest.",
        "audience": "Adult children making a heirloom gift for a parent.",
        "product_spec": "Walnut box 9 x 6 x 4 in, hinged lid, brass corner inlays, engraved lid.",
        "materials": ["walnut", "brass inlay", "felt lining"],
        "capabilities": [
            {"capability": "laser engraving on hardwood", "capability_class": "planned"},
            {"capability": "box joinery", "capability_class": "outsourced"},
        ],
        "variants": ["oak", "cherry"],
        "personalization": "Family name and up to 3 dates on the lid.",
        "visual_brief": "Box on a dark kitchen table, lid open, recipe cards fanned out, "
        "warm light.",
        "production_steps": ["Source blank boxes", "Engrave lid", "Inlay brass", "Finish"],
        "unit_cost_estimate": [
            {"item": "blank walnut box", "estimate_usd": 18.5, "basis": "typical wholesale"},
            {"item": "brass inlay", "estimate_usd": 4, "basis": "sheet offcut estimate"},
        ],
        "price_hypothesis_usd": [95, 65],
        "risks": ["Box supply quality varies"],
        "open_questions": ["Which supplier makes blanks to size?"],
        "next_validation_step": "Show three mockups to ten past customers and ask for preorders.",
    }
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured=packet)
elif scenario.startswith("idea_batch:") and "Propose " in stdin and "Niche:" in stdin:

    def topic(name: str, cat: str, fan: bool, resonance: int, owner: str = "Example Studio"):
        return {
            "name": name,
            "category": cat,
            "franchise": "Example Saga" if fan else "",
            "owner": owner if fan else "",
            "why_it_resonates": "Every lifter knows the point where the body wants to quit.",
            "visual_motifs": ["chains breaking", "storm light"],
            "original_phrases": ["Earn the storm"],
            "ip_basis": "fan_art" if fan else "original",
            "original_route": "An invented warrior lifting a stone gate in a storm.",
            "resonance": resonance,
            "popularity_note": "speculation: training arcs are widely loved",
        }

    topics = [
        topic("Gravity Chamber Training", "anime_training_arc", True, 5),
        topic("The Twelve Labours", "mythology_legend", False, 4),
        topic("Iron Monk Discipline", "martial_arts_combat", False, 3),
        topic("Silverback Deadlift", "beast_animal", False, 4),
        topic("Unnamed Owner Arc", "anime_power_moment", True, 5, owner=""),  # rejected
        topic("The Twelve Labours", "mythology_legend", False, 4),  # repeat in the batch
    ]
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"topics": topics})
elif scenario.startswith("idea_batch:") and "Invent one original creative universe" in stdin:

    def person(name: str, role: str) -> dict:
        return {
            "name": name,
            "role": role,
            "appearance": "Tall, weathered, silver-streaked braid, a burn scar across the "
            "left cheek and pale grey eyes.",
            "outfit": "Oilskin coat with brass buttons and a lantern on the belt.",
            "signature_details": ["burn scar on left cheek", "brass lantern on belt"],
            "palette": ["#111111", "#c9a24b"],
            "personality": "Patient, stubborn, quietly funny.",
            "story": "Keeps the last working lighthouse on a coast where the sea glows.",
        }

    universe = {
        "name": "The Glowtide Coast",
        "logline": "A coast where the sea glows gold at night and keepers guard the light.",
        "setting": "Black basalt cliffs, drowned towns and lighthouses along a sea whose "
        "tide glows gold after dark.",
        "tone": "quiet wonder with menace",
        "visual_rules": ["gold light only from the sea", "black and charcoal land", "ink wash"],
        "palette": ["#0b0b0b", "#2b2b2b", "#c9a24b"],
        "factions": ["Keepers", "Drowned Guild"],
        "mythology": "The tide is the memory of the drowned towns.",
        "art_directions": ["character portraits", "night seascapes", "apparel back prints"],
        "characters": [
            person("Mara Venn", "lighthouse keeper"),
            person("Oren Salt", "drowned-town diver"),
            person("Mara Venn", "duplicate the model repeated"),
        ],
    }
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured=universe)
elif scenario.startswith("idea_batch:") and stdin.startswith("CREATIVE STUDY."):
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured=fake_critique.study(stdin))
elif stdin.startswith("ART CRITIQUE."):
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured=fake_critique.critique(stdin) if images else None,
        is_error=not images,
        api_error=None if images else "no image received",
    )
elif stdin.startswith("VISION CHECK."):
    # Answers from the image only when one arrived (a blind model cannot count shapes).
    init()
    seen = {"shapes": 3, "colors": ["red", "blue", "yellow"], "text": "PLEDGER"}
    if scenario == "vision_blind" or not images:
        seen = {"shapes": 0, "colors": [], "text": ""}
    result(text=json.dumps(seen))
elif scenario.startswith("idea_batch:") and stdin.startswith("CREATIVE CONCEPTS"):
    import re as _re

    m = _re.search(r"Write (?:exactly )?(\d+) (?:concepts|radically)", stdin)
    k = int(m.group(1)) if m else 4
    fan = "fan-art concepts" in stdin
    subjects = [
        "chalk cloud",
        "bent barbell",
        "lighthouse",
        "iron plate",
        "old strongman",
        "manga panel",
        "anchor",
        "wolf",
        "mountain of plates",
        "clockwork heart",
    ]
    comps = [
        "centered emblem",
        "split panels",
        "extreme crop",
        "radial burst",
        "stacked type",
        "small figure big space",
        "pattern repeat",
        "diagonal motion",
    ]

    def concept(i: int) -> dict:
        strat = _re.findall(r"^ref (\d+): strategy ([a-z_]+)", stdin, _re.M)
        words = i % 3 == 0
        c = {
            "ref": i,
            "title": f"Concept {i} {subjects[i % len(subjects)]}",
            "strategy": strat[i][1] if i < len(strat) else "narrative",
            "angle": "personal records" if i % 2 else "garage gym culture",
            "core_idea": f"An idea about {subjects[i % len(subjects)]} that says effort is quiet."
            + (" (taste-aware)" if "Creative DNA" in stdin and "exploration" in stdin else ""),
            "message": "Effort is quiet.",
            "audience": "people who train alone early",
            "emotional_objective": "quiet pride",
            "visual_idea": f"A {subjects[i % len(subjects)]} drawn as a {comps[i % len(comps)]}.",
            "symbols": ["chalk"],
            "slogan": {"text": "CHALK TALKS", "structure": "wordplay"} if words else None,
            "typography_role": "integrated" if words else "none",
            "style_direction": ["woodcut", "flat vector", "ink wash"][i % 3],
            "medium": "ink",
            "palette_direction": "bone white, black",
            "applications": ["tee front", "poster"],
            "originality": "Not a muscle hero: an object carries the story.",
            "ip_basis": "fan_art" if fan else "original",
            "ip_references": [
                {"work": "Example Saga", "owner": "Example Studio", "elements": "hero"}
            ]
            if fan
            else [],
            "fingerprint": {
                "subject": subjects[i % len(subjects)],
                "concept": f"effort is quiet via {subjects[i % len(subjects)]}",
                "composition": comps[i % len(comps)],
                "typography": "integrated lettering" if words else "none",
                "slogan_structure": "wordplay" if words else "none",
                "palette": "bone white and black",
                "character": "none",
                "style": ["woodcut", "flat vector", "ink wash"][i % 3],
                "commercial_concept": "gym tee",
            },
        }
        # The lens named on this ref's line (ADR 0039), and the board fields.
        from idea_factory.generation.creative import interpretation as _ip

        labels = {v[0]: k for k, v in _ip.LENSES.items()}
        line = _re.search(rf"^ref {i}: .*? Lens: ([^:]+):", stdin, _re.M)
        if line and line.group(1) in labels:
            c["lens"] = labels[line.group(1)]
            c["human_experience"] = "training after heartbreak"
            c["hidden_meaning"] = "the body keeps what the heart lost"
            c["why_wear"] = "people who train through grief recognise it"
            c["subject_study"] = {"gaze": "lowered", "hands": "taping the wrist", "after": ""}
        if "REMEMBERED PREFERENCES" in stdin:
            c["core_idea"] += " (remembered)"
        if "Develop study direction" in stdin:
            known = fake_critique.catalog_keys(stdin)
            c["direction"] = "Quiet object" if i % 2 == 0 else "Loud type"
            c["influences"] = [*[k for k in known if not k.startswith("ai_")][:2], "not_a_key"]
            if i == 0 and known:
                c["rule_breaks"] = [{"key": known[0], "why": "breaking it makes the object loom"}]
        return c

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    batch = {
        "niche_map": ["garage gym culture", "personal records", "gym humour"]
        if "First write niche_map" in stdin
        else [],
        "concepts": [concept(i) for i in range(k)],
        "proposed_strategies": [
            {
                "name": "ritual_objects",
                "label": "Ritual objects",
                "method": "Build the piece around one object used in a daily ritual of the niche.",
            }
        ],
    }
    result(structured=batch)
elif scenario.startswith("idea_batch:") and stdin.startswith("CONCEPT CRITIQUE"):
    import re as _re

    refs = [int(r) for r in _re.findall(r'"ref": (\d+)', stdin)]

    def review(r: int) -> dict:
        return {
            "ref": r,
            "scores": {
                "originality": 5 + r % 5,
                "emotional_impact": 6,
                "message_clarity": 7,
                "visual_potential": 6 + r % 3,
                "commercial_appeal": 6,
                "brief_fit": 7,
                "slogan_quality": 7 if r % 3 == 0 else 0,
                "cliche_risk": 3 + r % 4,
            },
            "verdict": "drop" if r == 1 else "develop",
            "generic_flags": [],
            "similar_to": [],
            "strengths": "clear idea",
            "weaknesses": "plain",
            "improvement": "push the contrast between the object and the space",
            # The art director's checks (ADR 0033): the first batch illustrates the slogan,
            # so every concept goes back for a rewrite.
            "checks": [
                {
                    "criterion": "literalness",
                    "verdict": "fail",
                    "note": "it just draws the slogan's words",
                },
                {"criterion": "maturity", "verdict": "pass", "note": ""},
            ]
            if "ART DIRECTION SETTINGS" in stdin
            else [],
        }

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"reviews": [review(r) for r in refs]})
elif scenario.startswith("idea_batch:") and stdin.startswith("CONCEPT REFINEMENT."):
    # Reads the feedback, keeps the concept, changes its visual (ADR 0039).
    import re as _re

    raw = stdin.split("The concept:\n", 1)[1].split("\n", 1)[0]
    c = json.loads(raw)
    c["ref"] = 0
    c["visual_idea"] = "The same figure, lit from one low window, face turned away."
    if "REMEMBERED PREFERENCES" in stdin:
        c["core_idea"] = c.get("core_idea", "") + " (remembered)"
    lasting = (
        []
        if "only this one" in stdin
        else [
            {"statement": "Prefer feminine strength read from posture over props", "scope": "brand"}
        ]
    )
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "reading": {
                "intent": "softer, more feminine, less literal",
                "changes": ["the visual"],
                "preserve": ["subject", "composition", "words"],
                "lasting": lasting,
                "revision_only": "" if lasting else "fits this concept only",
            },
            "concepts": [c],
        }
    )
elif scenario.startswith("idea_batch:") and stdin.startswith("CONCEPT REVISION."):
    # Rewrite each concept sent back: same ref and fields, a symbolic idea instead.
    revised = []
    for line in stdin.splitlines():
        if line.startswith('{"ref"'):
            c = json.loads(line)
            c["title"] = "Revised " + c["title"][:80]
            # A rewrite still reads the batch's context (taste notes and all).
            keep = " (taste-aware)" if "(taste-aware)" in c.get("core_idea", "") else ""
            c["core_idea"] = "A fallen knight's cracked shield stands for the effort nobody sees."
            c["core_idea"] += keep
            c["visual_idea"] = "A cracked shield half sunk in ash, drawn in dense black ink."
            c["interpretation"] = c.get("interpretation") or "symbolic"
            c["fingerprint"] = {
                "subject": "cracked shield", "concept": "unseen effort as a cracked shield",
                "composition": "centered emblem", "typography": "none",
                "slogan_structure": "none", "palette": "bone white and black",
                "character": "none", "style": "ink", "commercial_concept": "gym tee",
            }  # fmt: skip
            revised.append(c)
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"niche_map": [], "concepts": revised, "proposed_strategies": []})
elif stdin.startswith("REFERENCE STUDY."):
    import re as _re

    n_images = len(_re.findall(r"^Image \d+ \(", stdin, _re.M))
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(
        structured={
            "references": [
                {"n": i + 1, "guidance": f"Dense cross-hatched shadows, image {i + 1}."}
                for i in range(n_images)
            ],
            "combined": "Heavy black ink with cross-hatched shadows and wide negative space.",
        }
        if images
        else None,
        is_error=not images,
        api_error=None if images else "no image received",
    )
elif scenario.startswith("idea_batch:") and stdin.startswith("ART DIRECTION"):
    import re as _re

    blocks = _re.findall(r"^Concept (\d+) \(concept_ref (\d+)", stdin, _re.M)

    def directed(n: int, ref: int) -> dict:
        return {
            "title": f"Directed {ref}",
            # Same scene as the one-call briefs below, so exclusion tests behave the same
            # whichever path wrote the brief.
            "description": "A lone lighthouse keeper releases paper lanterns over a black sea: "
            "an object carries the story of effort.",
            "style": "woodcut",
            "subject": "chalk cloud over a bent barbell",
            "mood": "quiet pride",
            "palette": ["bone white", "black"],
            "composition": "small object, big negative space, type along the bottom",
            "categories": ["strength culture"],
            "techniques": ["woodcut"],
            "ip_basis": "original",
            "ip_references": [],
            "product_applications": ["tee front", "poster"],
            "aspect": "portrait",
            "render_prompt": "A woodcut of a chalk cloud drifting over a bent barbell, bone "
            "white on black, huge negative space, small hand-cut lettering along the bottom.",
            "audience": "people who train alone early",
            "message": "Effort is quiet.",
            "emotional_objective": "quiet pride",
            "visual_hierarchy": "chalk cloud, then barbell, then lettering",
            "medium": "woodcut print",
            "background": "plain black",
            "typography": {
                "text": "SOMETHING ELSE",
                "lettering": "hand-cut caps",
                "placement": "bottom",
                "integration": "carved into the ground",
            },
            "concept_ref": ref,
            "strategy": "visual_metaphor",
        }

    def with_decisions(b: dict) -> dict:
        known = fake_critique.catalog_keys(stdin)
        b["decisions"] = [
            {"aspect": "space", "choice": "two thirds of the frame left empty",
             "purpose": "silence around the object makes the effort feel private",
             "knowledge": [*known[:1], "made_up_key"]},
            {"aspect": "color", "choice": "bone white on black only",
             "purpose": "one ink keeps it honest and cheap to print",
             "knowledge": []},
        ]  # fmt: skip
        return b

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    made = [directed(int(n), int(r)) for n, r in blocks]
    if "overhaul-test" in stdin and made:
        # ADR 0038 test: the first piece is an ordinary object the art director rejects.
        made[0]["subject"] = "a single iron plate on a gym floor"
    if "decisions: 4 to 8" in stdin:
        made = [with_decisions(b) for b in made]
    result(structured={"briefs": made})
elif scenario.startswith("idea_batch:") and "artwork briefs" in stdin:
    fan = "Creative mode: fan_art" in stdin
    in_universe = "original universe" in stdin
    import re as _re

    run_topics = _re.findall(r"^\d+\. Topic '(.+?)'", stdin, _re.M)
    fan_topics = {
        m.group(1) for m in _re.finditer(r"^\d+\. Topic '(.+?)'.*Fan art of ", stdin, _re.M)
    }

    def brief(n: int) -> dict:
        b = {
            "title": f"Lantern Tide {n}",
            "description": "A lone lighthouse keeper releases paper lanterns over a black sea "
            "while the tide glows gold beneath them.",
            "style": ["gold-leaf ink painting", "cinematic matte painting"][n % 2],
            "subject": "lighthouse keeper and lanterns",
            "mood": "quiet wonder",
            "palette": ["black", "charcoal", "gold"],
            "composition": "low horizon, keeper small at left, lanterns rising in a spiral",
            "categories": ["maritime", "night scenes"],
            "techniques": ["ink wash"],
            "ip_basis": "original",
            "ip_references": [],
            "product_applications": ["poster", "canvas"],
            "aspect": "portrait",
            "render_prompt": "A lone lighthouse keeper on black rocks releasing glowing paper "
            "lanterns over a dark sea, gold reflections, ink wash texture, portrait.",
        }
        if in_universe and n == 0:
            b["characters"] = ["Mara Venn"]
        if n < len(run_topics):
            b["topic"] = run_topics[n]
        if fan or b.get("topic") in fan_topics:
            b["ip_basis"] = "fan_art"
            b["ip_references"] = [
                {"work": "Example Saga", "owner": "Example Studio", "elements": "hero"}
            ]
        return b

    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"briefs": [brief(0), brief(1)]})
elif scenario.startswith("idea_batch:") and "Label the structure" in stdin:
    # Structure labelling call: every idea gets the same niche keepsake-set structure.
    import re

    refs = [int(r) for r in re.findall(r"^ref (\d+):", stdin, re.M)]
    labels = [
        {
            "ref": r,
            "archetype": "matched_set_or_bundle",
            "personalization": "name_or_text",
            "object_count": "three_plus",
            "audience_specificity": "niche",
            "value_driver": "sentimental",
            "novelty_axis": "new_audience",
        }
        for r in refs
    ]
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"labels": labels})
elif scenario.startswith("idea_batch:"):
    # Structured output read from a file named in the scenario (the CLI env is allowlisted).
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    batch_path = Path(scenario.split(":", 1)[1])
    answer = json.loads(batch_path.read_text())
    if batch_path.with_suffix(".vary").exists():
        # Each distinct prompt (e.g. another creative area) gets its own distinct ideas.
        import hashlib

        salt = hashlib.sha256(stdin.encode()).hexdigest()[:6]
        for item in answer.get("ideas", []):
            item["title"] = f"{item['title']} {salt}"
            item["description"] = f"{item['description']} " + " ".join(
                f"{salt}{k}" for k in range(30)
            )
    if "Also give `offer`" in stdin:
        # Business concepts on selected equipment: say what is sold and what makes it.
        batch_path.with_suffix(".offer_prompt").write_text(stdin)
        for item in answer.get("ideas", []):
            item["offer"] = {
                "buyers": "Powerlifting gym members and coaches who want gear for meets.",
                "design_direction": "Original bold barbell artwork, black and gold, heavy type.",
                "items": [
                    {
                        "item": "Meet-day tee",
                        "design": "Front plate graphic",
                        "equipment": ["xTool O1 Omni DT+UV", "xTool WonderPress"],
                    },
                    {
                        "item": "Custom tumbler",
                        "design": "Wrap-around club crest",
                        "equipment": ["xTool O1 Omni DT+UV", "xTool OR1 Rotary"],
                    },
                ],
                "services": ["Team orders for meets"],
            }
    result(structured=answer)
elif scenario == "success_structured":
    init()
    rate("allowed", "five_hour", 0.1, resets_ms=now_ms + 3_600_000)
    result(structured={"ok": True})
elif scenario == "long_answer":
    # A real concept batch can be one stream-json line far past asyncio's 64 KiB default.
    init()
    result(structured={"ok": True, "note": "x" * 300_000})
elif scenario == "real_not_logged_in":
    sys.stdout.write((HERE / "real_not_logged_in_2.1.340.ndjson").read_text())
    sys.exit(1)
elif scenario == "api_key_source":
    init("ANTHROPIC_API_KEY")
    time.sleep(30)
    result(structured={"ok": True})
elif scenario == "overage":
    init()
    rate("allowed", "overage", 0.0, overage=True)
    time.sleep(30)
    result(structured={"ok": True})
elif scenario == "rejected":
    init()
    rate("rejected", "five_hour", 1.0, resets_ms=now_ms + 3_600_000)
    result(is_error=True, api_error="rate_limit", text="usage limit reached")
    sys.exit(1)
elif scenario == "headroom":
    init()
    rate("allowed_warning", "five_hour", 0.7, resets_ms=now_ms + 1_800_000)
    result(structured={"ok": True})
elif scenario in ("unified_real_shape", "unified_weekly_high"):
    init()
    weekly = 0.19 if scenario == "unified_real_shape" else 0.55
    emit(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "rateLimitType": "five_hour",
                "isUsingOverage": False,
                "overageStatus": "rejected",
                "overageDisabledReason": "out_of_credits",
                "unifiedWindows": {
                    "five_hour": {"utilization": 0.14, "resetsAt": now_ms + 3_600_000},
                    "seven_day": {"utilization": weekly, "resetsAt": now_ms + 86_400_000},
                },
            },
            "session_id": "sess-1",
        }
    )
    result(structured={"ok": True})
elif scenario == "hang":
    init()
    time.sleep(60)
elif scenario == "stubborn":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    init()
    time.sleep(60)
elif scenario == "garbage":
    init()
    sys.stdout.write('{"type": "assistant", broken\n')
    result(structured={"ok": True})
elif scenario == "no_structured":
    init()
    result(text="I can't do that")
elif scenario == "crash":
    sys.stderr.write("boom\n")
    sys.exit(2)
else:
    sys.exit(f"unknown scenario {scenario}")
