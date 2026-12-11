"""Niche maps: what a creative niche is really made of (ADR 0030).

A niche map lists the angles a niche can be explored from, so that concepts spread across
its culture, humour, history, stories and identities instead of repeating its most obvious
image. A few niches have curated maps; any other niche gets a map written by the reasoning
model in the concept call and stored (`creative_niche`) for reuse. Angles are assigned to
concepts least-used first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class NicheMap:
    key: str
    label: str
    angles: tuple[str, ...]
    avoid: str = ""


CURATED: dict[str, NicheMap] = {
    m.key: m
    for m in (
        NicheMap(
            "gym",
            "Gym, strength and fitness apparel",
            (
                "powerlifting culture (meets, commands, chalk, the platform)",
                "bodybuilding (posing, stage, golden-era physiques)",
                "everyday strength training",
                "gym humour and slang",
                "personal records and the moment of a PR",
                "training arcs and progress over years",
                "discipline and showing up",
                "mental resilience after failure",
                "transformation",
                "competition and rivalry",
                "old-school bodybuilding and vintage strongmen",
                "underground and garage gym culture",
                "mythology and strength",
                "original anime characters with training stories",
                "manga storytelling (panels, speed lines, chapter titles)",
                "minimalist athletic identities",
                "premium fitness streetwear",
            ),
            avoid="a muscular figure + a barbell + a generic motivational slogan; every piece "
            "a dramatic black-shirt back print",
        ),
        NicheMap(
            "anime",
            "Original anime and manga",
            (
                "slice-of-life quiet moments",
                "shonen rivalry and training",
                "mecha and machines",
                "yokai and folklore",
                "cyberpunk city nights",
                "sports anime drama",
                "magical-girl transformation",
                "manga page layouts and sound effects",
                "chibi and mascot characters",
                "seinen melancholy and realism",
                "isekai worlds",
                "retro 90s cel animation",
            ),
            avoid="existing franchise characters or lookalikes; generic spiky-haired hero",
        ),
        NicheMap(
            "faith",
            "Christian and biblical art",
            (
                "parables retold visually",
                "psalms and poetry",
                "scripture typography",
                "stained glass and illuminated manuscripts",
                "iconography and symbols (lamb, fish, dove, vine, anchor)",
                "modern everyday faith",
                "hymn lyrics in public domain",
                "Old Testament narratives",
                "hope, grief and comfort",
                "church community and fellowship",
                "minimalist devotional marks",
            ),
            avoid="a generic cross with a sunset; clip-art doves",
        ),
        NicheMap(
            "luxury",
            "Luxury and premium design",
            (
                "monogram and crest systems",
                "quiet luxury minimalism",
                "heritage craftsmanship",
                "art deco geometry",
                "jewellery-like detailing",
                "architectural lines",
                "rare materials and finishes",
                "limited-edition numbering and certificates",
                "fashion house typography",
            ),
            avoid="gold glitter, fake logos, 'luxury' written on things",
        ),
        NicheMap(
            "headwear",
            "Headwear",
            (
                "front crest",
                "side hit and back arc",
                "patch systems",
                "lettermark",
                "tiny icon with a story",
                "team and club identities",
                "outdoor and workwear badges",
                "rope-hat vintage",
            ),
            avoid="a big detailed illustration shrunk onto a cap",
        ),
        NicheMap(
            "engraving",
            "Engraving and laser art",
            (
                "botanical line studies",
                "maps and topography",
                "heirloom monograms",
                "woodcut storytelling",
                "scientific plates",
                "scripture and verse panels",
                "memorial and keepsake art",
                "stipple portraits of invented people",
            ),
            avoid="photo-like shading that engraves as mud",
        ),
    )
}

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gym": ("gym", "fitness", "powerlift", "bodybuild", "strength", "lifting", "barbell"),
    "anime": ("anime", "manga"),
    "faith": ("christian", "faith", "biblical", "scripture", "church", "bible"),
    "luxury": ("luxury", "premium"),
    "headwear": ("headwear", "hat", "cap", "beanie", "snapback"),
    "engraving": ("engrav", "laser art"),
}
# Stems match any word they start ("engraved", "powerlifting"); the rest match whole words
# (plurals allowed), so "hat" never matches inside "that".
_STEMS = {"powerlift", "bodybuild", "engrav", "lifting", "fitness"}


def _mentions(text: str, word: str) -> bool:
    w = re.escape(word)
    pattern = rf"\b{w}" if word in _STEMS else rf"\b{w}(?:s|es)?\b"
    return re.search(pattern, text) is not None


_AREA_NICHE = {
    "gym_apparel": "gym", "original_anime": "anime", "manga": "anime",
    "christian_art": "faith", "luxury": "luxury", "headwear": "headwear",
}  # fmt: skip


_NEGATIVE = ("STRICT EXCLUSIONS.", "SOFT EXCLUSIONS.")


def affirmative(direction: str) -> str:
    """The direction without its exclusion sections: what is excluded never picks a niche."""
    return "\n".join(
        line for line in direction.splitlines() if not line.strip().startswith(_NEGATIVE)
    )


def niche_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:80] or "open"


def detect(areas: list[str], mode: str, direction: str, output_type: str = "") -> list[str]:
    """Curated niches a slice is about (areas first, then the mode, then the words)."""
    found: list[str] = []
    for a in areas:
        n = _AREA_NICHE.get(a)
        if n and n not in found:
            found.append(n)
    by_mode = {"gym_apparel": "gym", "original_anime": "anime", "faith": "faith"}.get(mode)
    if by_mode and by_mode not in found:
        found.append(by_mode)
    if output_type == "headwear" and "headwear" not in found:
        found.append("headwear")
    low = affirmative(direction).lower()
    for key, words in _KEYWORDS.items():
        if key not in found and any(_mentions(low, w) for w in words):
            found.append(key)
    return found


def pick_angles(angles: list[str], used: dict[str, int], count: int, offset: int = 0) -> list[str]:
    """Least-used angles first; ties keep a rotating order so batches differ."""
    if not angles:
        return []
    n = len(angles)
    order = sorted(range(n), key=lambda i: (used.get(angles[i], 0), (i - offset) % n))
    return [angles[order[i % n]] for i in range(count)]
