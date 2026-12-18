"""Generation runs: one configuration model for the Generation Control Center, presets,
projects and autonomous expansion (ADR 0020).

A run is recorded before it starts, with the exact configuration asked for and the
resolved constraints (areas, exclusions from every scope, conflicts, the plan, the
references). The engine (`run_engine`) then executes the plan through the existing
workflows, so every call still goes through durable dispatch: controls, emergency stop,
usage gates and mode caps apply to every new workflow exactly as to the old ones.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from idea_factory.generation import equipment_gen as eg
from idea_factory.generation.constraints import Effective, Rule, exclusion_direction, resolve
from idea_factory.generation.creative.art_direction import ArtDirection
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge import taxonomy as taxo
from idea_factory.knowledge.taxonomy import Taxonomy

OutputType = Literal[
    "ideas", "artwork", "product_concepts", "product_mockups", "apparel", "headwear",
    "fan_art", "anime", "characters", "universes", "brands", "brand_identities",
    "collections", "business_opportunities", "mixed", "graphic_design", "merch_design",
    "customization", "inventions",
]  # fmt: skip
ExplorationMode = Literal[
    "unrestricted", "focused", "hybrid", "cross_domain", "project", "similarity", "experimental"
]
SLUG = r"^[a-z0-9][a-z0-9_]{0,79}$"
KNOWLEDGE_KEY = r"[a-z][a-z0-9_]{1,60}"  # art_knowledge.KEY_RE

OUTPUT_LABELS: dict[str, str] = {
    "ideas": "Text-based ideas",
    "artwork": "Standalone artwork",
    "product_concepts": "Merchandise product concepts",
    "product_mockups": "Product mockups",
    "apparel": "Apparel designs",
    "headwear": "Headwear designs",
    "fan_art": "Fan art",
    "anime": "Anime artwork",
    "characters": "Original characters",
    "universes": "Fictional universes",
    "brands": "Brand concepts",
    "brand_identities": "Visual brand identities",
    "collections": "Product collections",
    "business_opportunities": "Business opportunities",
    "mixed": "Mixed generation",
    "graphic_design": "Graphic design (marks, emblems, lettering)",
    "merch_design": "Merchandise designs",
    "customization": "Product customization",
    "inventions": "Physical product inventions",
}
# What each output type is made by: (executor, creative mode for caps, strategy or art mode)
EXECUTORS: dict[str, tuple[str, str, str]] = {
    "ideas": ("ideas", "ideas", "rotate"),
    "product_concepts": ("ideas", "ideas", "design_product"),
    "customization": ("ideas", "ideas", "gift_product"),
    "inventions": ("ideas", "ideas", "innovative_product"),
    "graphic_design": ("art", "graphic_design", "graphic_design"),
    "merch_design": ("art", "merch_design", "merch_design"),
    "business_opportunities": ("ideas", "ideas", "new_opportunity"),
    "brands": ("ideas", "ideas", "brand_concept"),
    "product_mockups": ("mockups", "ideas", "signature_product"),
    "artwork": ("art", "open_exploration", "open_exploration"),
    "apparel": ("art", "apparel_graphic", "apparel_graphic"),
    "headwear": ("art", "apparel_graphic", "apparel_graphic"),
    "fan_art": ("art", "fan_art", "fan_art"),
    "anime": ("art", "original_anime", "original_anime"),
    "characters": ("art", "character_design", "character_design"),
    "collections": ("collection", "apparel_graphic", "apparel_graphic"),
    "brand_identities": ("brand", "brand", "brand"),
    "universes": ("universe", "universe", "universe"),
}
IMAGE_EXECUTORS = {"art", "collection", "brand", "universe", "mockups"}
# Included areas that point standalone artwork at an existing art mode.
AREA_ART_MODE = {
    "fine_art": "fine_art", "realism": "fine_art", "photorealism": "fine_art",
    "landscapes": "nature", "nature": "nature", "abstract": "abstract_surreal",
    "surrealism": "abstract_surreal", "gothic": "speculative", "dark_fantasy": "speculative",
    "horror": "speculative", "mythology": "speculative", "christian_art": "faith",
    "automotive": "machines", "military_inspired": "machines", "tattoo_art": "tattoo_graphic",
    "typography": "typography", "patterns_textures": "pattern_texture",
    "original_anime": "original_anime", "anime_fan_art": "fan_art", "manga": "original_anime",
    "video_game_fan_art": "fan_art", "comic_fan_art": "fan_art", "movie_fan_art": "fan_art",
    "tv_fan_art": "fan_art", "character_design": "character_design",
    "gym_apparel": "gym_apparel", "graphic_tees": "apparel_graphic",
    "streetwear": "apparel_graphic", "japanese_art": "fine_art",
}  # fmt: skip


class AreaPick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: str = Field(pattern=SLUG)
    state: Literal["include", "exclude"]
    strength: Literal["strict", "soft"] = "strict"
    weight: float = Field(default=1.0, gt=0, le=10)
    exception: bool = False


class KeywordPick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keyword: str = Field(min_length=2, max_length=80)
    state: Literal["include", "exclude"] = "exclude"
    strength: Literal["strict", "soft"] = "strict"


class ItemRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["artwork", "idea"]
    id: UUID


class BrandOptions(BaseModel):
    """How a brand is developed from existing work (Develop into a brand)."""

    model_config = ConfigDict(extra="forbid")

    name_mode: Literal["source", "alternatives", "either"] = "either"
    identity: Literal["preserve", "explore"] = "preserve"
    artwork_role: Literal["signature", "inspiration"] = "signature"
    concepts: int = Field(default=1, ge=1, le=3)  # competing brand concepts
    follow_up_art: int = Field(default=2, ge=0, le=6)
    follow_up_collection: int = Field(default=3, ge=0, le=6)
    follow_up_ideas: int = Field(default=4, ge=0, le=12)


class KnowledgePicks(BaseModel):
    """Advanced art direction (ADR 0032): art-knowledge entries the run builds on (pin)
    or keeps out (avoid). Unknown keys are dropped when the run starts."""

    model_config = ConfigDict(extra="forbid")

    pin: list[str] = Field(default_factory=list, max_length=8)
    avoid: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("pin", "avoid")
    @classmethod
    def _keys(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(k.strip() for k in v if re.fullmatch(KNOWLEDGE_KEY, k.strip())))


class GenerationConfig(BaseModel):
    """Everything a run can be told. Only `output_types` and `quantity` matter by default."""

    model_config = ConfigDict(extra="forbid")

    output_types: list[OutputType] = Field(default=["ideas"], min_length=1, max_length=8)
    exploration: ExplorationMode = "unrestricted"
    areas: list[AreaPick] = Field(default_factory=list, max_length=80)
    keywords: list[KeywordPick] = Field(default_factory=list, max_length=40)
    distribution: Literal["independent", "combine"] = "independent"
    quantity: int = Field(default=6, ge=1, le=40)
    direction: str = Field(default="", max_length=1500)
    creative_freedom: int = Field(default=3, ge=1, le=5)
    originality: int = Field(default=3, ge=1, le=5)
    similarity: int = Field(default=2, ge=1, le=5)
    styles: list[str] = Field(default_factory=list, max_length=8)
    subjects: list[str] = Field(default_factory=list, max_length=8)
    mood: str = Field(default="", max_length=80)
    palette: list[str] = Field(default_factory=list, max_length=8)
    aspect: Literal["auto", "square", "portrait", "landscape"] = "auto"
    project_id: UUID | None = None
    reference_member_ids: list[UUID] = Field(default_factory=list, max_length=40)
    use_project_profile: bool = True
    similar_to: list[ItemRef] = Field(default_factory=list, max_length=12)
    novelty: Literal["new_concept", "variation", "combination"] = "new_concept"
    reasoning_model: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9.\-]{1,40}$")
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    max_regenerations: int = Field(default=1, ge=0, le=3)
    visual_check: Literal["auto", "on", "off"] = "auto"
    auto_categorize: bool = True
    project_assignment: Literal["project_default", "auto", "review", "none"] = "project_default"
    max_external_calls: int = Field(default=40, ge=1, le=200)
    mode_name: str | None = Field(default=None, pattern=SLUG)  # operating-mode rule scope
    brand_id: UUID | None = None  # business/brand rule scope
    collection_name: str = Field(default="", max_length=80)
    source: ItemRef | None = None  # the artwork or idea a concept action starts from
    brand_options: BrandOptions | None = None
    add_to_brand: bool = False  # tie outputs to brand_id (brand workspace generation)
    equipment: eg.EquipmentSelection | None = None  # Equipment Selection (ADR 0021)
    # How much creative development happens around each image (ADR 0030).
    quality_mode: Literal[
        "quick", "balanced", "high_quality", "deep_exploration", "brand_consistent"
    ] = "balanced"
    direct_image: bool = False  # skip the concept stage: straight to images
    # Creative DNA: steer concepts with the requester's (and the brand's or project's) taste;
    # a third of the concepts stay free of it.
    use_taste: bool = True
    # The saved creative direction this run was composed from (ADR 0031); the direction's
    # brief itself is already in `direction`, `styles`, `areas`, ...
    direction_id: UUID | None = None
    # Advanced art direction: knowledge entries to build on or keep out (ADR 0032).
    art_knowledge: KnowledgePicks | None = None
    # Art direction settings (ADR 0033): interpretation, maturity, intensity, detail, gym
    # imagery, anime influence, audience/subject/meaning, looks to avoid, reference
    # guidance and the garment it is designed for.
    art_direction: ArtDirection | None = None
    # Creative interpretation (ADR 0039): show a board of concepts first and draw nothing
    # until the person chooses; or draw concepts already chosen on a board.
    concept_board: bool = False
    chosen_concepts: list[UUID] = Field(default_factory=list, max_length=6)

    def art_quality(self) -> str:
        return "quick" if self.direct_image else self.quality_mode

    @field_validator("output_types")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _board(self) -> GenerationConfig:
        if self.concept_board and self.art_quality() == "quick":
            raise ValueError("a concept board needs a quality mode with concepts (not quick)")
        if self.chosen_concepts and len(set(self.chosen_concepts)) != len(self.chosen_concepts):
            raise ValueError("each chosen concept may appear once")
        return self

    @field_validator("styles", "subjects", "palette")
    @classmethod
    def _short(cls, v: list[str]) -> list[str]:
        return [s.strip()[:60] for s in v if s.strip()]

    @model_validator(mode="after")
    def _consistent(self) -> GenerationConfig:
        includes = [a for a in self.areas if a.state == "include"]
        slugs = [a.area for a in self.areas]
        if len(set(slugs)) != len(slugs):
            raise ValueError("each area may appear once (include or exclude)")
        if self.equipment is not None:
            dup = {p.ref for p in self.equipment.picks if p.kind in ("category", "type")} & set(
                slugs
            )
            if dup:
                raise ValueError("an equipment area is picked twice: " + ", ".join(sorted(dup)))
        equipment_includes = self.equipment is not None and any(
            p.state == "include" for p in self.equipment.picks
        )
        if (
            self.exploration == "focused"
            and not includes
            and not equipment_includes
            and not any(k.state == "include" for k in self.keywords)
        ):
            raise ValueError("focused exploration needs at least one included area")
        if self.exploration == "cross_domain" and len(includes) < 2:
            raise ValueError("cross-domain exploration needs at least two included areas")
        if self.exploration == "project" and self.project_id is None:
            raise ValueError("project-based exploration needs a project")
        if self.exploration == "similarity" and not (
            self.similar_to or self.reference_member_ids or self.source
        ):
            raise ValueError("similarity exploration needs artwork or ideas to be similar to")
        if self.novelty in ("variation", "combination") and not (
            self.similar_to or self.reference_member_ids or self.project_id or self.source
        ):
            raise ValueError(f"{self.novelty} needs source artwork")
        return self

    def expanded_types(self) -> list[str]:
        out: list[str] = []
        for t in self.output_types:
            out.extend(["ideas", "artwork", "apparel"] if t == "mixed" else [t])
        return list(dict.fromkeys(out))


def config_rules(cfg: GenerationConfig, scope: str) -> list[Rule]:
    rules = [
        Rule(
            scope=scope,
            effect=a.state,
            area=a.area,
            strength=a.strength,
            exception=a.exception and a.state == "include",
            weight=a.weight,
        )
        for a in cfg.areas
    ]
    rules += [
        Rule(scope=scope, effect=k.state, keyword=k.keyword.strip(), strength=k.strength)
        for k in cfg.keywords
    ]
    rules += eg.area_rules(cfg.equipment, scope)
    return rules


def stored_rules(
    conn: psycopg.Connection,
    business: UUID,
    *,
    project_id: UUID | None = None,
    mode_names: list[str] | None = None,
    brand_id: UUID | None = None,
) -> list[Rule]:
    """Active persistent rules for the scopes that apply to a run."""
    rows = conn.execute(
        """SELECT r.id, r.scope, r.scope_ref, r.effect, a.slug, r.keyword, r.strength,
                  r.exception, r.weight
           FROM area_rule r LEFT JOIN creative_area a ON a.id = r.area_id
           WHERE r.business_id = %s
             AND (r.state = 'active' OR (r.suspended_until IS NOT NULL
                                         AND r.suspended_until <= now()))
             AND (r.scope = 'global'
                  OR (r.scope = 'project' AND r.scope_ref = %s)
                  OR (r.scope = 'mode' AND r.scope_ref = ANY(%s))
                  OR (r.scope = 'brand' AND r.scope_ref = %s))
           ORDER BY r.created_at""",
        (business, str(project_id or ""), mode_names or [], str(brand_id or "")),
    ).fetchall()
    return [
        Rule(
            scope=r[1],
            scope_ref=r[2],
            effect=r[3],
            area=r[4],
            keyword=r[5],
            strength=r[6],
            exception=r[7],
            weight=float(r[8]),
            id=str(r[0]),
        )
        for r in rows
    ]


def modes_for(cfg: GenerationConfig) -> list[str]:
    """Creative modes (operating-mode rule scopes and caps) a configuration uses."""
    names = {EXECUTORS[t][1] for t in cfg.expanded_types()}
    if cfg.brand_options is not None:
        # Developing a brand also makes follow-up art, a collection and product ideas.
        o = cfg.brand_options
        for t, n in (
            ("artwork", o.follow_up_art),
            ("collections", o.follow_up_collection),
            ("product_concepts", o.follow_up_ideas),
        ):
            if n:
                names.add(EXECUTORS[t][1])
    if cfg.mode_name:
        names.add(cfg.mode_name)
    return sorted(names)


@dataclass
class Slice:
    output_type: str
    count: int
    areas: list[str] = field(default_factory=list)  # included area slugs it focuses on
    combine: bool = False
    discovery: bool = False  # hybrid: room for related autonomous discovery
    no: int = -1  # position in the run's full plan; outputs record it so a restart resumes
    equipment: list[str] = field(default_factory=list)  # equipment unit keys it designs for


def _split(total: int, weights: dict[str, float]) -> dict[str, int]:
    """Largest-remainder split of `total` by weight (every key may get 0)."""
    s = sum(weights.values()) or 1.0
    raw = {k: total * w / s for k, w in weights.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: total - sum(out.values())]:
        out[k] += 1
    return out


def plan(cfg: GenerationConfig, eff: Effective) -> list[Slice]:
    types = cfg.expanded_types()
    per_type = _split(cfg.quantity, dict.fromkeys(types, 1.0))
    included = (
        {slug: float(v["weight"]) for slug, v in eff.included.items()}
        if cfg.exploration not in ("unrestricted",)
        else {}
    )
    slices: list[Slice] = []
    for t in types:
        n = per_type[t]
        if n <= 0:
            continue
        if not included or cfg.exploration in ("project", "similarity"):
            slices.append(Slice(t, n, sorted(included), combine=bool(included)))
            continue
        combine = cfg.distribution == "combine" or cfg.exploration == "cross_domain"
        if combine:
            slices.append(Slice(t, n, sorted(included), combine=True))
            continue
        discovery = 0
        if cfg.exploration == "hybrid" and n >= 2:
            discovery = max(1, n // 4)
        for slug, k in _split(n - discovery, included).items():
            if k:
                slices.append(Slice(t, k, [slug]))
        if discovery:
            slices.append(Slice(t, discovery, sorted(included), discovery=True))
    return slices


def _strength_words(s: float) -> str:
    if s >= 0.75:
        return "follow it closely"
    if s >= 0.4:
        return "draw on it clearly"
    return "use it only as a light hint"


ROLE_ASPECT = {
    "primary": "its overall creative identity",
    "style": "its artistic style, medium and rendering only (not its subject)",
    "subject": "its subject matter only (not its style)",
    "character": "the character's appearance (face, outfit, signature details)",
    "composition": "its composition and framing only",
    "color": "its color palette only",
    "typography": "its lettering and typography only",
    "supporting": "its general mood and themes",
}


# How closely new work follows its references (the "Similarity to references" control).
SIMILARITY = {
    1: "Use the references only as loose inspiration: keep at most their mood; subject, "
    "composition and style should be clearly your own.",
    2: "Follow the references loosely: share their spirit and one or two traits (palette or "
    "subject), but make clearly different pieces.",
    3: "Follow the references moderately: same identity (palette, line, attitude), new "
    "subjects and compositions.",
    4: "Follow the references closely: same style, palette and subject family; vary "
    "composition and details.",
    5: "Stay very close to the references: near-variations of them, changing only details, "
    "never copying any one of them outright.",
}


def slice_direction(
    tax: Taxonomy,
    cfg: GenerationConfig,
    eff: Effective,
    sl: Slice,
    *,
    profile: dict[str, Any] | None = None,
    text_refs: list[str] | None = None,
    reference_conflicts: list[str] | None = None,
) -> str:
    """The creative direction for one slice: areas, parameters, project identity, exclusions."""
    parts: list[str] = []
    names = [tax.by_slug[s].name for s in sl.areas if s in tax.by_slug]
    if names and sl.discovery:
        parts.append(
            "Start from these areas but deliberately wander into closely related subjects, "
            "styles or markets nobody selected: " + ", ".join(names) + "."
        )
    elif names and sl.combine:
        parts.append(
            "Combine these creative areas into genuinely new cross-domain concepts (each "
            "piece should fuse at least two of them, not sit in one): " + ", ".join(names) + "."
        )
    elif names:
        parts.append(f"Creative area: {names[0]} ({tax.path(tax.by_slug[sl.areas[0]].id)}).")
    elif cfg.exploration in ("unrestricted", "experimental") or not sl.areas:
        parts.append(
            "No area is selected: discover subjects, styles, markets and opportunities on your own."
        )
    hidden = [
        n for n in eff.notes if any(tax.by_slug[s].name in n for s in sl.areas if s in tax.by_slug)
    ]
    parts += hidden
    if eff.include_keywords:
        parts.append("Concepts to include: " + ", ".join(eff.include_keywords) + ".")
    if cfg.exploration == "experimental":
        parts.append(
            "Experimental: maximise novelty. Prefer unconventional interpretations, unusual "
            "media and combinations nobody has tried; avoid the obvious version."
        )
    freedom = {
        1: "Stay very close to the brief.",
        2: "Stay close to the brief.",
        3: "Interpret the brief with some freedom.",
        4: "Interpret the brief freely.",
        5: "Take bold creative liberties.",
    }
    parts.append(freedom[5 if cfg.exploration == "experimental" else cfg.creative_freedom])
    if cfg.originality >= 4:
        parts.append("Originality matters more than safety: no familiar tropes or clichés.")
    if cfg.styles:
        parts.append("Styles: " + ", ".join(cfg.styles) + ".")
    if cfg.subjects:
        parts.append("Subjects: " + ", ".join(cfg.subjects) + ".")
    if cfg.mood:
        parts.append(f"Mood: {cfg.mood}.")
    if cfg.palette:
        parts.append("Color palette: " + ", ".join(cfg.palette) + ".")
    if cfg.aspect != "auto":
        parts.append(f"Every piece uses {cfg.aspect} orientation (set aspect to {cfg.aspect}).")
    if sl.output_type == "headwear":
        parts.append(
            "Headwear designs: hat-front marks, side hits and back arcs for caps, snapbacks and "
            "beanies; simple enough to embroider."
        )
    if sl.output_type == "collections":
        parts.append(
            "These pieces form ONE coordinated collection: shared motifs, palette and type, "
            "each piece made for a different garment or placement (front, back, sleeve, hat), "
            "so they sell together and also stand alone."
        )
    if profile:
        bits = []
        for key in (
            "summary",
            "styles",
            "visual_identity",
            "color_palette",
            "recurring_symbols",
            "themes",
            "emotional_tone",
            "design_language",
        ):
            v = profile.get(key)
            if v:
                bits.append(
                    f"{key.replace('_', ' ')}: "
                    + (v if isinstance(v, str) else ", ".join(map(str, v)))
                )
        if bits:
            parts.append("Project creative identity — " + "; ".join(bits)[:1500])
        wants = [
            f"{key.replace('_', ' ')}: " + ", ".join(map(str, profile[key]))
            for key in ("gaps", "related_directions")
            if isinstance(profile.get(key), list) and profile[key]
        ]
        if wants:
            # What the profile says is missing: complementary work fills exactly these.
            parts.append("What the project still lacks — " + "; ".join(wants)[:800])
    if text_refs:
        parts.append("Project references: " + " | ".join(text_refs)[:1500])
    if text_refs or profile:
        parts.append(SIMILARITY[cfg.similarity])
    if reference_conflicts:
        parts.append(
            "The references disagree on: "
            + "; ".join(reference_conflicts)[:600]
            + ". Resolve them into one coherent interpretation per piece, and say in the "
            "description which way each piece leans."
        )
    if cfg.novelty == "new_concept" and (cfg.project_id or cfg.similar_to):
        parts.append(
            "Make genuinely new concepts inspired by the references: never reproduce or "
            "superficially modify an existing piece."
        )
    elif cfg.novelty == "variation":
        parts.append(
            "These are deliberate variations of the source piece: keep its subject and "
            "composition family, change palette, style details or mood."
        )
    elif cfg.novelty == "combination":
        parts.append(
            "Combine the characteristics of the selected pieces into new pieces that belong "
            "to all of them at once; do not paste one onto another."
        )
    if cfg.direction.strip():
        parts.append("Direction from the person: " + cfg.direction.strip())
    excl = exclusion_direction(tax, eff)
    if excl:
        parts.append(excl)
    return "\n".join(parts)


def project_intake(conn: psycopg.Connection, project_id: UUID | None) -> str | None:
    if project_id is None:
        return None
    row = conn.execute("SELECT intake FROM collection WHERE id = %s", (project_id,)).fetchone()
    return None if row is None else str(row[0])


@dataclass
class Prepared:
    run_id: UUID
    status: str
    conflicts: list[dict[str, str]]
    resolved: dict[str, Any]


def resolve_config(
    conn: psycopg.Connection,
    business: UUID,
    cfg: GenerationConfig,
    *,
    preset_rules: list[Rule] | None = None,
) -> tuple[Taxonomy, list[Rule], Effective]:
    taxo.ensure_seed(conn, business)
    # Retired areas stay in the tree for rules: retiring hides an area from new choices but
    # never lifts its exclusions. (Prompts list active areas only.)
    tax = taxo.load(conn, business, include_retired=True)
    modes = modes_for(cfg)
    project_id, brand_id = scope_ids(conn, cfg)
    while True:
        rules = stored_rules(
            conn, business, project_id=project_id, mode_names=modes, brand_id=brand_id
        )
        rules += preset_rules or []
        rules += config_rules(cfg, "run")
        eff = resolve(tax, rules)
        split_equipment(tax, eff)
        # Focused artwork runs in the art mode of its included area: that mode's rules
        # apply too. Including an area can add modes but never removes one, so this ends.
        more = sorted(set(slice_modes(cfg, eff)) - set(modes))
        if not more:
            return tax, rules, eff
        modes = sorted(set(modes) | set(more))


def split_equipment(tax: Taxonomy, eff: Effective) -> None:
    """Move included equipment areas out of the creative areas a run is sliced by."""
    root = tax.by_slug.get(eq.ROOT)
    if root is None:
        return
    for slug in list(eff.included):
        a = tax.by_slug.get(slug)
        if a is not None and (
            a.id == root.id
            or (a.kind in ("equipment_category", "equipment_type")
                and root.id in tax.ancestors(a.id))
        ):  # fmt: skip
            eff.equipment_included[slug] = eff.included.pop(slug)


def scope_ids(conn: psycopg.Connection, cfg: GenerationConfig) -> tuple[UUID | None, UUID | None]:
    """The project and brand whose stored rules apply to a configuration."""
    brand_id = cfg.brand_id
    project_id = cfg.project_id
    if project_id is None and brand_id is not None:
        # "Generate for this brand": the brand's workspace project rules apply too.
        ws = conn.execute(
            "SELECT id FROM collection WHERE brand_id = %s AND kind = 'project' "
            "ORDER BY created_at LIMIT 1",
            (brand_id,),
        ).fetchone()
        project_id = ws[0] if ws else None
    if brand_id is None and cfg.project_id is not None:
        # A brand's workspace project carries the brand's rules, however it is opened.
        row = conn.execute(
            "SELECT brand_id FROM collection WHERE id = %s", (cfg.project_id,)
        ).fetchone()
        brand_id = row[0] if row and row[0] else None
    return project_id, brand_id


def equipment_context(
    conn: psycopg.Connection,
    business: UUID,
    tax: Taxonomy,
    eff: Effective,
    cfg: GenerationConfig,
    *,
    preset_cfg: GenerationConfig | None = None,
) -> tuple[eq.Registry, eq.EquipmentContext]:
    """The equipment a run may use: its selection (and its preset's machine picks) within
    the stored equipment rules of every scope that applies to it."""
    reg = eq.load(conn, business, tax)
    sel = cfg.equipment or eg.EquipmentSelection()
    project_id, brand_id = scope_ids(conn, cfg)
    modes = sorted(set(modes_for(cfg)) | set(slice_modes(cfg, eff)))
    rules = eq.stored_equipment_rules(
        conn, business, project_id=project_id, mode_names=modes, brand_id=brand_id
    )
    picks = eg.machine_picks(sel)
    if preset_cfg is not None and preset_cfg.equipment is not None:
        # A preset's machine exclusions still apply when the run changes its selection.
        picks += [p for p in eg.machine_picks(preset_cfg.equipment) if p["state"] == "exclude"]
    ctx = eq.resolve_selection(
        reg,
        strategy=sel.strategy,
        strict=sel.strict,
        picks=picks,
        ownership=list(sel.ownership),
        supporting_processes=list(sel.supporting_processes),
        plan_manufacturing=sel.plan_manufacturing,
        excluded_areas=eff.excluded,
        included_areas=eff.equipment_included,
        stored_rules=rules,
    )
    return reg, ctx


def slice_modes(cfg: GenerationConfig, eff: Effective) -> list[str]:
    """Art modes standalone artwork slices may run in, from the included areas."""
    if "artwork" not in cfg.expanded_types():
        return []
    return [AREA_ART_MODE[a] for a in eff.included if a in AREA_ART_MODE]


def preview(
    conn: psycopg.Connection,
    business: UUID,
    cfg: GenerationConfig,
    preset_cfg: GenerationConfig | None = None,
    action: str | None = None,
) -> dict[str, Any]:
    """What a run would do, without recording it: constraints, conflicts and plan."""
    preset_rules = config_rules(preset_cfg, "preset") if preset_cfg else []
    tax, rules, eff = resolve_config(conn, business, cfg, preset_rules=preset_rules)
    reg, ectx = equipment_context(conn, business, tax, eff, cfg, preset_cfg=preset_cfg)
    blocked = blocking_conflicts(cfg, eff) + held_brand_conflicts(conn, cfg)
    blocked += [c for c in ectx.conflicts if c["kind"] == "equipment_unsatisfiable"]
    slices = (
        [] if blocked else eg.split_slices(expand_for_action(plan(cfg, eff), cfg, action), ectx)
    )
    direction = ""
    if slices:
        direction = slice_direction(tax, cfg, eff, slices[0])
        extra = eg.direction(reg, ectx, slices[0].equipment, slices[0].output_type)
        direction = direction + ("\n" + extra if extra else "")
    return {
        "effective": eff.as_dict(tax),
        "rules": [asdict(r) for r in rules],
        "conflicts": eff.conflicts
        + [c for c in ectx.conflicts if c["kind"] != "equipment_unsatisfiable"]
        + blocked,
        "blocked": bool(blocked),
        "plan": [{k: v for k, v in asdict(s).items() if k != "no"} for s in slices],
        "direction_preview": direction,
        "equipment": ectx.as_dict(),
    }


def expand_for_action(
    slices: list[Slice], cfg: GenerationConfig, action: str | None
) -> list[Slice]:
    """The work an action really does, shared by the preview and the run: developing a
    brand makes the competing concepts asked for, then its follow-up pieces."""
    if action != "develop_brand" or not cfg.brand_options:
        return slices
    o = cfg.brand_options
    out = [
        Slice(s.output_type, o.concepts, s.areas, s.combine, s.discovery)
        if s.output_type == "brand_identities"
        else s
        for s in slices
    ]
    out += [
        s
        for s in (
            Slice("artwork", o.follow_up_art),
            Slice("collections", o.follow_up_collection),
            Slice("product_concepts", o.follow_up_ideas),
        )
        if s.count
    ]
    return out


def blocking_conflicts(cfg: GenerationConfig, eff: Effective) -> list[dict[str, str]]:
    """Constraints that cannot be satisfied: reported, and the run is not started."""
    out = []
    asked = [a.area for a in cfg.areas if a.state == "include"]
    if cfg.exploration in ("focused", "cross_domain") and asked and not eff.included:
        out.append(
            {
                "kind": "unsatisfiable",
                "message": "every included area is excluded by a rule that takes precedence; "
                "nothing could be generated without breaking an exclusion",
            }
        )
    if cfg.exploration == "cross_domain" and len(eff.included) == 1:
        out.append(
            {
                "kind": "unsatisfiable",
                "message": "cross-domain needs two included areas, but only one survives the "
                "exclusions",
            }
        )
    return out


def held_brand_conflicts(conn: psycopg.Connection, cfg: GenerationConfig) -> list[dict[str, str]]:
    """A brand an exclusion put on hold is not developed further until a person releases it."""
    row = conn.execute(
        """SELECT b.name FROM brand b
           WHERE b.lifecycle_stage = 'quarantined' AND b.id IN (
               %s::uuid, (SELECT brand_id FROM collection WHERE id = %s::uuid))""",
        (cfg.brand_id, cfg.project_id),
    ).fetchone()
    if row is None:
        return []
    return [
        {
            "kind": "held_brand",
            "message": f"the brand {row[0]!r} is held by an exclusion; release it from "
            "Quarantine before developing it further",
        }
    ]


def create_run(
    conn: psycopg.Connection,
    business: UUID,
    cfg: GenerationConfig,
    *,
    requested_by: str,
    preset_id: UUID | None = None,
    preset_cfg: GenerationConfig | None = None,
    action: str | None = None,
    origin: str = "manual",
) -> Prepared:
    """Record a run (queued, or blocked with its conflicts). Nothing is generated here."""
    pv = preview(conn, business, cfg, preset_cfg, action)
    status = "blocked" if pv["blocked"] else "queued"
    row = conn.execute(
        """INSERT INTO generation_run (business_id, preset_id, project_id, action, config,
               resolved, conflicts, status, requested_by, origin, finished_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            preset_id,
            cfg.project_id,
            action,
            Jsonb(cfg.model_dump(mode="json")),
            Jsonb(
                {k: pv[k] for k in ("effective", "rules", "plan", "direction_preview", "equipment")}
            ),
            Jsonb(pv["conflicts"]),
            status,
            requested_by,
            origin,
            datetime.now(UTC) if status == "blocked" else None,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    if status == "blocked":
        for c in pv["conflicts"]:
            if c.get("kind") in ("unsatisfiable", "equipment_unsatisfiable"):
                conn.execute(
                    """INSERT INTO exclusion_violation (business_id, run_id, subject, rule, stage,
                           severity, detail, action)
                       VALUES (%s, %s, 'run configuration', %s, 'pre_generation', 'core', %s,
                               'blocked_run')""",
                    (business, row[0], Jsonb({"kind": c["kind"]}), c["message"]),
                )
    return Prepared(UUID(str(row[0])), status, pv["conflicts"], pv)


def run_rules(conn: psycopg.Connection, run_id: UUID) -> tuple[UUID, list[Rule]]:
    """The rules recorded when the run started, plus every persistent exclusion for its
    scopes that is active now but was not in that record (ADR 0023: tighten only).

    An exclusion a person adds while a run is under way applies to everything the run has
    not checked yet; one lifted meanwhile keeps applying until the run ends. Nothing in a
    stored configuration can lift the added ones: exceptions only lift exclusions of the
    same or a lower scope, and persistent scopes outrank preset and run settings."""
    row = conn.execute(
        "SELECT business_id, resolved, config FROM generation_run WHERE id = %s", (run_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"no run {run_id}")
    business = row[0]
    recorded = [Rule(**r) for r in (row[1] or {}).get("rules", [])]
    added = live_exclusions(conn, business, recorded, row[2])
    if added:
        # Recorded into the run, so lifting them later does not relax it.
        conn.execute(
            """UPDATE generation_run SET resolved = jsonb_set(
                   jsonb_set(coalesce(resolved, '{}'), '{rules}',
                             coalesce(resolved->'rules', '[]') || %s),
                   '{added_during_run}', coalesce(resolved->'added_during_run', '[]') || %s)
               WHERE id = %s""",
            (
                Jsonb([asdict(r) for r in added]),
                Jsonb(
                    [
                        {"rule": r.label(), "scope": r.scope, "at": datetime.now(UTC).isoformat()}
                        for r in added
                    ]
                ),
                run_id,
            ),
        )
    return business, recorded + added


def live_exclusions(
    conn: psycopg.Connection, business: UUID, recorded: list[Rule], config: Any
) -> list[Rule]:
    """Persistent exclusions for a run's scopes that its recorded rules don't have yet."""
    try:
        cfg = GenerationConfig.model_validate(config or {})
        modes = set(modes_for(cfg))
        project_id, brand_id = scope_ids(conn, cfg)
        if "artwork" in cfg.expanded_types():
            # Artwork slices also run in the art modes of the included areas (slice_modes),
            # so exclusions added later to those modes apply too.
            tax = taxo.load(conn, business, include_retired=True)
            modes |= set(slice_modes(cfg, resolve(tax, recorded)))
    except (ValueError, TypeError):
        modes, project_id, brand_id = set(), None, None
    modes |= {r.scope_ref for r in recorded if r.scope == "mode"}
    for r in recorded:
        try:
            if r.scope == "project" and project_id is None:
                project_id = UUID(r.scope_ref)
            if r.scope == "brand" and brand_id is None:
                brand_id = UUID(r.scope_ref)
        except ValueError:
            continue

    # Compare content, not ids: an upsert keeps a rule's id when a person turns an
    # inclusion into an exclusion or makes a soft exclusion strict, and that must count.
    def key(r: Rule) -> tuple[str, str, str | None, str, str]:
        return (r.scope, r.scope_ref, r.area, (r.keyword or "").lower(), r.strength)

    known = {key(r) for r in recorded if r.effect == "exclude"}
    now = stored_rules(
        conn, business, project_id=project_id, mode_names=sorted(modes), brand_id=brand_id
    )
    return [r for r in now if r.effect == "exclude" and key(r) not in known]


def run_constraints(conn: psycopg.Connection, run_id: UUID) -> tuple[Taxonomy, Effective]:
    """The run's rules resolved against the taxonomy as it is now, so areas discovered
    during the run inherit their parents' exclusions at once."""
    business, rules = run_rules(conn, run_id)
    tax = taxo.load(conn, business, include_retired=True)
    eff = resolve(tax, rules)
    split_equipment(tax, eff)
    return tax, eff


def run_equipment(conn: psycopg.Connection, run_id: UUID) -> eq.EquipmentContext:
    """The equipment resolved when the run was recorded."""
    row = conn.execute("SELECT resolved FROM generation_run WHERE id = %s", (run_id,)).fetchone()
    return eq.EquipmentContext.from_dict((row[0] or {}).get("equipment") if row else None)


# Contextual actions on a project, an artwork, an idea or a selection (ADR 0020). Each is a
# configuration change on top of what the person set; nothing here bypasses the controls.
ACTIONS: dict[str, tuple[str, dict[str, Any]]] = {
    "related_artwork": ("Generate related artwork", {"output_types": ["artwork"]}),
    "related_ideas": ("Generate related ideas", {"output_types": ["ideas"]}),
    "similar_designs": (
        "Generate similar designs / variations",
        {"output_types": ["artwork"], "novelty": "variation"},
    ),
    "new_compositions": (
        "New compositions in the same identity",
        {"output_types": ["artwork"], "creative_freedom": 4},
    ),
    "combine": (
        "Combine selected inspirations",
        {"output_types": ["artwork"], "novelty": "combination"},
    ),
    "complementary": (
        "Generate complementary artwork",
        {
            "output_types": ["artwork"],
            "direction": "Fill the gaps the profile lists: pieces that complete "
            "the set rather than repeat it.",
        },
    ),
    "alternative_directions": (
        "Explore alternative interpretations",
        {"output_types": ["artwork"], "exploration": "experimental", "creative_freedom": 5},
    ),
    "related_slogans": (
        "Related slogans and typography",
        {
            "output_types": ["artwork"],
            "direction": "Typography-led pieces: slogans and lettering in the "
            "identity, spelled exactly.",
        },
    ),
    "develop_collection": ("Develop into a collection", {"output_types": ["collections"]}),
    "apparel_collection": (
        "Coordinated clothing and headwear collection",
        {
            "output_types": ["collections"],
            "direction": "Clothing and headwear: tees, hoodies, a jacket "
            "back, and at least one cap or beanie design.",
        },
    ),
    "product_line": (
        "Develop into a product line",
        {
            "output_types": ["product_concepts"],
            "direction": "A signature product line: 4 to 8 products that share the identity.",
        },
    ),
    "related_characters": ("Generate related characters", {"output_types": ["characters"]}),
    "expand_world": ("Expand the fictional world and lore", {"output_types": ["universes"]}),
    "develop_brand": ("Develop into a brand", {"output_types": ["brand_identities"]}),
    "commercial_opportunities": (
        "Explore commercial opportunities",
        {"output_types": ["business_opportunities", "product_concepts"]},
    ),
}


def action_config(
    action: str, base: dict[str, Any], *, keep_outputs: bool = False
) -> GenerationConfig:
    """`keep_outputs`: the caller's output types stand (an authorized autonomy setting);
    otherwise the action decides what it makes."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    data = dict(base)
    overrides = ACTIONS[action][1]
    for k, v in overrides.items():
        if k == "output_types" and keep_outputs and data.get(k):
            continue
        if k == "direction" and data.get("direction"):
            data[k] = f"{v} {data['direction']}"
        elif k not in data or k in ("output_types",) or data.get(k) in (None, "", []):
            data[k] = v
    if action == "develop_brand":
        data.setdefault("brand_options", {})
        data["quantity"] = 1
    if data.get("source") or data.get("project_id") or data.get("similar_to"):
        data.setdefault("exploration", "project" if data.get("project_id") else "similarity")
    return GenerationConfig.model_validate(data)
