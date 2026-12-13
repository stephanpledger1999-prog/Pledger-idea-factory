"""The Visual Style Studio's style library and blending engine (ADR 0034).

The person picks several visual styles at once (artistic styles, mediums and finishes,
tattoo styles, textures and colour treatments, plus their own custom styles), gives each an
influence from 0 to 100 and names one as the primary. This module turns that selection
into one coherent art direction instead of a list of keywords:

- Every style says which *aspects* of a piece it is good at shaping (figure and
  proportions, composition, linework, shading and rendering, surface, colour, mood,
  lettering) and how strongly. The blend gives each aspect to the style that should own
  it (influence x affinity, with a bonus for the primary) and lets strong supporting
  styles season it. "Realism + manga + graphite" becomes realistic anatomy, manga framing
  and graphite shading, not three adjectives in a row.
- Conflicts are found before anything is drawn: colour treatments that cannot coexist,
  and pairs that pull against each other (photographic depth against flat vector shapes,
  minimal against ornate). Each comes with how to make it work and compatible swaps.
- Surprise me and AI recommend pick compatible combinations, keeping locked styles.

Nothing here calls a model. The library is seed data here plus the business's custom
styles (table visual_style); `library()` merges them.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Category = Literal["style", "medium", "tattoo", "texture", "color", "layout", "lettering", "custom"]
CATEGORIES: dict[str, tuple[str, str]] = {
    "style": ("Artistic style", "The overall look and world of the piece."),
    "medium": ("Medium and finish", "What it looks drawn, painted or printed with."),
    "tattoo": ("Tattoo style", "Tattoo traditions: linework, shading and flash conventions."),
    "texture": ("Texture and surface", "Wear, grain and material on the surface."),
    "color": ("Colour treatment", "How much colour, and which kind."),
    "layout": (
        "Apparel layout",
        "How a garment graphic is built: emblem, ring of text, poster, back statement.",
    ),
    "lettering": (
        "Typography",
        "How the words are drawn and set: stencil, blackletter, arched, stacked, distressed.",
    ),
    "custom": ("Your styles", "Styles you described or extracted from an image."),
}

ASPECTS: dict[str, str] = {
    "form": "Figure, anatomy and proportions",
    "composition": "Composition and framing",
    "line": "Linework",
    "shading": "Shading and rendering",
    "texture": "Surface and texture",
    "color": "Colour",
    "mood": "Mood and world",
    "lettering": "Lettering",
}
SHORT_ASPECT = {
    "form": "figure", "composition": "composition", "line": "linework", "shading": "shading",
    "texture": "surface", "color": "colour", "mood": "mood", "lettering": "lettering",
}  # fmt: skip
# How strongly each category shapes each aspect by default (0-3).
DEFAULT_AFFINITY: dict[str, dict[str, int]] = {
    "style": {"form": 3, "composition": 2, "mood": 3, "line": 1, "lettering": 1},
    "medium": {"shading": 3, "line": 2, "texture": 2},
    "tattoo": {"line": 3, "shading": 2, "composition": 2, "mood": 1},
    "texture": {"texture": 3},
    "color": {"color": 3},
    # A layout owns the composition and a lettering style owns the lettering: they are the
    # specialists for that one aspect, so they outrank a style that only touches it.
    "layout": {"composition": 6, "lettering": 1},
    "lettering": {"lettering": 4},
    "custom": {"mood": 2, "form": 1, "shading": 1},
}

# Swatch patterns the interface can draw until a real sample image exists.
PATTERNS = (
    "figure", "lines", "hatch", "crosshatch", "dots", "halftone", "grain", "brush", "blocks",
    "grid", "circuit", "gears", "arches", "ornament", "cracks", "veins", "glow", "smoke",
    "gradient", "flat", "waves", "rays", "drip", "shards", "stencil", "scribble",
)  # fmt: skip


@dataclass(frozen=True)
class Style:
    key: str
    name: str
    category: str
    description: str  # beginner-friendly, one or two sentences
    look: str  # how it looks, in words an image model follows
    aspects: dict[str, str]  # aspect -> what this style brings to it
    affinity: dict[str, int] = field(default_factory=dict)  # overrides of DEFAULT_AFFINITY
    tags: tuple[str, ...] = ()
    swatch: tuple[str, tuple[str, ...]] = ("flat", ("#1a1a1a", "#c9a227"))
    chroma: int | None = None  # colour treatments: 0 none, 1 one hue, 2 few, 3 full; None modifier
    custom: bool = False
    source: str = "seed"

    def weight(self, aspect: str) -> int:
        if aspect in self.affinity:
            return self.affinity[aspect]
        if aspect not in self.aspects:
            return 0
        base = DEFAULT_AFFINITY.get(self.category, {}).get(aspect, 1)
        return max(base, 1)

    def view(self) -> dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "category": self.category,
            "description": self.description, "look": self.look,
            "aspects": {k: self.aspects[k] for k in ASPECTS if k in self.aspects},
            "strengths": [ASPECTS[k] for k in ASPECTS if self.weight(k) >= 2],
            "tags": list(self.tags), "swatch": {"pattern": self.swatch[0],
                                               "colors": list(self.swatch[1])},
            "custom": self.custom, "source": self.source,
        }  # fmt: skip


def _s(
    key: str,
    name: str,
    category: str,
    description: str,
    look: str,
    tags: str = "",
    swatch: tuple[str, tuple[str, ...]] = ("flat", ("#1a1a1a", "#c9a227")),
    chroma: int | None = None,
    affinity: dict[str, int] | None = None,
    **aspects: str,
) -> Style:
    return Style(
        key=key, name=name, category=category, description=description, look=look,
        aspects=aspects, affinity=affinity or {}, tags=tuple(tags.split()), swatch=swatch,
        chroma=chroma,
    )  # fmt: skip


INK = "#141414"
BONE = "#e9e2d0"
GOLD = "#c9a227"
GREY = "#8a8a8a"
RED = "#a3201d"

SEED: tuple[Style, ...] = (
    # ---- 1. Artistic styles ------------------------------------------------------------------
    _s("realism", "Realism", "style",
       "Looks like the real world: believable anatomy, light and materials.",
       "realistic rendering with believable anatomy, light and materials",
       "photoreal representational", ("figure", (GREY, INK, BONE)),
       form="realistic anatomy and true-to-life proportions",
       shading="believable light falling on real forms", mood="grounded and real"),
    _s("hyperrealism", "Hyperrealism", "style",
       "Even sharper than a photo: every pore, thread and reflection.",
       "hyperrealistic rendering with extreme, crisp detail",
       "photoreal ornate representational", ("figure", (INK, GREY, "#d8d8d8")),
       affinity={"form": 3, "shading": 3, "texture": 2},
       form="exact anatomy and proportions", shading="razor-sharp light and micro-detail",
       texture="every pore, thread and reflection visible", mood="intense, uncanny clarity"),
    _s("semi_realism", "Semi-realism", "style",
       "Real proportions with a drawn, slightly simplified finish.",
       "semi-realistic illustration: true proportions, simplified rendering",
       "representational stylized", ("figure", (GREY, BONE, GOLD)),
       form="real proportions, slightly simplified", shading="simplified planes of light",
       mood="grounded but illustrated"),
    _s("anime", "Anime", "style",
       "Japanese animation look: clean lines, expressive faces, cel shading.",
       "anime-inspired illustration with clean lines and cel shading",
       "stylized clean japanese cartoonish", ("lines", ("#f2d4c4", INK, "#4b6cb7")),
       form="anime figure conventions and expressive faces",
       line="clean, even anime linework", shading="flat cel shading",
       composition="dynamic anime camera angles", mood="energetic and expressive"),
    _s("manga", "Manga", "style",
       "Japanese comics: black ink, screentones, dramatic panel framing.",
       "manga ink drawing with screentone and dramatic framing",
       "stylized monochrome japanese linear", ("halftone", (INK, BONE)),
       affinity={"composition": 3, "line": 2},
       composition="dramatic manga panel framing, speed lines and close-ups",
       line="confident brush-pen ink lines", shading="screentone shading",
       form="manga figure conventions", mood="dramatic"),
    _s("seinen", "Seinen", "style",
       "Mature manga for adults: heavy ink, gritty detail, serious mood.",
       "mature seinen manga: heavy ink, gritty hatching, serious adult tone",
       "stylized monochrome japanese linear ornate dark", ("crosshatch", (INK, BONE)),
       affinity={"line": 3, "mood": 3},
       form="adult, realistic manga anatomy", line="heavy, gritty ink with dense hatching",
       composition="cinematic manga framing", mood="dark, serious and adult"),
    _s("tattoo_style", "Tattoo", "style",
       "Looks like tattoo flash: bold outlines and solid shading made for skin.",
       "tattoo flash artwork with bold outlines and solid shading",
       "linear graphic bold", ("lines", (INK, RED, BONE)),
       affinity={"line": 3}, line="bold tattoo outlines", shading="solid tattoo shading",
       composition="flash-sheet composition that reads as one emblem", mood="bold and iconic"),
    _s("industrial", "Industrial", "style",
       "Factories, steel and machinery: hard edges, bolts, utilitarian type.",
       "industrial aesthetic: steel, rivets, hazard markings and utilitarian type",
       "geometric rough hard", ("grid", ("#5a5a5a", "#d4a017", INK)),
       mood="hard, mechanical and utilitarian",
       lettering="stencilled, utilitarian industrial lettering",
       composition="rigid, engineered layout", texture="steel, rivets and machine wear"),
    _s("gothic", "Gothic", "style",
       "Cathedral darkness: pointed arches, ornament, candles and shadow.",
       "gothic aesthetic: pointed arches, ornate tracery, deep shadow",
       "dark ornate vintage", ("arches", (INK, "#3b2a4a", BONE)),
       mood="dark, sacred and dramatic", composition="vertical, cathedral-like symmetry",
       lettering="blackletter lettering", form="elongated, solemn figures"),
    _s("dark_fantasy", "Dark fantasy", "style",
       "Grim myths and monsters: fallen knights, ruins, dread and grandeur.",
       "dark fantasy illustration: grim myth, ruins, dread and grandeur",
       "dark ornate representational", ("smoke", (INK, "#4a1c1c", GOLD)),
       mood="grim, epic and foreboding",
       form="armoured knights, creatures and weathered figures",
       composition="epic scale with a lone focal figure"),
    _s("renaissance", "Renaissance", "style",
       "Old-master paintings: noble figures, balanced composition, soft light.",
       "Renaissance old-master painting: idealised figures, balanced composition, sfumato",
       "vintage representational painterly classical", ("gradient", ("#6b4e2e", "#c8a165", INK)),
       form="idealised classical anatomy", composition="balanced, triangular composition",
       shading="soft sfumato light", mood="noble and timeless"),
    _s("classical", "Classical", "style",
       "Greek and Roman ideals: marble statues, harmony and heroic poses.",
       "classical Greco-Roman aesthetic: marble sculpture, harmony, heroic poses",
       "vintage representational classical", ("veins", ("#e8e4dc", GREY, GOLD)),
       form="heroic sculptural anatomy", composition="calm, symmetrical harmony",
       mood="timeless and heroic"),
    _s("surrealism", "Surrealism", "style",
       "Dream logic: impossible scenes painted as if they were real.",
       "surrealist image: dream logic rendered with convincing realism",
       "representational conceptual", ("waves", ("#d9b26f", "#3d5a80", BONE)),
       mood="dreamlike and uncanny", composition="impossible juxtapositions",
       form="real forms placed in impossible situations"),
    _s("abstract", "Abstract", "style",
       "No recognisable subject: shape, colour and rhythm carry the feeling.",
       "abstract composition of shape, colour and rhythm",
       "abstract conceptual", ("shards", (GOLD, INK, RED)),
       composition="rhythm and tension of pure shapes", mood="felt rather than told",
       form="shapes instead of a recognisable subject"),
    _s("minimalism", "Minimalism", "style",
       "As little as possible: one shape, lots of empty space.",
       "minimalist design: few elements, generous negative space",
       "minimal clean flat", ("flat", (BONE, INK)),
       affinity={"composition": 3, "form": 2, "line": 2},
       composition="one focal element and generous negative space",
       form="reduced to essential shapes", line="few, deliberate lines", mood="calm and precise"),
    _s("cyberpunk", "Cyberpunk", "style",
       "High-tech low-life: neon cities, chrome implants, rain and glow.",
       "cyberpunk aesthetic: neon-lit dystopian tech, chrome and rain",
       "futuristic dark", ("glow", ("#ff2bd6", "#1ad1ff", INK)),
       mood="neon-soaked, dystopian and electric",
       form="cybernetic implants and tech-wear", texture="chrome, glass and wet reflections"),
    _s("steampunk", "Steampunk", "style",
       "Victorian machines: brass gears, goggles, steam and rivets.",
       "steampunk aesthetic: Victorian brass machinery, gears and steam",
       "vintage ornate mechanical", ("gears", ("#b5803a", "#5b3a1e", BONE)),
       mood="inventive and Victorian", form="brass gears, goggles and clockwork",
       texture="polished brass and leather"),
    _s("brutalism", "Brutalism", "style",
       "Raw concrete and heavy blocks: massive, stark, uncompromising.",
       "brutalist aesthetic: raw concrete masses, stark geometry",
       "geometric hard minimal", ("blocks", ("#7d7d7d", "#bdbdbd", INK)),
       composition="massive, blocky geometry", mood="stark and uncompromising",
       lettering="heavy grotesque type", texture="raw concrete"),
    _s("graffiti", "Graffiti", "style",
       "Spray-painted wall art: wild letters, drips and bright fills.",
       "graffiti art: spray-painted wildstyle lettering with drips",
       "rough street bold", ("drip", ("#ff4d00", "#00c2a8", INK)),
       lettering="wildstyle graffiti letters", texture="spray paint, drips and overspray",
       mood="loud and rebellious"),
    _s("street_art", "Street art", "style",
       "Murals, stencils and paste-ups with a message.",
       "street art: stencils, paste-ups and murals with a message",
       "rough street graphic", ("stencil", (INK, "#e63946", BONE)),
       composition="poster-like, readable from across the street",
       texture="stencil edges and wall grit", mood="rebellious and pointed"),
    _s("vintage", "Vintage", "style",
       "Looks old: aged print, period type and faded ink.",
       "vintage aesthetic: aged print, period typography, faded ink",
       "vintage rough", ("grain", ("#c7b38a", "#6e5a3a", INK)),
       mood="nostalgic and worn-in", lettering="period-correct vintage lettering",
       texture="aged paper and faded ink"),
    _s("retro", "Retro", "style",
       "Bold 70s and 80s style: sunsets, chunky type and stripes.",
       "retro 1970s-80s graphic style: sunset stripes, chunky type",
       "vintage graphic flat", ("rays", ("#f4a261", "#e76f51", "#2a9d8f")),
       mood="playful and nostalgic", lettering="chunky retro display type",
       composition="badge or sunset-stripe layout"),
    _s("comic_book", "Comic book", "style",
       "Western comics: bold inks, dynamic poses and halftone colour.",
       "western comic book art: bold inks, dynamic action, halftone colour",
       "stylized graphic bold linear", ("halftone", ("#e63946", "#ffd166", INK)),
       form="heroic comic anatomy in dynamic poses", line="bold comic inking",
       composition="dynamic action framing", shading="spot blacks and halftone"),
    _s("technical_illustration", "Technical illustration", "style",
       "Precise drawings that explain how things work: cutaways and labels.",
       "technical illustration: precise cutaways, callouts and exploded views",
       "clean linear precise", ("grid", ("#1d3557", BONE, GREY)),
       composition="exploded views, cutaways and callouts", line="precise, even technical lines",
       form="accurate mechanical construction"),
    _s("architectural", "Architectural", "style",
       "Buildings and space drawn with perspective and structure.",
       "architectural drawing: strong perspective, structure and space",
       "clean linear precise", ("grid", (GREY, BONE, INK)),
       composition="strong perspective and structural framing",
       line="ruled architectural lines", mood="monumental and ordered"),
    _s("biomechanical", "Biomechanical", "style",
       "Flesh fused with machine: ribbed tubes, bones and metal.",
       "biomechanical art: flesh and machine fused, ribbed tubes, bone and metal",
       "dark ornate organic mechanical", ("waves", ("#4a5759", "#b0a99f", INK)),
       form="anatomy fused with machinery", texture="ribbed tubes, bone and metal",
       mood="unsettling and alien"),
    _s("japanese_traditional", "Japanese traditional", "style",
       "Ukiyo-e woodblock prints: waves, flat colour and flowing lines.",
       "traditional Japanese ukiyo-e style: flowing lines, flat colour, stylised waves",
       "vintage japanese flat linear", ("waves", ("#264653", "#e9c46a", BONE)),
       composition="ukiyo-e composition with stylised waves and clouds",
       line="flowing calligraphic outlines", mood="serene and timeless"),
    _s("medieval", "Medieval", "style",
       "Illuminated manuscripts, heraldry and knights.",
       "medieval aesthetic: illuminated manuscript, heraldry, knights",
       "vintage ornate flat", ("ornament", (GOLD, "#7b1e1e", "#1e3a5f")),
       composition="heraldic, framed layout", lettering="manuscript blackletter",
       mood="chivalric and devout"),
    _s("mythological", "Mythological", "style",
       "Gods, heroes and legends from the world's myths.",
       "mythological imagery: gods, heroes and legendary creatures",
       "ornate representational classical", ("rays", (GOLD, INK, BONE)),
       form="gods, heroes and legendary creatures", mood="epic and archetypal",
       composition="iconic, heroic staging"),
    _s("luxury", "Luxury", "style",
       "Premium and restrained: gold foil, black, fine detail and space.",
       "luxury aesthetic: restrained black and gold, fine detail, generous space",
       "minimal clean premium", ("flat", (INK, GOLD)),
       mood="premium and restrained", lettering="refined serif or fine-line monogram",
       composition="centred, spacious and balanced"),
    _s("grunge", "Grunge", "style",
       "90s dirt and noise: torn edges, scratches and photocopy grit.",
       "grunge aesthetic: torn edges, scratches, photocopy grit",
       "rough dark vintage", ("scribble", ("#4b4b3a", INK, "#a89f91")),
       texture="torn edges, scratches and photocopy grit", mood="raw and rebellious",
       lettering="distressed, scrawled type"),
    # ---- 2. Mediums and finishes -------------------------------------------------------------
    _s("graphite", "Graphite pencil", "medium",
       "Grey pencil shading: smooth gradients with a soft sheen.",
       "graphite pencil drawing with smooth tonal shading",
       "monochrome traditional", ("hatch", (GREY, BONE)), chroma=None,
       shading="smooth graphite tonal shading", line="pencil contours",
       texture="paper tooth under graphite"),
    _s("rough_sketch", "Rough pencil sketch", "medium",
       "Loose, fast pencil lines with construction marks left in.",
       "rough pencil sketch with loose gestural lines and construction marks",
       "monochrome rough traditional", ("scribble", (GREY, BONE)),
       affinity={"line": 3, "shading": 2},
       line="loose, gestural lines with construction marks", shading="quick scribbled tone"),
    _s("detailed_pencil", "Detailed pencil drawing", "medium",
       "Careful, finished pencil work with fine detail and full tonal range.",
       "detailed finished pencil drawing with full tonal range",
       "monochrome traditional ornate", ("hatch", (INK, GREY, BONE)),
       shading="fine, finished pencil rendering", line="precise pencil contours",
       texture="smooth paper"),
    _s("charcoal", "Charcoal", "medium",
       "Smudgy, velvety blacks and dramatic soft edges.",
       "charcoal drawing with velvety blacks and smudged soft edges",
       "monochrome rough traditional painterly", ("smoke", (INK, GREY, BONE)),
       shading="dramatic smudged charcoal values", texture="velvety charcoal on rough paper",
       line="broad, soft charcoal strokes"),
    _s("ink_drawing", "Ink drawing", "medium",
       "Pen and brush ink: crisp black lines and solid blacks.",
       "ink drawing with crisp black lines and solid spot blacks",
       "monochrome linear traditional", ("lines", (INK, BONE)),
       affinity={"line": 3}, line="crisp pen-and-brush ink", shading="solid spot blacks"),
    _s("ballpoint", "Ballpoint pen", "medium",
       "Everyday blue or black pen, built up in layers of fine strokes.",
       "ballpoint pen drawing built up in layered fine strokes",
       "linear traditional rough", ("scribble", ("#1f3a93", BONE)),
       line="fine layered ballpoint strokes", shading="built-up ballpoint hatching"),
    _s("fine_line", "Fine-line illustration", "medium",
       "Thin, even, delicate lines with lots of detail.",
       "fine-line illustration with thin, even, delicate lines",
       "linear clean ornate", ("lines", (INK, BONE)),
       affinity={"line": 3}, line="thin, even fine lines", shading="minimal line-based shading"),
    _s("crosshatching", "Crosshatching", "medium",
       "Shading made of crossing lines, layer on layer.",
       "crosshatched shading in layered crossing lines",
       "linear monochrome ornate traditional", ("crosshatch", (INK, BONE)),
       affinity={"shading": 3, "line": 2}, shading="layered crosshatching",
       line="hatched line texture"),
    _s("stippling", "Stippling", "medium",
       "Shading made of thousands of tiny dots.",
       "stippled shading built from thousands of dots",
       "monochrome ornate traditional", ("dots", (INK, BONE)),
       affinity={"shading": 3}, shading="dense stippled dots", texture="dotted surface"),
    _s("etching", "Etching", "medium",
       "Old print look: fine scratched lines bitten into metal.",
       "etching: fine bitten lines and plate tone of an intaglio print",
       "monochrome linear vintage ornate traditional", ("hatch", ("#2b2118", "#e8dcc2")),
       affinity={"shading": 3, "line": 3, "texture": 2},
       shading="fine etched hatching with plate tone", line="fine bitten intaglio lines",
       texture="intricate etched texture"),
    _s("engraving", "Engraving", "medium",
       "Banknote-style lines that swell and taper to model form.",
       "engraving: swelling, tapering parallel lines like a banknote or old print",
       "monochrome linear vintage ornate traditional", ("lines", ("#1b1b1b", "#efe6cf")),
       affinity={"shading": 3, "line": 3}, shading="swelling engraved line shading",
       line="tapering engraved lines that follow the form"),
    _s("woodcut", "Woodcut", "medium",
       "Carved wood print: bold blacks, chunky gouged lines.",
       "woodcut print: bold carved blacks and chunky gouged lines",
       "monochrome rough graphic vintage traditional", ("blocks", (INK, BONE)),
       affinity={"line": 3, "shading": 3, "texture": 2},
       line="chunky gouged lines", shading="bold carved black masses",
       texture="wood grain in the print"),
    _s("scratchboard", "Scratchboard", "medium",
       "White lines scratched out of black: dramatic and precise.",
       "scratchboard: fine white lines scratched out of solid black",
       "monochrome linear dark ornate", ("hatch", (INK, "#f4f1ea")),
       affinity={"shading": 3, "line": 3}, shading="white scratched highlights out of black",
       line="precise scratched white lines"),
    _s("watercolor", "Watercolor", "medium",
       "Soft, transparent washes that bleed and bloom.",
       "watercolor with soft transparent washes, blooms and bleeding edges",
       "painterly color traditional organic", ("gradient", ("#7fb3d5", "#f5cba7", BONE)),
       shading="transparent watercolor washes", texture="paper with pigment blooms",
       color="soft, luminous transparent colour"),
    _s("oil_painting", "Oil painting", "medium",
       "Rich, blended paint with visible brushwork.",
       "oil painting with rich blended colour and visible brushwork",
       "painterly traditional photoreal", ("brush", ("#7a4b2a", "#c8a165", "#2e4057")),
       shading="rich blended oil paint", texture="visible brushwork and canvas"),
    _s("acrylic", "Acrylic painting", "medium",
       "Punchy painted colour with crisp, matte brush edges.",
       "acrylic painting with punchy matte colour and crisp brush edges",
       "painterly traditional", ("brush", ("#e76f51", "#2a9d8f", BONE)),
       shading="opaque acrylic paint", texture="matte brush strokes"),
    _s("airbrush", "Airbrush", "medium",
       "Smooth sprayed gradients: chrome, glow and 80s polish.",
       "airbrush rendering with smooth sprayed gradients",
       "smooth futuristic", ("gradient", ("#ff6ec7", "#7f5af0", INK)),
       shading="smooth sprayed airbrush gradients", texture="soft overspray"),
    _s("digital_painting", "Digital painting", "medium",
       "Painted on a tablet: clean blends and concept-art finish.",
       "digital painting with clean blends and a concept-art finish",
       "painterly smooth", ("brush", ("#264653", "#e9c46a", INK)),
       shading="digitally painted light and blends", texture="clean digital brushwork"),
    _s("screen_print", "Screen print", "medium",
       "Flat layers of ink, slightly off-register, like a gig poster.",
       "screen print look: flat ink layers, slight misregistration",
       "flat graphic print vintage", ("blocks", ("#e63946", "#1d3557", BONE)),
       shading="flat ink layers with no gradients", texture="ink layers slightly off-register",
       color="a few flat spot inks"),
    _s("halftone", "Halftone", "medium",
       "Tone made from printed dots of different sizes.",
       "halftone dot shading like vintage print",
       "graphic print vintage", ("halftone", (INK, BONE)),
       affinity={"shading": 3, "texture": 2}, shading="halftone dot tones",
       texture="visible print dots"),
    _s("vector", "Vector", "medium",
       "Clean, sharp shapes with flat colour: scales to any size.",
       "clean vector graphic: sharp shapes, flat fills, no texture",
       "flat clean graphic", ("flat", ("#e63946", INK, BONE)),
       shading="flat vector fills", line="perfectly clean vector edges"),
    _s("blueprint", "Blueprint", "medium",
       "White technical lines on blueprint blue, with grids and notes.",
       "blueprint: white technical lines on deep blue with grid and annotations",
       "clean linear precise", ("grid", ("#0b3d91", "#e6f0ff")),
       line="white technical drafting lines", texture="blueprint grid paper",
       color="white on blueprint blue", composition="drafting layout with annotations"),
    _s("photographic", "Photographic", "medium",
       "Looks like a real photograph: lens, depth of field, real light.",
       "photographic image: real lens, depth of field and natural light",
       "photoreal smooth", ("gradient", (GREY, INK, BONE)),
       shading="photographic light and depth of field", texture="true photographic detail"),
    # ---- 3. Tattoo styles --------------------------------------------------------------------
    _s("blackwork", "Blackwork", "tattoo",
       "Heavy solid black ink: bold shapes and strong contrast.",
       "blackwork tattoo: heavy solid black fills and bold shapes",
       "monochrome bold graphic dark", ("blocks", (INK, BONE)),
       affinity={"shading": 3, "line": 3}, shading="solid black fills",
       line="bold blackwork shapes", mood="heavy and striking"),
    _s("black_grey_realism", "Black and grey realism", "tattoo",
       "Realistic tattoo shading in soft greys, like a photo on skin.",
       "black and grey realism tattoo: soft grey wash, realistic shading",
       "monochrome photoreal", ("smoke", (INK, GREY, BONE)),
       affinity={"shading": 3, "form": 2}, shading="smooth grey-wash realism",
       form="realistic tattoo portraiture"),
    _s("fine_line_tattoo", "Fine line", "tattoo",
       "Delicate single-needle tattoo lines; small and elegant.",
       "fine line tattoo: delicate single-needle linework",
       "linear minimal clean", ("lines", (INK, BONE)),
       line="delicate single-needle lines", composition="small, elegant and airy"),
    _s("american_traditional", "American traditional", "tattoo",
       "Old-school flash: thick outlines, bold red, green and yellow.",
       "American traditional tattoo flash: thick outlines, limited bold colours",
       "bold graphic flat vintage", ("flat", ("#c1121f", "#2a9d8f", "#ffb703", INK)),
       line="thick, confident outlines", shading="solid colour and whip shading",
       color="bold red, green and yellow", composition="iconic flash emblem"),
    _s("neo_traditional", "Neo-traditional", "tattoo",
       "Traditional tattoo, richer: varied line weight and deeper colours.",
       "neo-traditional tattoo: varied line weight, ornate framing, rich colour",
       "bold ornate graphic", ("ornament", ("#6a040f", GOLD, "#2d6a4f")),
       line="varied, decorative line weight", shading="rich, blended colour shading",
       composition="ornate framed emblem"),
    _s("irezumi", "Japanese Irezumi", "tattoo",
       "Large Japanese tattoo work: dragons, koi, waves and wind bars.",
       "Japanese irezumi tattoo: dragons, koi, waves and wind bars in flowing composition",
       "japanese bold ornate", ("waves", ("#1d3557", "#e63946", INK)),
       composition="large flowing composition with waves and wind bars",
       line="bold flowing outlines", mood="mythic and powerful"),
    _s("tribal", "Tribal", "tattoo",
       "Bold black curving shapes and points.",
       "tribal tattoo: bold black flowing shapes and points",
       "monochrome bold graphic flat", ("blocks", (INK, BONE)),
       line="bold black flowing shapes", composition="symmetrical flowing forms"),
    _s("geometric", "Geometric", "tattoo",
       "Precise shapes, sacred geometry and patterns.",
       "geometric tattoo: precise lines, sacred geometry, patterns",
       "geometric clean linear precise", ("grid", (INK, BONE)),
       line="precise geometric lines", composition="sacred-geometry structure"),
    _s("chicano", "Chicano", "tattoo",
       "LA black-and-grey script, portraits and soft shading.",
       "Chicano tattoo: fine black-and-grey shading, script lettering, portraits",
       "monochrome ornate", ("smoke", (INK, GREY, BONE)),
       shading="soft black-and-grey shading", lettering="ornate Chicano script",
       form="fine portraiture"),
    _s("dotwork", "Dotwork", "tattoo",
       "Tattoo shading made entirely of dots.",
       "dotwork tattoo: shading made entirely of dots",
       "monochrome ornate geometric", ("dots", (INK, BONE)),
       affinity={"shading": 3}, shading="dotwork shading gradients"),
    _s("ornamental", "Ornamental", "tattoo",
       "Lace, jewellery and mandala-like decoration.",
       "ornamental tattoo: lace, filigree and mandala-like decoration",
       "ornate geometric", ("ornament", (INK, BONE)),
       composition="symmetrical ornamental framing", line="filigree linework"),
    _s("trash_polka", "Trash polka", "tattoo",
       "Chaotic collage of realism, black splatters and red strokes.",
       "trash polka tattoo: collage of realism, black splatter and red brush strokes",
       "rough bold graphic", ("brush", (INK, "#d00000", BONE)),
       composition="chaotic collage with brush strokes and type", color="black and red only",
       texture="splatter and smears", mood="aggressive"),
    _s("dark_illustrative", "Dark illustrative", "tattoo",
       "Dark, detailed tattoo illustration: skulls, horror, heavy shading.",
       "dark illustrative tattoo: detailed horror imagery with heavy shading",
       "dark ornate monochrome", ("crosshatch", (INK, "#3d0c02", BONE)),
       shading="heavy, detailed dark shading", mood="macabre", line="detailed illustrative lines"),
    _s("engraving_tattoo", "Engraving tattoo", "tattoo",
       "Tattoo that imitates old engraved prints: fine parallel lines.",
       "engraving-style tattoo: fine parallel line shading like old prints",
       "monochrome linear vintage ornate", ("lines", (INK, BONE)),
       affinity={"shading": 3, "line": 3}, shading="engraved parallel-line shading",
       line="tapering engraved lines"),
    _s("gothic_tattoo", "Gothic tattoo", "tattoo",
       "Dark tattoo work: blackletter, cathedrals, skulls and roses.",
       "gothic tattoo: blackletter, cathedral arches, skulls and roses",
       "dark ornate monochrome", ("arches", (INK, BONE)),
       lettering="blackletter tattoo script", mood="dark and devout"),
    _s("biomech_tattoo", "Biomechanical tattoo", "tattoo",
       "Tattoo that looks like machinery under torn skin.",
       "biomechanical tattoo: machinery under torn skin",
       "dark organic mechanical", ("gears", (GREY, INK, "#7a1f1f")),
       form="machinery beneath torn skin", shading="3D tattoo shading"),
    # ---- 4. Textures and surface effects -----------------------------------------------------
    _s("distressed", "Distressed", "texture", "Worn print with cracks and missing ink.",
       "distressed print texture with missing ink", "rough vintage",
       ("cracks", (INK, BONE)), texture="worn, cracked, missing-ink print texture"),
    _s("weathered", "Weathered", "texture", "Aged by sun, rain and time.",
       "weathered, sun-and-rain worn surface", "rough vintage",
       ("grain", ("#8d7b68", BONE)), texture="weathered, time-worn surface"),
    _s("cracked", "Cracked", "texture", "Fine cracks across the surface like old paint.",
       "fine crackle across the surface", "rough vintage",
       ("cracks", ("#5a4a3a", BONE)), texture="crackle like old paint"),
    _s("faded", "Faded", "texture", "Washed-out ink, as if it has been through many washes.",
       "faded, washed-out ink", "vintage soft",
       ("gradient", ("#b8b0a0", "#e8e2d4")), texture="faded, softened ink"),
    _s("vintage_wash", "Vintage wash", "texture", "Soft, sun-bleached look of a vintage tee.",
       "vintage wash: soft sun-bleached ink", "vintage soft",
       ("grain", ("#a89f91", BONE)), texture="soft vintage-wash bleaching"),
    _s("paper_grain", "Paper grain", "texture", "The tooth and fibre of real paper.",
       "visible paper grain", "traditional", ("grain", ("#d9cdb2", BONE)),
       texture="visible paper tooth and fibre"),
    _s("film_grain", "Film grain", "texture", "Fine photographic grain over everything.",
       "fine photographic film grain", "photoreal vintage",
       ("grain", (GREY, INK)), texture="fine film grain"),
    _s("ink_bleed", "Ink bleed", "texture", "Ink soaking into the paper at the edges.",
       "ink bleeding into the paper at the edges", "rough traditional organic",
       ("smoke", (INK, BONE)), texture="ink bleeding at the edges"),
    _s("rough_brush", "Rough brush", "texture", "Ragged, energetic brush marks.",
       "ragged, energetic brush marks", "rough painterly",
       ("brush", (INK, BONE)), texture="ragged brush marks", line="rough brush edges"),
    _s("dry_brush", "Dry brush", "texture", "Scratchy, broken strokes of a dry brush.",
       "dry-brush strokes with broken, scratchy edges", "rough painterly",
       ("brush", (INK, "#bdb2a0")), texture="scratchy dry-brush strokes"),
    _s("metallic", "Metallic", "texture", "Shiny metal sheen, like gold or silver foil.",
       "metallic sheen like foil", "premium smooth",
       ("gradient", (GOLD, "#fff1b8", "#6b5310")), texture="metallic foil sheen"),
    _s("brushed_steel", "Brushed steel", "texture", "Fine parallel scratches of steel.",
       "brushed steel with fine parallel scratches", "hard mechanical",
       ("lines", ("#9aa0a6", "#d9dde1")), texture="brushed steel grain"),
    _s("concrete", "Concrete", "texture", "Raw, porous grey concrete.",
       "raw porous concrete", "hard rough", ("grain", ("#8e8e8e", "#bdbdbd")),
       texture="raw porous concrete"),
    _s("marble", "Marble", "texture", "Smooth stone with flowing veins.",
       "veined marble", "classical premium", ("veins", ("#f1eee8", GREY, GOLD)),
       texture="polished veined marble"),
    _s("stone", "Stone", "texture", "Carved, chipped rock surface.",
       "chipped, carved stone", "hard rough classical", ("grain", ("#6f6a62", "#a59e92")),
       texture="carved, chipped stone"),
    _s("chrome", "Chrome", "texture", "Mirror-like chrome reflections.",
       "mirror chrome reflections", "futuristic smooth",
       ("gradient", ("#e6e6e6", "#5c5c5c", "#1ad1ff")), texture="mirror-like chrome"),
    _s("rust", "Rust", "texture", "Corroded orange-brown metal.",
       "rusted, corroded metal", "rough mechanical vintage",
       ("cracks", ("#8b3a0f", "#c26a2e", "#3a2416")), texture="rust and corrosion"),
    _s("embossed", "Embossed", "texture", "Raised from the surface, like a stamped seal.",
       "embossed, raised relief", "premium", ("flat", ("#cfc8b8", "#f1ece0")),
       texture="raised embossed relief"),
    _s("carved", "Carved", "texture", "Cut into wood or stone like a relief.",
       "carved relief in wood or stone", "traditional", ("lines", ("#7a5a3a", "#c49a6c")),
       texture="carved relief"),
    _s("glowing", "Glowing", "texture", "Light shining from inside the artwork.",
       "inner glow and light bloom", "futuristic",
       ("glow", ("#ffd166", "#ff6b00", INK)), texture="inner glow and bloom"),
    _s("smoke", "Smoke", "texture", "Wisps and curls of smoke drifting through.",
       "drifting smoke wisps", "dark organic", ("smoke", (GREY, INK)),
       texture="drifting smoke wisps", mood="mysterious"),
    _s("fragmented", "Fragmented", "texture", "Broken into shards, glitches or pieces.",
       "fragmented into shards", "geometric conceptual",
       ("shards", (INK, GOLD, GREY)), texture="shattered fragments", composition="split pieces"),
    # ---- 5. Colour treatment -----------------------------------------------------------------
    _s("pure_bw", "Pure black and white", "color",
       "Only black and white: no greys at all.", "pure black and white, no greys",
       "monochrome", ("flat", (INK, "#ffffff")), chroma=0,
       color="pure black and white only, no greys"),
    _s("black_grey", "Black and grey", "color", "Black with soft grey shading, no colour.",
       "black and grey only", "monochrome", ("gradient", (INK, GREY, "#ffffff")), chroma=0,
       color="black and grey only"),
    _s("grayscale", "Grayscale", "color", "The full range of greys, no colour.",
       "grayscale", "monochrome", ("gradient", (INK, GREY, "#f5f5f5")), chroma=0,
       color="full grayscale range, no colour"),
    _s("monochromatic", "Monochromatic", "color", "Shades of one single colour.",
       "monochromatic: shades of one colour", "", ("gradient", ("#1d3557", "#a8dadc")),
       chroma=1, color="shades of a single hue"),
    _s("single_ink", "Single ink", "color", "One ink colour on the garment, ready to print.",
       "single ink colour", "print", ("flat", (BONE, INK)), chroma=1,
       color="one ink colour only"),
    _s("two_tone", "Two-tone", "color", "Exactly two colours working together.",
       "two-tone", "print graphic", ("flat", (INK, GOLD)), chroma=2,
       color="exactly two colours"),
    _s("limited_palette", "Limited palette", "color", "Three to four carefully chosen colours.",
       "limited palette of three or four colours", "graphic",
       ("blocks", (INK, GOLD, RED, BONE)), chroma=2,
       color="a limited palette of three or four colours"),
    _s("muted", "Muted colours", "color", "Soft, low-saturation colours.",
       "muted, low-saturation colours", "soft", ("blocks", ("#8d99ae", "#b5a886", "#6d6875")),
       chroma=2, color="muted, desaturated colours"),
    _s("earth_tones", "Earth tones", "color", "Browns, ochres, olives and clay.",
       "earth tones", "organic vintage", ("blocks", ("#7f5539", "#b08968", "#606c38")),
       chroma=2, color="earth tones: browns, ochres, olives"),
    _s("high_contrast", "High contrast", "color", "Deep darks against bright lights.",
       "high contrast", "bold", ("flat", (INK, "#ffffff")), chroma=None,
       color="deep darks against bright lights"),
    _s("neon", "Neon", "color", "Electric glowing colours: pink, cyan, acid green.",
       "neon colours", "futuristic", ("glow", ("#ff2bd6", "#1ad1ff", "#b9ff2b")), chroma=3,
       color="electric neon colours"),
    _s("washed_vintage", "Washed vintage", "color", "Faded, sun-bleached colour.",
       "washed vintage colour", "vintage soft", ("blocks", ("#c9a690", "#9fb1a3", "#e8dcc2")),
       chroma=2, color="faded, sun-bleached colour"),
    _s("full_color", "Full color", "color", "Every colour available.",
       "full colour", "color", ("blocks", ("#e63946", "#f4a261", "#2a9d8f", "#457b9d")),
       chroma=3, color="full colour"),
    _s("custom_palette", "Custom color palette", "color",
       "Your own colours (set the palette in the direction or the Studio).",
       "the person's own palette", "", ("blocks", (INK, GOLD, BONE)), chroma=2,
       color="only the person's chosen palette colours"),
    _s("color_accents", "Selective color accents", "color",
       "Mostly monochrome with one accent colour where it matters.",
       "monochrome with one selective accent colour", "",
       ("flat", (INK, BONE, RED)), chroma=None,
       color="monochrome with one selective accent colour where it matters"),
    # ---- 6. Streetwear and tactical apparel graphics (ADR 0036) -----------------------------
    # Illustration traditions the faith, warrior and strength apparel look is built from.
    _s("tattoo_flash", "Tattoo flash", "tattoo",
       "Classic flash-sheet designs: one bold, iconic image per design, made to be copied "
       "onto skin.",
       "tattoo flash design: one iconic motif, bold even outlines, solid black spot shading, "
       "simple readable shapes",
       "linear graphic bold traditional", ("lines", (INK, RED, BONE)),
       affinity={"line": 3, "composition": 2},
       line="bold, even flash outlines", shading="solid black spot shading and simple whip "
       "shading", composition="one iconic motif that reads as a stamp", mood="bold and iconic"),
    _s("pen_and_ink", "Pen and ink", "medium",
       "Drawn with a technical or dip pen: controlled lines and hatched tone, no grey wash.",
       "pen-and-ink illustration: controlled nib lines, hatched and cross-hatched tone, "
       "no washes",
       "monochrome linear traditional", ("crosshatch", (INK, BONE)),
       affinity={"line": 3, "shading": 3},
       line="controlled nib linework with tapered strokes", shading="hatched and "
       "cross-hatched tone built from lines"),
    _s("religious_iconography", "Religious iconography", "style",
       "Sacred imagery used with reverence: crosses, crowns of thorns, halos, doves, "
       "lions, open hands, stained-glass and icon structure.",
       "reverent religious iconography: sacred symbols, frontal icon-like figures, halos, "
       "radiance and solemn symmetry",
       "ornate traditional", ("rays", (INK, GOLD, BONE)),
       form="frontal, iconic figures and sacred symbols drawn with reverence",
       composition="symmetrical, centred icon structure with radiance or a halo behind",
       mood="solemn, reverent and resolute",
       lettering="scripture-like serif or blackletter set with dignity"),
    _s("tactical", "Tactical and militant symbolism", "style",
       "Military discipline as a visual language: insignia, chevrons, crossed blades, "
       "helmets, ranks and unit-patch structure, used as symbols, never as glorified "
       "violence.",
       "tactical and militant symbolism: insignia, chevrons, crossed blades, helmets and "
       "unit-patch structure, disciplined and austere",
       "bold graphic rough", ("stencil", ("#4b5320", INK, BONE)),
       form="austere soldiers, helmets, armour and gear seen as symbols of discipline",
       composition="insignia and unit-patch structure: crests, chevrons, crossed elements",
       mood="disciplined, resolute and battle-ready",
       lettering="military stencil and serial-number type"),
    _s("strength_culture", "Strength culture", "style",
       "Iron and grit treated as heritage: old-school strongmen, chalk, iron plates, "
       "lions and bulls as symbols, the quiet weight of discipline.",
       "strength-culture imagery: old-school iron, chalk and grit treated as heritage "
       "symbols, heavy and earned",
       "bold vintage rough", ("blocks", (INK, BONE, GOLD)),
       form="powerful, heavy forms: iron, muscle as sculpture, lions and bulls as emblems",
       mood="heavy, earned and unbreakable",
       lettering="heavy athletic block letters"),
    # Apparel layouts: how the graphic is built on the garment.
    _s("circular_emblem", "Circular emblem with ring text", "layout",
       "A central illustration inside a circle, with words curving around it top and "
       "bottom, like a seal.",
       "circular emblem: central illustration framed by a ring with curved uppercase text "
       "along the top and bottom arcs",
       "graphic bold", ("rays", (INK, BONE)),
       composition="central image inside a ring, words on the top and bottom arcs, small "
       "separators where they meet",
       lettering="uppercase words curved along the ring"),
    _s("badge_crest", "Badge and crest", "layout",
       "A shield, crest or patch shape that holds the image and a banner of words.",
       "badge or crest layout: the image held inside a shield, crest or patch outline with "
       "a ribbon banner of words",
       "graphic ornate", ("ornament", (INK, GOLD, BONE)),
       composition="symmetrical shield or patch holding the image, ribbon banner below",
       lettering="words on a ribbon banner and a small arched top line"),
    _s("poster_layout", "Poster layout", "layout",
       "Built like a poster: a big headline, the image as the main block and small "
       "supporting lines.",
       "poster-structured graphic: a dominant headline, one large image block and small "
       "supporting lines of text, strict hierarchy",
       "graphic bold", ("grid", (INK, BONE, RED)),
       composition="poster structure: headline band, one large image block, small footer "
       "lines",
       lettering="a dominant headline with small supporting lines"),
    _s("back_statement", "Back-print statement", "layout",
       "A large graphic for the back of a shirt or hoodie, reading from across a room.",
       "large back-print statement graphic: tall composition filling a 12 x 16 inch back "
       "print, strong silhouette readable at a distance",
       "bold graphic", ("blocks", (INK, BONE)),
       composition="tall back print: headline across the shoulders, main image below, small "
       "footer line",
       lettering="large headline across the shoulders, small footer text"),
    _s("negative_space", "Balanced negative space", "layout",
       "Lets empty space do work: the image breathes and reads instantly.",
       "balanced negative space: a clear silhouette with generous empty space around it",
       "minimal clean", ("flat", (INK, BONE)),
       composition="clear silhouette with generous, balanced negative space; nothing "
       "crowds the edges"),
    # Typography styles: how the words are drawn and set.
    _s("bold_uppercase", "Bold uppercase", "lettering",
       "Heavy capital letters that hit hard: condensed or wide, tightly set.",
       "bold, heavy uppercase lettering, tightly set",
       "bold graphic", ("blocks", (INK, BONE)),
       lettering="heavy condensed uppercase, tightly tracked"),
    _s("distressed_type", "Distressed lettering", "lettering",
       "Letters worn like an old print: cracks and missing ink inside the strokes.",
       "distressed lettering with cracked, worn ink inside the strokes",
       "rough vintage", ("cracks", (INK, BONE)),
       lettering="letterforms worn with cracks and missing ink, still fully legible",
       texture="worn ink inside the letter strokes"),
    _s("military_stencil", "Military stencil", "lettering",
       "Stencil letters with bridges, like crates and gear markings.",
       "military stencil lettering with bridged letterforms",
       "rough graphic", ("stencil", ("#4b5320", INK)),
       lettering="military stencil capitals with bridged letterforms, utilitarian spacing"),
    _s("blackletter", "Blackletter", "lettering",
       "Gothic calligraphic letters with broken strokes, like old scripture and "
       "manuscripts.",
       "blackletter (gothic) lettering with broken, angular pen strokes",
       "ornate vintage traditional", ("ornament", (INK, BONE)),
       lettering="sharp blackletter (textura or fraktur) with broken, angular strokes"),
    _s("arched_type", "Curved and arched text", "lettering",
       "Words set on a curve: arched over the image or around a circle.",
       "lettering set on a curve, arched over the image or around a circle",
       "graphic", ("arches", (INK, BONE)),
       lettering="words on a true arc over or around the image, evenly spaced"),
    _s("stacked_type", "Stacked type", "lettering",
       "Several short words stacked into a tight block, each line filling the same width.",
       "stacked lettering: short words stacked into a tight justified block",
       "bold graphic", ("grid", (INK, BONE)),
       lettering="short words stacked in a tight block, each line the same width"),
)  # fmt: skip

SEED_KEYS = frozenset(s.key for s in SEED)

# Opposing tags that pull a blend apart, with how to make the pair work.
TENSIONS: tuple[tuple[str, str, str], ...] = (
    ("photoreal", "flat",
     "photographic depth against flat shapes: let one set the drawing and keep the other to "
     "the finish (posterised realism), or lower one of them"),
    ("photoreal", "abstract",
     "a recognisable real subject against pure abstraction: keep the subject real and let "
     "abstraction shape only the background or the composition"),
    ("photoreal", "cartoonish",
     "realistic rendering against cartoon conventions: keep realistic anatomy and borrow only "
     "framing and line economy from the cartoon style"),
    ("minimal", "ornate",
     "minimal against ornate: put the detail into one focal element and keep everything "
     "else empty"),
    ("clean", "rough",
     "clean edges against rough texture: keep the drawing clean and add roughness only as a "
     "surface texture, or the other way round"),
    ("vintage", "futuristic",
     "old against futuristic: it works as retro-futurism only when one era is clearly the "
     "base and the other an accent"),
    ("painterly", "linear",
     "painted blends against pure line: keep strong line for the drawing and paint only the "
     "light, or drop the outlines"),
    ("smooth", "rough",
     "smooth sprayed finish against rough texture: confine the texture to the edges or the "
     "background"),
)  # fmt: skip

# Pairs that work especially well, with why (both directions are used).
PAIRS: tuple[tuple[str, str, str], ...] = (
    ("realism", "graphite", "realistic forms suit graphite's smooth tonal range"),
    ("realism", "manga", "realistic anatomy with manga framing gives mature, cinematic work"),
    ("dark_fantasy", "blackwork", "grim myth reads hardest in solid blackwork"),
    ("dark_fantasy", "engraving", "engraved lines give dark fantasy an old-print gravity"),
    ("dark_fantasy", "etching", "etched hatching suits ruins, armour and dread"),
    ("industrial", "distressed", "worn print suits steel and utilitarian type"),
    ("industrial", "engraving", "engraved line work gives machinery precision"),
    ("classical", "charcoal", "charcoal models sculptural forms beautifully"),
    ("classical", "color_accents", "one accent colour makes marble figures modern"),
    ("classical", "marble", "marble texture belongs to classical sculpture"),
    ("anime", "semi_realism", "realistic proportions make anime-inspired work feel mature"),
    ("seinen", "crosshatching", "seinen's grit lives in dense crosshatching"),
    ("seinen", "ink_drawing", "seinen is drawn in heavy ink"),
    ("gothic", "engraving", "engraving's line suits gothic ornament"),
    ("gothic", "blackwork", "gothic shapes read strongly in blackwork"),
    ("japanese_traditional", "woodcut", "ukiyo-e was woodblock printed"),
    ("japanese_traditional", "irezumi", "irezumi grew out of ukiyo-e imagery"),
    ("mythological", "engraving", "myth feels timeless in engraved line"),
    ("cyberpunk", "neon", "neon colour is cyberpunk's light source"),
    ("cyberpunk", "chrome", "chrome and wet reflections define cyberpunk surfaces"),
    ("steampunk", "metallic", "brass sheen is steampunk's material"),
    ("brutalism", "concrete", "brutalism is raw concrete"),
    ("graffiti", "screen_print", "flat ink layers keep graffiti printable"),
    ("street_art", "halftone", "halftone gives stencils a printed grit"),
    ("vintage", "screen_print", "slight misregistration sells vintage print"),
    ("vintage", "faded", "faded ink is the vintage tell"),
    ("retro", "screen_print", "retro graphics were screen printed"),
    ("comic_book", "halftone", "halftone dots are comic colour"),
    ("luxury", "metallic", "metallic sheen reads as premium"),
    ("luxury", "fine_line", "fine line keeps luxury restrained"),
    ("grunge", "distressed", "distress is grunge's surface"),
    ("minimalism", "fine_line_tattoo", "a few fine lines are minimal by nature"),
    ("biomechanical", "black_grey_realism", "grey realism gives biomech its depth"),
    ("medieval", "woodcut", "medieval prints were woodcuts"),
    ("technical_illustration", "blueprint", "technical drawings live on blueprint"),
    ("surrealism", "oil_painting", "surrealism paints the impossible convincingly"),
    ("dark_illustrative", "pure_bw", "pure black and white keeps dark work printable"),
    ("blackwork", "pure_bw", "blackwork is pure black ink"),
    ("engraving", "single_ink", "engraving prints in one ink"),
    ("woodcut", "two_tone", "woodcuts print in one or two colours"),
    # Streetwear and tactical apparel graphics (ADR 0036).
    ("circular_emblem", "arched_type", "ring text is what makes an emblem a seal"),
    ("circular_emblem", "engraving", "engraved line inside a ring reads like a struck medal"),
    ("circular_emblem", "blackwork", "a solid black emblem stays legible at any size"),
    ("badge_crest", "blackletter", "blackletter banners belong on crests"),
    ("badge_crest", "tactical", "crests and unit patches share one structure"),
    ("back_statement", "bold_uppercase", "a heavy headline carries a back print at distance"),
    ("back_statement", "distressed", "a worn print surface makes a big back piece feel lived in"),
    ("poster_layout", "stacked_type", "stacked words make a poster headline"),
    ("tactical", "military_stencil", "stencil type is the voice of gear and crates"),
    ("tactical", "woodcut", "carved blacks give militant symbols weight"),
    ("religious_iconography", "engraving", "devotional prints were engraved"),
    ("religious_iconography", "blackletter", "blackletter is the lettering of scripture"),
    ("religious_iconography", "woodcut", "woodcut is the oldest devotional print"),
    ("strength_culture", "bold_uppercase", "heavy letters suit heavy iron"),
    ("strength_culture", "engraving", "engraving turns strongmen into heritage"),
    ("tattoo_flash", "pure_bw", "flash in one ink prints clean"),
    ("tattoo_flash", "blackwork", "flash shading is solid black"),
    ("pen_and_ink", "crosshatching", "pen and ink builds tone by hatching"),
    ("distressed_type", "distressed", "worn letters and a worn image share one print"),
    ("blackletter", "gothic", "blackletter is gothic lettering"),
)  # fmt: skip


MAX_PICKS = 12


class StylePick(BaseModel):
    """One selected style in a blend."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    influence: int = Field(default=60, ge=0, le=100)
    locked: bool = False
    # A look to keep out (an Artwork DNA "excluded" trait): never blended, sent as avoid.
    excluded: bool = False


