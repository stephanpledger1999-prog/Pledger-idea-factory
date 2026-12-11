"""Output-specific, versioned prompt templates (ADR 0030).

Each kind of output gets its own art-direction requirements and render rules, so that a
rule needed for one output (an apparel graphic must stand on a plain background to be cut
out) is not imposed on another (a painting may be a full scene). Every brief records the
template id and version it was written with, so results can be compared per version.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Template:
    id: str
    version: int
    label: str
    direction: str  # what the art director must decide for this output
    render_rules: str  # appended to every render instruction of this kind
    focus: tuple[str, ...]  # review criteria that matter most for it

    @property
    def key(self) -> str:
        return f"{self.id}@v{self.version}"


TEMPLATES: dict[str, Template] = {
    t.id: t
    for t in (
        Template(
            "standalone_art",
            1,
            "Standalone artwork",
            "A finished artwork in its own right. Decide subject, scene or setting, focal "
            "point, viewpoint, light, medium and finish. Backgrounds and full scenes are part "
            "of the art. Typography only when the concept is built on words.",
            "",
            ("composition", "aesthetic", "emotional_impact", "originality"),
        ),
        Template(
            "apparel_graphic",
            1,
            "Apparel graphic",
            "Artwork composed for a garment. Decide the placement (left chest, full front, "
            "upper back, full back, sleeve, hat panel) from the concept, not by habit; "
            "which garment colours it is designed for (light, dark or both: do not assume a "
            "black shirt); silhouette readability at a distance; whether lettering is part of "
            "the design (illustration and lettering can and often should work together); and "
            "a decoration method (DTF full colour, screen print with few colours, "
            "embroidery).",
            "Compose it as a finished garment graphic, centred on a plain flat background "
            "with clear space around it, no mockup, no shirt, no scenery behind the design.",
            ("composition", "typography", "visual_hierarchy", "manufacturing_suitability"),
        ),
        Template(
            "typography_graphic",
            1,
            "Typography and slogan graphic",
            "The words lead. Decide the exact text, the hierarchy between lines, the "
            "lettering style (custom script, condensed grotesque, blackletter, engraved "
            "serif, hand-painted sign), and what small image, ornament or texture supports "
            "it without competing.",
            "Lettering must be crisp and spelled exactly; no extra words, no fake text.",
            ("typography", "visual_hierarchy", "originality"),
        ),
        Template(
            "headwear_mark",
            1,
            "Headwear mark",
            "A compact mark for a cap, snapback or beanie: front, side or back position; "
            "few colours (at most 6), bold shapes, no hairline details or gradients, readable "
            "at 2 inches tall; suitable for embroidery or a patch.",
            "Compact emblem on a plain flat background, bold simple shapes, flat colours, "
            "no gradients, no photographic detail.",
            ("composition", "manufacturing_suitability", "visual_hierarchy"),
        ),
        Template(
            "engraving_art",
            1,
            "Engraving artwork",
            "Single-tone artwork for laser engraving on wood, slate, leather, metal or "
            "glass: tone through line density, hatching or stippling, strong silhouette, "
            "no reliance on colour.",
            "Black linework and hatching on a plain white background, one tone only, "
            "high contrast, no colour, no grey wash.",
            ("composition", "manufacturing_suitability", "aesthetic"),
        ),
        Template(
            "merch_graphic",
            1,
            "Merchandise and graphic design",
            "A clean graphic for products (drinkware, stickers, patches, decor, signs): "
            "defined edges, a limited palette, works small and large, clear silhouette, "
            "optional lettering integrated into the shape.",
            "Flat vector-style graphic with clean edges on a plain flat background.",
            ("composition", "manufacturing_suitability", "originality"),
        ),
        Template(
            "pattern",
            1,
            "Pattern and surface",
            "A repeat or surface design: motif, rhythm, scale and how it tiles.",
            "A seamless, edge-to-edge repeating pattern.",
            ("aesthetic", "originality", "composition"),
        ),
    )
}

APPAREL_MODES = {"apparel_graphic", "gym_apparel", "tattoo_graphic"}
MERCH_MODES = {"graphic_design", "merch_design"}


def choose(mode: str, output_type: str, *, typography_led: bool = False) -> Template:
    """The template for one piece: the output decides first, then the art mode."""
    if output_type == "headwear":
        return TEMPLATES["headwear_mark"]
    if mode == "engraving" or output_type == "engraving":
        return TEMPLATES["engraving_art"]
    if mode == "pattern_texture":
        return TEMPLATES["pattern"]
    if typography_led and (mode in APPAREL_MODES or mode in MERCH_MODES or mode == "typography"):
        return TEMPLATES["typography_graphic"]
    if mode == "typography":
        return TEMPLATES["typography_graphic"]
    if output_type in ("apparel", "collections") or mode in APPAREL_MODES:
        return TEMPLATES["apparel_graphic"]
    if output_type in ("graphic_design", "merch_design") or mode in MERCH_MODES:
        return TEMPLATES["merch_graphic"]
    return TEMPLATES["standalone_art"]


def text_rule(text: str) -> str:
    """The render rule for lettering: exactly this text, or none at all."""
    t = text.strip()
    if not t:
        return "No text, letters, numbers or logos anywhere in the image."
    return (
        f'The only text in the image is: "{t}". Spell it exactly, letter for letter; '
        "no other words."
    )
