"""Creative thinking strategies (ADR 0030).

A strategy is a way of *forming* a concept, not a style label. Each one states the method,
the questions a concept built with it must answer, and the lazy versions it must avoid, so
two concepts made with different strategies differ in idea, not only in rendering. The
engine assigns strategies to concepts before the model writes them; the model may also
propose a new strategy, which is stored for a person to activate (`creative_strategy`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CreativeStrategy:
    name: str
    label: str
    method: str  # how the concept is formed
    questions: tuple[str, ...]  # what a concept made this way must answer
    avoid: str  # the lazy version of this strategy
    typography: bool = False  # the strategy is led by words


BUILTIN: tuple[CreativeStrategy, ...] = (
    CreativeStrategy(
        "narrative",
        "Narrative storytelling",
        "Freeze one decisive moment of a story: what happened just before, what is about to "
        "happen. The image is a scene with tension, not a portrait of a theme.",
        ("What is the story in one sentence?", "Which single moment carries it?"),
        "a hero standing still in front of a dramatic sky",
    ),
    CreativeStrategy(
        "visual_metaphor",
        "Visual metaphor",
        "Express the message through one unexpected visual substitution: an object or form "
        "stands in for an idea (effort as a mountain made of plates, discipline as a "
        "clockwork heart).",
        ("What is the abstract idea?", "Which concrete form stands in for it, and why?"),
        "literal depiction of the subject with a motivational word",
    ),
    CreativeStrategy(
        "symbolism",
        "Symbolism and iconography",
        "Build a compact emblem from a small set of loaded symbols, each with a meaning; "
        "reads as a mark from far away and rewards a close look.",
        ("Which 2 to 4 symbols, and what does each mean?", "How do they lock together?"),
        "a pile of unrelated icons inside a circle",
    ),
    CreativeStrategy(
        "typography_slogan",
        "Typography and slogans",
        "The words are the artwork: an original line (wordplay, a double meaning, a "
        "confident short statement or an insider phrase) with lettering designed for it.",
        ("What is the exact line, and why is it clever or true?", "How is it lettered?"),
        "a generic motivational sentence in a default bold font",
        typography=True,
    ),
    CreativeStrategy(
        "emotional",
        "Emotional expression",
        "Start from one precise feeling (the quiet after a failed lift, the dread before a "
        "max, relief, pride) and design everything to make the viewer feel it.",
        ("Which exact feeling?", "Which choices of light, pose, colour and space carry it?"),
        "an angry face and the word 'beast'",
    ),
    CreativeStrategy(
        "character",
        "Character-driven artwork",
        "Invent a memorable original character with a personality, a flaw and a signature "
        "detail; the piece shows who they are through what they do.",
        ("Who is the character, in one line?", "What signature detail makes them recognisable?"),
        "a generic muscular hero with no personality",
    ),
    CreativeStrategy(
        "subculture",
        "Cultural and subcultural exploration",
        "Draw on the real rituals, slang, objects and inside jokes of a culture or "
        "subculture, so insiders recognise themselves and outsiders are curious.",
        ("Which subculture, and which specific ritual or detail?", "Why do insiders care?"),
        "surface stereotypes of the group",
    ),
    CreativeStrategy(
        "mythology",
        "Mythological interpretation",
        "Reinterpret a myth, legend or archetype (from any culture, used respectfully) so it "
        "says something about the subject today.",
        ("Which myth or archetype?", "What does the reinterpretation reveal?"),
        "a random god with muscles",
    ),
    CreativeStrategy(
        "historical",
        "Historical reinterpretation",
        "Borrow the visual language of a historical period, document or object (engraved "
        "banknotes, Victorian strongman posters, medieval manuscripts) and reinterpret it.",
        ("Which period or artefact?", "What is changed so it is new, not a pastiche?"),
        "an old-timey filter on a modern subject",
    ),
    CreativeStrategy(
        "humor",
        "Humor and irony",
        "A joke with a twist the audience gets: irony, understatement, absurdity, a "
        "relatable failure. The humour is in the idea, not just a caption.",
        ("What is the joke?", "Why will the audience laugh or nod?"),
        "a cartoon with a pun nobody says",
        typography=True,
    ),
    CreativeStrategy(
        "luxury_minimal",
        "Luxury and minimalism",
        "Restraint: one precise element, generous space, refined type or mark, premium "
        "materials or finishes implied. Confidence through what is left out.",
        ("What is the single element?", "What makes it feel expensive?"),
        "a thin font on a plain background with nothing to say",
    ),
    CreativeStrategy(
        "signature_symbol",
        "Signature brand symbolism",
        "Design a mark that could become a brand's recognisable signature: ownable shape, "
        "works tiny and huge, carries a story.",
        ("What makes the mark ownable?", "How does it work at 1 inch and at 12 inches?"),
        "a clip-art logo",
    ),
    CreativeStrategy(
        "experimental_composition",
        "Experimental composition",
        "Break a composition rule on purpose: extreme crop, split panels, repetition, "
        "negative space carrying the subject, typographic grids, unusual viewpoints.",
        ("Which rule is broken?", "Why does breaking it make the message stronger?"),
        "centered subject with random distortion",
    ),
    CreativeStrategy(
        "pattern_texture",
        "Pattern and texture development",
        "Develop a motif into a repeating pattern, texture or surface system that can cover "
        "a product, with a hidden story in the motif.",
        ("What is the motif and its rhythm?", "Where does it live on a product?"),
        "a stock seamless pattern of the subject",
    ),
    CreativeStrategy(
        "art_movement",
        "Artistic movement exploration",
        "Apply the thinking (not just the look) of an art movement: Constructivist urgency, "
        "Bauhaus economy, Ukiyo-e flatness, Art Nouveau ornament, Swiss grid, Pop repetition.",
        ("Which movement and which of its ideas?", "How does it change the concept?"),
        "'in the style of' a famous living artist",
    ),
    CreativeStrategy(
        "cross_domain",
        "Cross-cultural and cross-domain inspiration",
        "Fuse two unrelated domains (anatomy diagrams and powerlifting, botanical plates and "
        "streetwear, star charts and scripture) so each changes the other.",
        ("Which two domains?", "What new meaning appears when they meet?"),
        "two things pasted side by side",
    ),
    CreativeStrategy(
        "collection",
        "Coordinated collection development",
        "Design a piece as part of a family: a shared system (motif, palette, type, story) "
        "with a distinct role for this piece (hero back print, small chest mark, hat badge).",
        ("What is the collection's system?", "What is this piece's role in it?"),
        "the same graphic recoloured several times",
    ),
)

BY_NAME: dict[str, CreativeStrategy] = {s.name: s for s in BUILTIN}


def get(name: str) -> CreativeStrategy | None:
    return BY_NAME.get(name)


def describe(s: CreativeStrategy) -> str:
    return f"{s.label} [{s.name}]: {s.method} Answer: {' '.join(s.questions)} Not: {s.avoid}."


def assign(
    count: int,
    *,
    preferred: list[str] | None = None,
    active_extra: list[CreativeStrategy] | None = None,
    offset: int = 0,
    exclude: set[str] | None = None,
) -> list[CreativeStrategy]:
    """Pick `count` strategies, as different as possible. `preferred` strategies come first
    (for example typography when the person asked for slogans); the rest rotate through
    the library from `offset`, so successive batches start in different places."""
    pool = [s for s in (*BUILTIN, *(active_extra or [])) if s.name not in (exclude or set())]
    if not pool:
        pool = list(BUILTIN)
    ordered: list[CreativeStrategy] = []
    for name in preferred or []:
        s = BY_NAME.get(name) or next((x for x in pool if x.name == name), None)
        if s is not None and s not in ordered:
            ordered.append(s)
    start = offset % len(pool)
    for s in pool[start:] + pool[:start]:
        if s not in ordered:
            ordered.append(s)
    out = [ordered[i % len(ordered)] for i in range(count)]
    return out