class StyleBlend(BaseModel):
    """The person's style selection (ArtDirection.styles and saved directions/presets)."""

    model_config = ConfigDict(extra="forbid")

    picks: list[StylePick] = Field(default_factory=list, max_length=MAX_PICKS)
    primary: str = Field(default="", max_length=64)
    palette: list[str] = Field(default_factory=list, max_length=8)  # custom palette colours
    note: str = Field(default="", max_length=300)  # the person's own words on the blend
    # Definitions of the custom styles it uses (visual_style rows), carried with the blend so
    # every stage can read them without the database.
    custom: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_PICKS)

    @field_validator("picks")
    @classmethod
    def _unique(cls, v: list[StylePick]) -> list[StylePick]:
        seen: set[str] = set()
        out = []
        for p in v:
            if p.key not in seen:
                seen.add(p.key)
                out.append(p)
        return out

    @field_validator("palette")
    @classmethod
    def _palette(cls, v: list[str]) -> list[str]:
        return [" ".join(str(x).split())[:40] for x in v if str(x).strip()][:8]

    def active(self) -> list[StylePick]:
        return [p for p in self.picks if p.influence > 0 and not p.excluded]

    def excluded(self) -> list[str]:
        return [p.key for p in self.picks if p.excluded]

    def empty(self) -> bool:
        return not self.active()


def parse_blend(data: Any) -> StyleBlend:
    if isinstance(data, StyleBlend):
        return data
    if isinstance(data, dict) and data:
        try:
            return StyleBlend.model_validate(
                {k: v for k, v in data.items() if k in StyleBlend.model_fields}
            )
        except ValueError:
            pass
    return StyleBlend()


# ---- the library ----------------------------------------------------------------------------


def custom_style(row: dict[str, Any]) -> Style:
    aspects = {k: str(v)[:200] for k, v in (row.get("aspects") or {}).items() if k in ASPECTS}
    sw = row.get("swatch") or {}
    pattern = str(sw.get("pattern") or "figure")
    colors = tuple(str(c) for c in sw.get("colors") or (INK, GOLD))[:4] or (INK, GOLD)
    return Style(
        key=str(row["key"]), name=str(row["name"]), category=str(row.get("category") or "custom"),
        description=str(row.get("description") or ""), look=str(row.get("look") or ""),
        aspects=aspects or {"mood": str(row.get("look") or row["name"])},
        tags=tuple(str(t) for t in row.get("tags") or []),
        swatch=(pattern if pattern in PATTERNS else "figure", colors),
        chroma=row.get("chroma"), custom=True, source=str(row.get("source") or "person"),
    )  # fmt: skip


def lib_for(blend: StyleBlend) -> dict[str, Style]:
    """The library a stored blend is read with: built-ins plus the custom styles it carries."""
    out = []
    for row in blend.custom:
        try:
            out.append(custom_style(row))
        except (KeyError, TypeError, ValueError):
            continue
    return library(out)


def library(custom: list[Style] | None = None) -> dict[str, Style]:
    out = {s.key: s for s in SEED}
    for s in custom or []:
        if s.key not in SEED_KEYS:
            out[s.key] = s
    return out


# ---- influence and the blend recipe ---------------------------------------------------------


def influence_word(n: int) -> str:
    if n >= 75:
        return "dominant"
    if n >= 50:
        return "strong"
    if n >= 25:
        return "noticeable"
    return "a hint"


@dataclass
class AspectPlan:
    aspect: str
    owner: str  # style key
    phrase: str
    support: list[tuple[str, str]] = field(default_factory=list)  # (key, phrase)


@dataclass
class Recipe:
    primary: str
    order: list[tuple[str, int]]  # (key, influence), primary first
    aspects: list[AspectPlan]
    conflicts: list[dict[str, Any]]
    unknown: list[str]


PRIMARY_BONUS = 1.35


def primary_of(blend: StyleBlend, lib: dict[str, Style]) -> str:
    act = [p for p in blend.active() if p.key in lib]
    if not act:
        return ""
    if blend.primary and any(p.key == blend.primary for p in act):
        return blend.primary
    # The strongest artistic style, else the strongest of anything.
    styles = [p for p in act if lib[p.key].category in ("style", "custom", "tattoo")]
    pool = styles or act
    return max(pool, key=lambda p: p.influence).key


def plan(blend: StyleBlend, lib: dict[str, Style]) -> Recipe:
    """Give each aspect of the piece to the style that should own it."""
    act = [p for p in blend.active() if p.key in lib]
    unknown = [p.key for p in blend.picks if p.key not in lib]
    primary = primary_of(blend, lib)
    order = sorted(
        ((p.key, p.influence) for p in act), key=lambda x: (x[0] != primary, -x[1], x[0])
    )
    plans: list[AspectPlan] = []
    for aspect in ASPECTS:
        scored = []
        for key, inf in order:
            s = lib[key]
            w = s.weight(aspect)
            if not w or aspect not in s.aspects:
                continue
            score = inf * w * (PRIMARY_BONUS if key == primary else 1.0)
            scored.append((score, key))
        if not scored:
            continue
        scored.sort(key=lambda x: (-x[0], x[1]))
        top_score, owner = scored[0]
        support = [
            (k, lib[k].aspects[aspect])
            for sc, k in scored[1:3]
            if sc >= 0.45 * top_score and dict(order)[k] >= 25
            # Two colour treatments never split one colour plan.
            and not (aspect == "color" and lib[k].chroma is not None
                     and lib[owner].chroma is not None)
        ]  # fmt: skip
        plans.append(AspectPlan(aspect, owner, lib[owner].aspects[aspect], support))
    return Recipe(primary, order, plans, conflicts(blend, lib), unknown)


def _palette_phrase(blend: StyleBlend) -> str:
    return ", ".join(blend.palette) if blend.palette else ""


def _color_phrase(a: AspectPlan, blend: StyleBlend) -> str:
    """The colour aspect with the person's own palette colours where the treatment uses them."""
    if not blend.palette:
        return a.phrase
    if a.owner == "custom_palette":
        return f"only these colours: {_palette_phrase(blend)}"
    if a.owner == "color_accents":
        return (
            f"monochrome, with {_palette_phrase(blend)} as the only accent colour where it matters"
        )
    return f"{a.phrase}, using {_palette_phrase(blend)}"


def recipe_lines(blend: StyleBlend, lib: dict[str, Style], words: bool = True) -> list[str]:
    """The blend as an art direction a reasoning stage can work with: who owns what.
    Without words in the piece (a pure mark), the lettering aspect is left out."""
    r = plan(blend, lib)
    if not r.order:
        return []
    names = dict(r.order)
    p = lib[r.primary]
    others = [k for k, _ in r.order if k != r.primary]
    lines = [
        f"Primary style: {p.name} ({names[r.primary]}%, {influence_word(names[r.primary])}): "
        f"{p.look}.",
    ]
    if others:
        lines.append(
            "Supporting influences: "
            + "; ".join(f"{lib[k].name} ({names[k]}%, {influence_word(names[k])})" for k in others)
            + "."
        )
    for a in r.aspects:
        if not words and a.aspect == "lettering":
            continue
        phrase = _color_phrase(a, blend) if a.aspect == "color" else a.phrase
        line = f"- {ASPECTS[a.aspect]}: {phrase} (from {lib[a.owner].name})"
        if a.support:
            line += "; seasoned with " + ", ".join(
                f"{ph} (from {lib[k].name})" for k, ph in a.support
            )
        lines.append(line + ".")
    if blend.palette and not any(a.aspect == "color" for a in r.aspects):
        lines.append(f"- Palette colours chosen: {_palette_phrase(blend)}.")
    tensions = [c for c in r.conflicts if c["severity"] == "tension"]
    for c in tensions[:3]:
        lines.append(f"- Resolve: {c['names'][0]} and {c['names'][1]}: {c['advice']}.")
    if blend.note.strip():
        lines.append(f"- In the person's words: {blend.note.strip()}")
    return lines


BLEND_RULE = (
    "Blend these into ONE coherent hand, as an illustrator who has mastered all of them would: "
    "each style shapes only the aspects it owns above, at its influence; never average them, "
    "never render them as separate patches, and never treat the names as keywords to append."
)


LOCKUP_RULE = (
    "Apparel layout and lettering are chosen: design the illustration and the words as ONE "
    "locked-up garment graphic, as a professional apparel designer would. The words sit on "
    "the layout's structure (ring, banner, headline band), share the illustration's line "
    "weight and texture, and the slogan's meaning fits the image; never a drawing with text "
    "placed near it. Keep it printable: solid shapes, no hairlines that vanish at print size."
)
LOCKUP_ORDER = ("composition", "lettering", "color", "texture", "line", "shading", "form", "mood")
LOCKUP_RENDER = " Image and lettering locked up as one printable garment graphic."
NO_WORDS_RULE = (
    "This piece carries no words: the apparel layout shapes the mark's silhouette and "
    "structure only; draw no lettering, banners of text or letter-like shapes."
)
NO_WORDS_RENDER = " No lettering in the image."


def has_lockup(blend: StyleBlend, lib: dict[str, Style]) -> bool:
    """Whether the blend asks for an apparel layout or a lettering style (ADR 0036)."""
    return any(
        p.key in lib and lib[p.key].category in ("layout", "lettering") for p in blend.active()
    )


def settings_block(blend: StyleBlend, lib: dict[str, Style], words: bool = True) -> str:
    """words=False for a text-free piece (a pure emblem, or art whose slogan is set
    separately): the lockup rule and the lettering aspect are left out (ADR 0036)."""
    lines = recipe_lines(blend, lib, words)
    if not lines:
        return ""
    rules = [BLEND_RULE]
    if has_lockup(blend, lib):
        rules.append(LOCKUP_RULE if words else NO_WORDS_RULE)
    return "\n".join(["VISUAL STYLE BLEND (the person's chosen styles):", *lines, *rules])


def render_text(
    blend: StyleBlend, lib: dict[str, Style], limit: int = 520, words: bool = True
) -> str:
    """The compact style rule added to the image instruction: owners per aspect."""
    r = plan(blend, lib)
    if not r.order:
        return ""
    names = dict(r.order)
    head = f"Visual style: {lib[r.primary].look}"
    if names[r.primary] < 75 and len(r.order) > 1:
        head += f" ({influence_word(names[r.primary])})"
    parts = []
    aspects = r.aspects
    if has_lockup(blend, lib):
        # A garment graphic lives on its layout, lettering and ink: those go first so the
        # length cap never drops them (ADR 0036).
        aspects = sorted(aspects, key=lambda a: LOCKUP_ORDER.index(a.aspect))
    for a in aspects:
        phrase = _color_phrase(a, blend) if a.aspect == "color" else a.phrase
        if a.owner == r.primary and a.aspect in ("mood",):
            continue
        if not words and a.aspect == "lettering":
            continue
        parts.append(f"{SHORT_ASPECT[a.aspect]}: {phrase}")
    text = head + "; " + "; ".join(parts) + ". One coherent style, not a collage."
    if blend.palette and not any(a.aspect == "color" for a in r.aspects):
        text = text[:-1] + f" Colours: {_palette_phrase(blend)}."
    tail = (LOCKUP_RENDER if words else NO_WORDS_RENDER) if has_lockup(blend, lib) else ""
    if len(text) + len(tail) > limit:
        cut = text[: limit - 1 - len(tail) - len(". One coherent style.")].rsplit(";", 1)[0]
        text = cut + ". One coherent style."
    return (text + tail)[:limit]


def critique_lines(blend: StyleBlend, lib: dict[str, Style], words: bool = True) -> list[str]:
    r = plan(blend, lib)
    if not r.order:
        return []
    names = dict(r.order)
    out = [
        "- Visual style blend to check: primary "
        + f"{lib[r.primary].name} ({names[r.primary]}%), "
        + ", ".join(f"{lib[k].name} ({v}%)" for k, v in r.order if k != r.primary)
    ]
    out[0] = out[0].rstrip(", ") + "."
    for a in r.aspects:
        if not words and a.aspect == "lettering":
            continue
        out.append(f"  - {ASPECTS[a.aspect]} should read as {a.phrase} ({lib[a.owner].name}).")
    out.append(
        "  - Does it read as one coherent style (not a collage of separate looks), with the "
        "primary style clearly leading?"
    )
    if has_lockup(blend, lib) and not words:
        out.append("  - Is it a pure mark with no lettering, built on the chosen layout?")
    elif has_lockup(blend, lib):
        out.append(
            "  - Are the illustration and the lettering one finished, printable garment "
            "graphic (words on the layout's structure, same line and texture, slogan fits the "
            "image), not a drawing with text placed near it?"
        )
    return out


def avoid_names(blend: StyleBlend, lib: dict[str, Style]) -> list[str]:
    """Excluded styles, as looks to avoid."""
    return [f"{lib[k].name.lower()} look" for k in blend.excluded() if k in lib]


def compile_style_guidance(
    blend: StyleBlend | dict[str, Any], lib: dict[str, Style]
) -> dict[str, Any]:
    """The single entry point (shared with Artwork DNA): everything a blend means."""
    b = parse_blend(blend)
    return {
        "settings": settings_block(b, lib),
        "render": render_text(b, lib),
        "critique": critique_lines(b, lib),
        "conflicts": conflicts(b, lib),
        "suggestions": suggestions(b, lib),
        "avoid": avoid_names(b, lib),
        "short": short_text(b, lib),
        "primary": primary_of(b, lib),
    }


def short_text(blend: StyleBlend, lib: dict[str, Style]) -> str:
    r = plan(blend, lib)
    if not r.order:
        return ""
    return " + ".join(f"{lib[k].name}{' ★' if k == r.primary else ''} {v}%" for k, v in r.order)


# ---- conflicts and suggestions --------------------------------------------------------------


def _pair_note(a: str, b: str) -> str | None:
    for x, y, why in PAIRS:
        if {x, y} == {a, b}:
            return why
    return None


def conflicts(blend: StyleBlend, lib: dict[str, Style]) -> list[dict[str, Any]]:
    """Clashes (cannot coexist) and tensions (work with care) in a selection."""
    act = [p for p in blend.active() if p.key in lib]
    out: list[dict[str, Any]] = []
    colors = [p for p in act if lib[p.key].category == "color" and lib[p.key].chroma is not None]
    for i, a in enumerate(colors):
        for b in colors[i + 1 :]:
            ca, cb = lib[a.key].chroma or 0, lib[b.key].chroma or 0
            if abs(ca - cb) >= 2:
                out.append({
                    "keys": [a.key, b.key], "names": [lib[a.key].name, lib[b.key].name],
                    "severity": "clash",
                    "advice": "these colour treatments cannot both apply; keep one (the "
                    "stronger one leads until you choose)",
                })  # fmt: skip
            else:
                out.append({
                    "keys": [a.key, b.key], "names": [lib[a.key].name, lib[b.key].name],
                    "severity": "overlap",
                    "advice": "both set the colour; the stronger one leads, the other is ignored",
                })  # fmt: skip
    accents = [p for p in act if p.key == "color_accents"]
    if accents and any((lib[p.key].chroma or 0) >= 3 for p in colors):
        out.append({
            "keys": ["color_accents", next(p.key for p in colors if (lib[p.key].chroma or 0) >= 3)],
            "names": ["Selective color accents",
                      next(lib[p.key].name for p in colors if (lib[p.key].chroma or 0) >= 3)],
            "severity": "clash",
            "advice": "an accent colour needs a monochrome base; full colour leaves nothing "
            "to accent",
        })  # fmt: skip
    keys = [p.key for p in act]
    for i, ka in enumerate(keys):
        for kb in keys[i + 1 :]:
            if _pair_note(ka, kb):
                continue
            ta, tb = set(lib[ka].tags), set(lib[kb].tags)
            for x, y, advice in TENSIONS:
                if (x in ta and y in tb and y not in ta) or (y in ta and x in tb and x not in ta):
                    out.append({
                        "keys": [ka, kb], "names": [lib[ka].name, lib[kb].name],
                        "severity": "tension", "advice": advice,
                    })  # fmt: skip
                    break
    # Monochrome mediums or tattoo styles with a full-colour treatment.
    full = [p.key for p in colors if (lib[p.key].chroma or 0) >= 3]
    if full:
        for k in keys:
            if "monochrome" in lib[k].tags and lib[k].category in ("medium", "tattoo"):
                out.append({
                    "keys": [k, full[0]], "names": [lib[k].name, lib[full[0]].name],
                    "severity": "tension",
                    "advice": f"{lib[k].name} is a monochrome technique; colour works only as "
                    "a wash or tint over it",
                })  # fmt: skip
    return out


def compatible_with(key: str, lib: dict[str, Style], others: list[str]) -> bool:
    # Built without validation: a trial may hold one more pick than a saved blend may.
    trial = StyleBlend.model_construct(picks=[StylePick(key=k) for k in [*others, key]])
    return not any(
        key in c["keys"] and c["severity"] in ("clash", "tension") for c in conflicts(trial, lib)
    )


def suggestions(blend: StyleBlend, lib: dict[str, Style], limit: int = 6) -> list[dict[str, Any]]:
    """Styles that pair well with the current selection, and swaps for conflicting picks."""
    act = [p.key for p in blend.active() if p.key in lib]
    out: list[dict[str, Any]] = []  # fixes for conflicts
    pairs: list[dict[str, Any]] = []
    # Every pick, avoided ones too: an avoided style is never offered back as an addition
    # or a swap (clicking it would do nothing, or only remove the other style).
    seen = {p.key for p in blend.picks}
    room = len(blend.picks) < MAX_PICKS  # a full blend gets swaps, never additions
    for x, y, why in PAIRS if room else ():
        for have, other in ((x, y), (y, x)):
            if (
                have in act
                and other not in seen
                and other in lib
                and compatible_with(other, lib, act)
            ):
                pairs.append({"key": other, "name": lib[other].name, "why": why, "with": have,
                              "kind": "pairs_well"})  # fmt: skip
                seen.add(other)
    removed: set[str] = set()
    for c in conflicts(blend, lib):
        if c["severity"] not in ("clash", "tension"):
            continue
        weaker = min(
            c["keys"],
            key=lambda k: (
                next((p.influence for p in blend.picks if p.key == k), 0)
                + (1000 if k == primary_of(blend, lib) else 0)
            ),
        )
        rest = [k for k in act if k != weaker]
        cat = lib[weaker].category
        fits = [
            s for s in lib.values()
            if s.category == cat and s.key not in seen and s.key != weaker
            and compatible_with(s.key, lib, rest)
        ]  # fmt: skip
        # A swap must leave no conflict of its own with the rest of the blend.
        inf = next((p.influence for p in blend.picks if p.key == weaker), 50)

        def clean(cand: Style, weaker: str = weaker, inf: int = inf) -> bool:
            trial = blend.model_copy(update={"picks": [
                p for p in blend.picks if p.key != weaker
            ] + [StylePick(key=cand.key, influence=inf)]})  # fmt: skip
            return not any(cand.key in c["keys"] for c in conflicts(trial, lib))

        fits = [s for s in fits if clean(s)]
        # Prefer a style that shares the conflicting one's feel; else the first that fits.
        best = max(fits, key=lambda s: len(set(s.tags) & set(lib[weaker].tags)), default=None)
        if best is not None:
            same = set(best.tags) & set(lib[weaker].tags)
            why = (f"keeps the feel of {lib[weaker].name} without the conflict" if same
                   else f"works with the rest, where {lib[weaker].name} conflicts")  # fmt: skip
            out.append({"key": best.key, "name": best.name, "kind": "swap", "replaces": weaker,
                        "why": why})  # fmt: skip
            seen.add(best.key)
        elif weaker not in removed:
            why = "nothing in its place fits; the blend works without it"
            out.append({"key": weaker, "name": lib[weaker].name, "kind": "remove",
                        "replaces": weaker, "why": why})  # fmt: skip
            removed.add(weaker)
    # Fixes first: with a large library the pairings alone can fill the list.
    return [*out, *pairs][:limit]


# ---- Surprise me and AI recommend -----------------------------------------------------------


def _pick(rng: random.Random, pool: list[Style]) -> Style | None:
    return rng.choice(pool) if pool else None


def surprise(blend: StyleBlend, lib: dict[str, Style], seed: int | None = None) -> StyleBlend:
    """A random compatible combination that keeps locked styles: one primary artistic
    style, a medium, and sometimes a tattoo style, a texture and a colour treatment."""
    rng = random.Random(seed)  # noqa: S311 - not security
    locked = [p for p in blend.picks if p.locked and p.key in lib]
    keys = [p.key for p in locked]
    plan_cats = ["style", "medium"]
    if rng.random() < 0.45:
        plan_cats.append("tattoo")
    if rng.random() < 0.6:
        plan_cats.append("texture")
    plan_cats.append("color")
    picks = list(locked)
    for cat in plan_cats:
        if len(picks) >= MAX_PICKS:
            break  # a full blend of locked styles stays as it is
        if any(lib[k].category == cat for k in keys):
            continue
        pool = [s for s in lib.values() if s.category == cat and s.key not in keys
                and compatible_with(s.key, lib, keys)]  # fmt: skip
        # Prefer styles that pair well with what is chosen.
        paired = [s for s in pool if any(_pair_note(s.key, k) for k in keys)]
        s = _pick(rng, paired if paired and rng.random() < 0.7 else pool)
        if s is None:
            continue
        keys.append(s.key)
        influence = {"style": 80, "medium": 60, "tattoo": 45, "texture": 35, "color": 70}[cat]
        picks.append(StylePick(key=s.key, influence=influence))
    primary = (
        blend.primary
        if blend.primary in keys and any(p.key == blend.primary and p.locked for p in locked)
        else next((p.key for p in picks if lib[p.key].category == "style"), keys[0] if keys else "")
    )
    return StyleBlend(picks=picks, primary=primary, palette=blend.palette, note=blend.note)


# Words in a direction that point at styles (AI recommend's signals).
SIGNALS: dict[str, tuple[str, ...]] = {
    "anime": ("seinen", "manga", "ink_drawing"),
    "manga": ("manga", "seinen", "screen_print"),
    "gym": ("industrial", "blackwork", "distressed"),
    "lifting": ("industrial", "blackwork", "distressed"),
    "streetwear": ("street_art", "screen_print", "distressed"),
    "gothic": ("gothic", "engraving", "blackwork"),
    "dark": ("dark_fantasy", "blackwork", "black_grey"),
    "fantasy": ("dark_fantasy", "etching"),
    "knight": ("dark_fantasy", "medieval", "engraving"),
    "myth": ("mythological", "engraving"),
    "church": ("medieval", "engraving", "single_ink"),
    "faith": ("classical", "engraving", "single_ink"),
    "scripture": ("classical", "engraving", "single_ink"),
    "luxury": ("luxury", "metallic", "fine_line"),
    "premium": ("luxury", "fine_line"),
    "vintage": ("vintage", "screen_print", "faded"),
    "retro": ("retro", "screen_print"),
    "tattoo": ("tattoo_style", "blackwork", "fine_line_tattoo"),
    "japanese": ("japanese_traditional", "irezumi", "woodcut"),
    "cyber": ("cyberpunk", "neon", "chrome"),
    "tech": ("technical_illustration", "blueprint"),
    "engrav": ("engraving", "single_ink"),
    "laser": ("engraving", "pure_bw", "fine_line"),
    "minimal": ("minimalism", "fine_line", "single_ink"),
    "kids": ("comic_book", "full_color"),
    "hat": ("minimalism", "single_ink"),
    "tactical": ("tactical", "military_stencil", "badge_crest"),
    "military": ("tactical", "military_stencil", "woodcut"),
    "warrior": ("tactical", "engraving", "circular_emblem"),
    "warfare": ("tactical", "religious_iconography", "blackwork"),
    "spiritual": ("religious_iconography", "engraving", "blackletter"),
    "christ": ("religious_iconography", "engraving", "blackletter"),
    "cross": ("religious_iconography", "woodcut"),
    "discipline": ("strength_culture", "bold_uppercase", "pure_bw"),
    "strength": ("strength_culture", "engraving", "bold_uppercase"),
    "powerlift": ("strength_culture", "woodcut", "distressed"),
    "brotherhood": ("badge_crest", "tactical", "bold_uppercase"),
    "emblem": ("circular_emblem", "arched_type", "blackwork"),
    "badge": ("badge_crest", "arched_type"),
    "back print": ("back_statement", "bold_uppercase", "distressed"),
    "flash": ("tattoo_flash", "blackwork"),
}
# Words that name a look outright weigh more than words about the audience.
STRONG_WORDS = {"anime": 4, "manga": 4, "gothic": 4, "tattoo": 4, "japanese": 4, "cyber": 4,
                "luxury": 4, "vintage": 4, "retro": 4, "engrav": 4, "tactical": 4,
                "military": 4, "emblem": 4, "flash": 4}  # fmt: skip
CONTROL_SIGNALS: dict[tuple[str, str], tuple[str, ...]] = {
    ("maturity", "mature"): ("semi_realism", "black_grey"),
    ("maturity", "playful"): ("comic_book", "full_color"),
    ("detail", "intricate"): ("engraving", "crosshatching"),
    ("detail", "minimal"): ("minimalism", "fine_line"),
    ("intensity", "extreme"): ("blackwork", "high_contrast"),
    ("intensity", "subtle"): ("fine_line", "muted"),
    ("anime_influence", "full_manga"): ("manga", "screen_print"),
    ("anime_influence", "recognizable"): ("seinen",),
    ("interpretation", "abstract"): ("abstract", "fragmented"),
}
GARMENT_SIGNALS: dict[str, tuple[str, ...]] = {
    "dark": ("high_contrast", "limited_palette"),
    "hat": ("single_ink", "minimalism"),
    "laser": ("engraving", "pure_bw"),
}


def recommend(
    lib: dict[str, Style],
    *,
    text: str = "",
    controls: dict[str, Any] | None = None,
    garments: list[str] | None = None,
    placement: str = "",
    locked: list[StylePick] | None = None,
    liked: list[str] | None = None,
    palette: list[str] | None = None,
) -> tuple[StyleBlend, list[str]]:
    """A recommended blend for the current design, audience, garment and direction, with
    the reasons. A rule-based recommender: it reads the words and settings, the person's
    favourites and locked styles; it does not call a model."""
    score: dict[str, float] = {}
    why: dict[str, str] = {}
    low = text.lower()
    for word, keys in SIGNALS.items():
        if word in low:
            for i, k in enumerate(keys):
                if k in lib:
                    score[k] = score.get(k, 0) + STRONG_WORDS.get(word, 3) - i * 0.5
                    why.setdefault(k, f"the brief mentions “{word}”")
    for (ck, cv), keys in CONTROL_SIGNALS.items():
        if (controls or {}).get(ck) == cv:
            for k in keys:
                score[k] = score.get(k, 0) + 2
                why.setdefault(k, f"your {ck.replace('_', ' ')} setting is {cv.replace('_', ' ')}")
    gs = garments or []
    if any(g != "hat" for g in gs) and placement and placement != "artwork_only":
        for k in GARMENT_SIGNALS["dark"]:
            score[k] = score.get(k, 0) + 1.5
            why.setdefault(k, "it prints cleanly on dark garments")
    if gs == ["hat"]:
        for k in GARMENT_SIGNALS["hat"]:
            score[k] = score.get(k, 0) + 2
            why.setdefault(k, "hats need few shapes and one ink")
    for k in liked or []:
        if k in lib:
            score[k] = score.get(k, 0) + 1.2
            why.setdefault(k, "one of your favourites")
    keep = [p for p in locked or [] if p.key in lib]
    chosen = [p.key for p in keep]
    picks = list(keep)
    reasons = [f"{lib[p.key].name}: you locked it" for p in keep]
    for cat, inf in (
        ("style", 80),
        ("medium", 60),
        ("tattoo", 40),
        ("texture", 35),
        ("color", 70),
        ("layout", 60),
        ("lettering", 55),
    ):
        if any(lib[k].category == cat for k in chosen):
            continue
        ranked = sorted(
            (s for s in lib.values() if s.category == cat and score.get(s.key, 0) > 0),
            key=lambda s: (-score[s.key], s.key),
        )
        for s in ranked:
            if compatible_with(s.key, lib, chosen):
                chosen.append(s.key)
                picks.append(StylePick(key=s.key, influence=inf))
                reasons.append(f"{s.name}: {why.get(s.key, 'fits the brief')}")
                break
    # A second artistic style the brief clearly asks for supports the first (blend, not pick).
    styles_now = [k for k in chosen if lib[k].category == "style"]
    looks = [p for p in picks if lib[p.key].category not in ("layout", "lettering")]
    if styles_now and len(looks) < 6:
        top = max(score.get(k, 0) for k in styles_now)
        extra = sorted(
            (s for s in lib.values() if s.category == "style" and s.key not in chosen
             and score.get(s.key, 0) >= max(0.6 * top, 2.5)),
            key=lambda s: (-score[s.key], s.key),
        )  # fmt: skip
        for s in extra:
            if compatible_with(s.key, lib, chosen):
                chosen.append(s.key)
                picks.append(StylePick(key=s.key, influence=40))
                reasons.append(f"{s.name} (supporting): {why.get(s.key, 'fits the brief')}")
                break
    if not any(lib[k].category == "style" for k in chosen):
        fallback = "semi_realism" if "semi_realism" in lib else next(iter(lib))
        if compatible_with(fallback, lib, chosen):
            chosen.append(fallback)
            picks.append(StylePick(key=fallback, influence=70))
            reasons.append(f"{lib[fallback].name}: a versatile base when the brief names no style")
    primary = next((p.key for p in picks if lib[p.key].category == "style"), chosen[0])
    # At most six suggestions (eight when the brief asks for an apparel layout and
    # lettering), but every locked style stays.
    # The person's colours stay, so a locked colour treatment keeps its configuration.
    room = 6 + sum(1 for p in picks if lib[p.key].category in ("layout", "lettering"))
    # Never past the blend's limit; locked picks come first, so they are the ones kept.
    picks = picks[: min(MAX_PICKS, max(room, len(keep)))]
    if primary not in {p.key for p in picks}:
        primary = next((p.key for p in picks if lib[p.key].category == "style"), picks[0].key)
    out = StyleBlend(picks=picks, primary=primary, palette=palette or [])
    return out, reasons


# ---- custom styles from words ---------------------------------------------------------------

CATEGORY_WORDS: dict[str, tuple[str, ...]] = {
    # Checked first: "stencil lettering" is lettering and "back print layout" a layout.
    "lettering": ("lettering", "typeface", "font", "letters", "typography", "blackletter"),
    "layout": ("layout", "emblem", "badge", "crest", "seal", "composition"),
    "medium": ("pencil", "ink", "paint", "watercolor", "watercolour", "charcoal", "print",
               "marker", "pastel", "gouache", "pen", "spray", "linocut", "collage"),
    "tattoo": ("tattoo", "flash"),
    "texture": ("texture", "grain", "worn", "rust", "metal", "foil", "surface", "paper",
                "distress", "crack"),
    "color": ("colour", "color", "palette", "tone", "hue", "monochrome"),
}  # fmt: skip


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return ("custom_" + s)[:60] or "custom_style"


def style_from_words(name: str, words: str, lib: dict[str, Style]) -> dict[str, Any]:
    """A custom style from the person's own description: its category, what it shapes and
    which library styles it is closest to (for conflicts and swatches). No model call."""
    text = f"{name} {words}".lower()
    category = "style"
    for cat, ws in CATEGORY_WORDS.items():
        if any(w in text for w in ws):
            category = cat
            break
    near = [
        s for s in lib.values()
        if not s.custom and (s.name.lower() in text or s.key.replace("_", " ") in text)
    ]  # fmt: skip
    tags: list[str] = sorted({t for s in near for t in s.tags})
    look = " ".join(words.split())[:300] or name
    main = {
        "style": "mood", "medium": "shading", "tattoo": "line", "texture": "texture",
        "color": "color", "layout": "composition", "lettering": "lettering",
    }[category]  # fmt: skip
    aspects: dict[str, str] = {main: look}
    for s in near[:3]:
        for a, ph in s.aspects.items():
            aspects.setdefault(a, ph)
    swatch = near[0].swatch if near else ("figure", (INK, GOLD))
    return {
        "key": slug(name), "name": " ".join(name.split())[:60], "category": category,
        "description": look[:200], "look": look, "aspects": aspects, "tags": tags,
        "swatch": {"pattern": swatch[0], "colors": list(swatch[1])},
        "near": [s.key for s in near[:5]],
    }  # fmt: skip


# ---- transformations of existing artwork ----------------------------------------------------

QUICK_TRANSFORMS: dict[str, tuple[str, str, list[tuple[str, int]]]] = {
    # key -> (label, extra words, picks)
    "pencil_sketch": ("Convert to pencil sketch", "loose pencil sketch on paper",
                      [("rough_sketch", 80), ("graphite", 60), ("grayscale", 70)]),
    "tattoo": ("Convert to tattoo artwork", "tattoo flash ready for skin",
               [("tattoo_style", 80), ("blackwork", 60), ("black_grey", 60)]),
    "realistic": ("Convert to realistic illustration", "realistic illustration",
                  [("realism", 85), ("digital_painting", 55)]),
    "engraved": ("Convert to engraved artwork", "engraved line artwork",
                 [("engraving", 85), ("single_ink", 70)]),
    "black_white": ("Convert to black and white", "black and white only",
                    [("pure_bw", 90), ("high_contrast", 50)]),
    "distressed": ("Apply distressed print effects", "distressed print",
                   [("distressed", 80), ("screen_print", 45)]),
}  # fmt: skip


def quick_blend(key: str) -> StyleBlend:
    _, _, picks = QUICK_TRANSFORMS[key]
    return StyleBlend(picks=[StylePick(key=k, influence=v) for k, v in picks], primary=picks[0][0])


PRESERVE = (
    "Preserve the subject, composition, proportions, pose and placement as closely as "
    "possible: same elements in the same positions and sizes, same silhouette and framing. "
    "Change only the artistic treatment (line, shading, surface and colour) to the style "
    "below."
)


def restyle_instruction(blend: StyleBlend, lib: dict[str, Style], *, area: bool = False) -> str:
    """What a Studio restyle asks of the image model."""
    lines = recipe_lines(blend, lib)
    if not lines:
        raise ValueError("choose at least one style to apply")
    where = (
        "Re-render only the highlighted element in this treatment; keep its shape, size and "
        "position"
        if area
        else PRESERVE
    )
    avoid = avoid_names(blend, lib)
    # The avoided looks and the chosen colours come first, so the length cap never cuts them.
    stay_away = f" Stay away from: {', '.join(avoid)}." if avoid else ""
    colours = f" Colours: only {_palette_phrase(blend)}." if blend.palette else ""
    head = f"{where}{stay_away}{colours} New treatment: "
    return head + _fit(lines, RESTYLE_MAX - len(head))


RESTYLE_MAX = 1200


def _fit(lines: list[str], room: int) -> str:
    """The recipe in at most `room` characters, cut by aspect rather than mid-sentence:
    the primary style and each aspect's owner first, the supporting detail only if it fits."""
    full = [x.lstrip("- ") for x in lines]
    text = " ".join(full)
    if len(text) <= room:
        return text
    # Drop the "seasoned with" detail and the supporting list, then later lines, until it fits.
    lean = [x.split("; seasoned with ")[0].rstrip(".") + "." for x in full]
    lean = [x for x in lean if not x.startswith("Supporting influences")]
    kept: list[str] = []
    for x in lean:
        if len(" ".join([*kept, x])) > room:
            continue
        kept.append(x)
    return " ".join(kept)[:room]
