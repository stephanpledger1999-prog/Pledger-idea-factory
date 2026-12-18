"""Request and response shapes of the command center API (source of the interface types)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Mode = Literal["running", "paused", "stopped", "emergency"]


class Acting(BaseModel):
    actor: str = Field(min_length=1, max_length=60)


class Reasoned(Acting):
    reason: str = Field(min_length=1, max_length=500)


# ---- status ---------------------------------------------------------------------------


class ControlEvent(BaseModel):
    from_mode: str
    to_mode: str
    actor: str
    reason: str
    at: datetime
    armed: int


class Gate(BaseModel):
    backend: str
    state: str
    until: datetime | None
    reason: str
    updated_at: datetime


class Status(BaseModel):
    environment: str
    business_id: UUID
    mode: Mode
    epoch: int
    mode_changed_by: str
    mode_reason: str
    mode_changed_at: datetime
    ideas_total: int
    ideas_active: int
    ideas_duplicate: int
    ideas_archived: int
    by_layer: dict[str, int]
    by_lane: dict[str, int]
    themes_active: int
    unsorted: int
    assets: int
    review_waiting: int
    review_capacity: int
    review_added_7d: int
    gates: list[Gate]
    operations_active: int
    recent_controls: list[ControlEvent]
    operators: list[str]


class ControlRequest(Reasoned):
    action: Literal["pause", "stop", "emergency", "resume"]


# ---- ideas ----------------------------------------------------------------------------


class ThemeRef(BaseModel):
    id: UUID
    name: str


class IdeaSummary(BaseModel):
    id: UUID
    title: str
    summary: str
    lane: str
    layer: str
    status: str
    created_at: datetime
    themes: list[ThemeRef]
    asset_id: UUID | None
    score: float | None = None
    # New for the person viewing (only when the request names a viewer).
    is_new: bool = False


class IdeaPage(BaseModel):
    items: list[IdeaSummary]
    total: int | None
    query: str | None


class Claim(BaseModel):
    field: str
    statement: str
    provenance: str
    confidence: float | None
    inputs: Any
    sources: list[Any]
    model: str | None


class Related(BaseModel):
    id: UUID
    title: str
    kind: str
    direction: Literal["out", "in"]
    score: float | None


class Feedback(BaseModel):
    rating: int | None
    note: str | None
    actor: str
    created_at: datetime


class LayerEvent(BaseModel):
    from_layer: str | None
    to_layer: str
    reason: str
    actor: str
    created_at: datetime


class Decision(BaseModel):
    decision: str
    note: str
    actor: str
    created_at: datetime


class AssetSummary(BaseModel):
    id: UUID
    idea_id: UUID | None
    idea_title: str | None
    parent_id: UUID | None
    kind: str
    status: str
    width: int | None
    height: int | None
    brief: str
    provider: str
    model: str | None
    created_at: datetime


class OfferItemOut(BaseModel):
    item: str
    design: str
    equipment: list[str]


class OfferOut(BaseModel):
    """What a business concept sells (ideas made for selected equipment)."""

    buyers: str
    design_direction: str
    items: list[OfferItemOut]
    services: list[str] = []


class IdeaDetail(BaseModel):
    id: UUID
    title: str
    summary: str
    description: str | None
    offer: OfferOut | None = None
    lane: str
    layer: str
    status: str
    duplicate_of: UUID | None
    version: int
    model: str | None
    prompt_version: str | None
    created_at: datetime
    themes: list[ThemeRef]
    facets: dict[str, list[str]]
    claims: list[Claim]
    related: list[Related]
    assets: list[AssetSummary]
    feedback: list[Feedback]
    history: list[LayerEvent]
    decisions: list[Decision]


class FeedbackRequest(Acting):
    rating: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=2000)


# ---- review ---------------------------------------------------------------------------


class CostLine(BaseModel):
    item: str
    estimate_usd: float
    basis: str


class CapabilityNeed(BaseModel):
    capability: str
    capability_class: str
    note: str


class DevelopmentSummary(BaseModel):
    """The latest development packet, with its own labels: costs are estimates, the
    price is speculation, and no equipment is assumed owned."""

    version: int
    next_validation_step: str
    price_low_usd: float
    price_high_usd: float
    price_label: str
    unit_cost_total_usd: float
    unit_cost_label: str
    unit_cost_lines: list[CostLine]
    capabilities: list[CapabilityNeed]
    capabilities_label: str
    product_spec: str
    risks: list[str]
    open_questions: list[str]


class ReviewItem(IdeaSummary):
    sent_by: str | None
    sent_at: datetime | None
    sent_reason: str | None
    development: DevelopmentSummary | None


class ReviewQueue(BaseModel):
    waiting: list[ReviewItem]
    approved: list[ReviewItem]
    capacity_per_week: int
    added_7d: int
    recent: list[Decision]


class SendToReview(Reasoned):
    override_capacity: bool = False


class DecisionRequest(Acting):
    decision: Literal["approve", "decline", "return"]
    note: str = Field(default="", max_length=2000)


# ---- themes ---------------------------------------------------------------------------


class Theme(BaseModel):
    id: UUID
    name: str
    description: str
    ideas: int
    aliases: list[str]
    created_at: datetime


class ThemeChange(BaseModel):
    id: int
    theme_id: UUID
    kind: str
    name_before: str | None
    name_after: str | None
    actor: str
    reason: str
    created_at: datetime
    undone: bool
    undoable: bool


class Themes(BaseModel):
    themes: list[Theme]
    unsorted: int
    changes: list[ThemeChange]


class RenameRequest(Reasoned):
    name: str = Field(min_length=1, max_length=60)


# ---- studio ---------------------------------------------------------------------------


class AssetNote(BaseModel):
    actor: str
    note: str
    created_at: datetime


class AssetDetail(AssetSummary):
    prompt: str
    prompt_version: str
    license_terms: str
    mime: str
    bytes: int
    notes: list[AssetNote]
    children: list[UUID]


class AssetStatusRequest(Acting):
    status: Literal["draft", "shortlisted", "rejected", "approved"]
    note: str = Field(default="", max_length=2000)


# ---- execution ------------------------------------------------------------------------


class Backend(BaseModel):
    backend: str
    billing_class: str
    authorized: bool
    enabled: bool
    authorized_by: str | None
    authorized_at: datetime | None
    note: str | None


class RouteRow(BaseModel):
    workflow: str
    primary_backend: str
    model: str
    effort: str | None
    allow_automatic_fallback: bool
    max_concurrency: int
    timeout_s: int
    updated_by: str
    updated_at: datetime


class GateEvent(BaseModel):
    backend: str
    state: str
    until: datetime | None
    reason: str
    window_utilization: dict[str, Any]
    at: datetime


class Operation(BaseModel):
    id: UUID
    backend: str
    workflow: str
    state: str
    category: str
    reservation_usd: Decimal
    actual_usd: Decimal | None
    attempt: int
    detail: str | None
    created_at: datetime
    finished_at: datetime | None


class OperationCount(BaseModel):
    backend: str
    state: str
    count: int


class Headroom(BaseModel):
    """Share (0..1) of each Claude limit window the factory may use; the rest is yours."""

    five_hour: float
    seven_day: float


class HeadroomUpdate(Acting):
    five_hour: float = Field(ge=0.1, le=0.95)
    seven_day: float = Field(ge=0.1, le=0.95)


class Execution(BaseModel):
    backends: list[Backend]
    routes: list[RouteRow]
    gates: list[Gate]
    headroom: Headroom
    gate_events: list[GateEvent]
    counts_7d: list[OperationCount]
    recent: list[Operation]


class RouteUpdate(Acting):
    model: str = Field(min_length=1, max_length=80)
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    max_concurrency: int = Field(ge=1, le=16)
    timeout_s: int = Field(ge=30, le=3600)


class GateRequest(Reasoned):
    action: Literal["suspend", "open"]


class BackendEnabled(Acting):
    enabled: bool


# ---- budgets --------------------------------------------------------------------------


class SpendingCategory(BaseModel):
    name: str
    counts_toward_ceiling: bool
    description: str


class Budget(BaseModel):
    id: int
    scope_kind: str
    scope_key: str
    category: str | None
    period_start: datetime | None
    period_end: datetime | None
    limit_usd: Decimal
    reserved_usd: Decimal
    settled_usd: Decimal
    overrun_usd: Decimal


class Budgets(BaseModel):
    ceiling_usd: Decimal
    categories: list[SpendingCategory]
    budgets: list[Budget]
    settled_30d_by_category: dict[str, Decimal]
    uncertain_operations: int


class BudgetUpdate(Reasoned):
    limit_usd: Decimal = Field(ge=0, le=100000)


# ---- settings, logs, metrics -----------------------------------------------------------


class Settings(BaseModel):
    operators: list[str]
    review_capacity_per_week: int
    monthly_ceiling_usd: Decimal
    business_profile: str
    asset_root: str


class SettingsUpdate(Acting):
    operators: list[str] | None = Field(default=None, min_length=1, max_length=10)
    review_capacity_per_week: int | None = Field(default=None, ge=0, le=500)
    monthly_ceiling_usd: Decimal | None = Field(default=None, ge=0, le=100000)
    business_profile: str | None = Field(default=None, min_length=10, max_length=8000)


class SimilarityModel(BaseModel):
    name: str
    kind: Literal["lexical", "semantic"]
    covered: int
    active_ideas: int
    calibrated: bool
    # Calibration evidence for a semantic model (ranking accuracy on the benchmark, and
    # whether it marks duplicates by itself).
    ranking_accuracy: float | None = None
    marks_duplicates: bool = False


class Similarity(BaseModel):
    """How new ideas are checked against existing ones (ADR 0024)."""

    method: Literal["lexical", "semantic", "both"]
    active_model: str
    models: list[SimilarityModel]


class SimilarityUpdate(Acting):
    method: Literal["lexical", "semantic", "both"]
    model: str | None = Field(default=None, max_length=80)


class AuditEntry(BaseModel):
    id: int
    at: datetime
    actor: str
    action: str
    subject: str | None
    details: dict[str, Any]


class Metrics(BaseModel):
    hours: float
    generated: int
    distinct: int
    exact_duplicates: int
    near_duplicates: int
    variants: int
    distinctness_rate: float
    duplication_rate: float
    by_lane: dict[str, dict[str, int]]
    themes_active: int
    unsorted: int
    unsorted_share: float
    theme_entropy_bits: float
    facet_grid_coverage: float
    mean_pairwise_distance: float | None
    generation_calls: int
    generation_failures: int
    calls_by_state: dict[str, int]
    metered_usd: Decimal
    api_equivalent_usd: Decimal
    # Which embedding model the similarity figures come from, and whether it is lexical.
    similarity_model: str = "hashing-v1-512"
    similarity_basis: str = "lexical (shared words), not semantic"


# ---- jobs -----------------------------------------------------------------------------


JobKind = Literal[
    "generate",
    "visualize",
    "make_art",
    "qualify",
    "develop",
    "send_to_review",
    "incubate_brand",
    "create_universe",
    "edit_asset",
    "adapt",
    "versions",
    "discover_topics",
    "create_run",
    "analyze",
    "expand_projects",
    "research_equipment",
    "plan_ideas",
    "studio_pass",
    "studio_mockup",
    "review_art",
    "write_slogans",
    "study_references",
    "extract_styles",
    "style_thumbnails",
    "analyze_dna",
    "brand_section",
    "board_action",
]

# Colour versions made locally from the master (knowledge/colorways.KINDS) and the ones the
# image model can redraw (generation/colorways.TARGETS).
VersionKind = Literal[
    "bw", "one_color_black", "one_color_white", "dark_tee", "inverted", "duotone", "cutout"
]
RedrawTarget = Literal["dark_tee", "one_color_white", "one_color_black", "two_color"]


class JobRequest(Acting):
    """One factory step run from the app. Only the fields its kind uses are read."""

    kind: JobKind
    count: int = Field(default=1, ge=1, le=500)
    mode: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")
    direction: str | None = Field(default=None, max_length=500)
    universe_id: UUID | None = None
    asset_id: UUID | None = None
    instruction: str | None = Field(default=None, min_length=3, max_length=1000)
    artwork_id: UUID | None = None
    products: list[Annotated[str, Field(pattern=r"^(all|[a-z_]{1,30}:[a-z_]{1,30})$")]] = Field(
        default_factory=list, max_length=12
    )
    mockup: bool = False
    characters: int = Field(default=3, ge=2, le=5)
    # versions: local colour versions, optional image-model redraws, edge handling.
    version_kinds: list[VersionKind] = Field(default_factory=list, max_length=6)
    redraw: list[RedrawTarget] = Field(default_factory=list, max_length=4)
    edges: Literal["dither", "threshold", "soft"] = "dither"
    # discover_topics, and make_art from topics: the niche (e.g. gym_apparel) and the route.
    niche: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")
    route: Literal["original", "fan_art", "any"] = "original"
    # make_art: the Creative Intelligence Engine's quality mode (ADR 0030).
    quality: Literal[
        "quick", "balanced", "high_quality", "deep_exploration", "brand_consistent"
    ] = "balanced"
    # create_run: a generation run recorded by /api/generation/runs.
    run_id: UUID | None = None
    # analyze: the project, artwork, idea or brand whose creative profile is built.
    subject_kind: Literal["project", "artwork", "idea", "brand"] | None = None
    subject_id: UUID | None = None
    member_ids: list[UUID] = Field(default_factory=list, max_length=40)
    text_only: bool = False
    # research_equipment: a request recorded by /api/equipment/research.
    research_id: UUID | None = None
    # plan_ideas: these ideas (default: the newest unplanned ones) under this selection.
    idea_ids: list[UUID] = Field(default_factory=list, max_length=48)
    equipment_selection: str | None = Field(default=None, max_length=8000)
    # studio_pass / studio_mockup: a pass or layout recorded by /api/studio.
    pass_id: UUID | None = None
    layout_id: UUID | None = None
    # brand_section: an AI draft of one identity section of brand_id (subject_id).
    section: str | None = Field(default=None, pattern=r"^[a-z_]{2,20}$")
    # write_slogans: slogans for artwork_id in a saved direction's tone, for a project.
    # study_references: guidance from the reference images of direction_id (ADR 0033).
    direction_id: UUID | None = None
    project_id: UUID | None = None
    # style_thumbnails: remake these styles' samples (default: styles without one).
    style_keys: list[Annotated[str, Field(pattern=r"^[a-z0-9_]{2,64}$")]] = Field(
        default_factory=list, max_length=24
    )
    # analyze_dna (ADR 0035): member_ids (artworks), asset_id, project_id, or the newest
    # `count` never-analysed artworks; again = analyse already-analysed ones too.
    again: bool = False
    # board_action (ADR 0039): explore / combine / refine concepts on a concept board;
    # the feedback or note goes in `instruction`.
    board_id: UUID | None = None
    board_action: Literal["explore", "combine", "refine"] | None = None
    concept_ids: list[UUID] = Field(default_factory=list, max_length=4)

    @field_validator("version_kinds", "redraw")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("each version may be asked for once")
        return v

    @field_validator("products")
    @classmethod
    def _all_alone(cls, v: list[str]) -> list[str]:
        if "all" in v and len(v) > 1:
            raise ValueError("'all' cannot be combined with single products")
        return v


class Job(BaseModel):
    id: str
    kind: str
    count: int
    actor: str
    state: Literal["running", "finished", "failed", "cancelled"]
    started_at: datetime
    finished_at: datetime | None
    exit_code: int | None
    log_tail: list[str]
    what: str = ""  # the job in plain words, e.g. "artwork run"


class ActivityCall(BaseModel):
    workflow: str
    backend: str
    state: Literal["reserved", "armed"]
    started_at: datetime
    seconds: int
    source: str  # "app job <id>" or "command line"


class LastCall(BaseModel):
    workflow: str
    backend: str
    state: str
    finished_at: datetime
    seconds_ago: int


class Activity(BaseModel):
    """What the factory is doing right now, from the operation ledger and this app's jobs.

    state: working = an AI call is reserved or in flight; between_steps = an app job's
    process is alive, or an AI call finished in the last 2 minutes, but nothing is in flight
    this instant; idle = neither.
    """

    state: Literal["working", "between_steps", "idle"]
    short: str  # a few words for the always-visible indicator
    headline: str
    mode: Mode
    calls: list[ActivityCall]
    jobs: list[Job]
    last_call: LastCall | None
    made_last_10m: dict[str, int]
    last_made_at: datetime | None
    limits: list[Gate]
    checked_at: datetime


# ---- artwork library ------------------------------------------------------------------


class ArtworkSummary(BaseModel):
    id: UUID
    title: str
    mode: str
    style: str
    subject: str
    status: str
    ip_basis: str
    ip_reference_count: int
    commercial_status: str
    master_asset_id: UUID
    thumbnail_asset_id: UUID | None
    brand_id: UUID | None
    brand_name: str | None
    artistic_score: float | None
    commercial_score: float | None
    rating: float | None
    created_at: datetime
    is_new: bool = False


class ArtworkPage(BaseModel):
    total: int
    items: list[ArtworkSummary]


class FacetCount(BaseModel):
    value: str
    count: int


class CollectionFacet(BaseModel):
    id: UUID
    name: str
    count: int


class ArtworkFacets(BaseModel):
    total: int
    modes: list[FacetCount]
    statuses: list[FacetCount]
    ip_bases: list[FacetCount]
    commercial_statuses: list[FacetCount]
    tags: dict[str, list[FacetCount]]
    collections: list[CollectionFacet]


class ArtworkTag(BaseModel):
    kind: str
    value: str
    assigned_by: str


class ArtworkEvaluation(BaseModel):
    kind: str
    overall: float | None
    scores: dict[str, Any]
    evaluator: str
    created_at: datetime


class ArtworkFeedback(BaseModel):
    actor: str
    rating: int | None
    note: str
    created_at: datetime


class ArtworkAdaptation(BaseModel):
    id: UUID
    asset_id: UUID
    product_kind: str
    placement: str
    method: str
    purpose: str
    status: str
    created_at: datetime
    # Rule-based verdict recorded with the file (adaptation.readiness); None for files
    # made before it existed.
    readiness: str | None = None
    readiness_reasons: list[str] = []


class ArtworkLink(BaseModel):
    id: UUID
    title: str
    relation: str


class ArtworkVersion(BaseModel):
    """A colour version of this artwork (a child with relation 'colorway')."""

    id: UUID
    title: str
    kind: str  # bw, dark_tee, redraw_dark_tee ...
    label: str
    provider: str  # local, or the image backend for a redraw
    edges: str | None
    master_asset_id: UUID
    status: str
    commercial_status: str
    created_at: datetime


class ArtworkDetail(ArtworkSummary):
    description: str
    mood: str | None
    palette: list[dict[str, Any]]
    width: int | None
    height: int | None
    aspect_ratio: str | None
    prompt: str
    brief: dict[str, Any]
    provider: str
    model: str | None
    product_applications: list[Any]
    ip_references: list[Any]
    cleared_by: str | None
    clearance_basis: str | None
    cleared_at: datetime | None
    created_by: str
    universe_name: str | None
    characters: list[str]
    tags: list[ArtworkTag]
    evaluations: list[ArtworkEvaluation]
    feedback: list[ArtworkFeedback]
    adaptations: list[ArtworkAdaptation]
    related: list[ArtworkLink]
    collections: list[str]
    versions: list[ArtworkVersion]


class ArtworkStatusRequest(Acting):
    status: Literal["draft", "shortlisted", "favorite", "archived", "rejected"]
    note: str = Field(default="", max_length=2000)


class ArtworkFeedbackRequest(Acting):
    rating: int | None = Field(default=None, ge=1, le=5)
    note: str = Field(default="", max_length=2000)


# --- Brand Incubator, universes and creative modes ----------------------------------

# The 15 lifecycle stages of ADR 0014, plus dormant (reachable from any stage before launch).
BrandStage = Literal[
    "discovered",
    "concept",
    "categorized",
    "evaluated",
    "identity",
    "visual",
    "collections",
    "commercial_research",
    "feasibility",
    "strategic_development",
    "human_review",
    "market_validation",
    "launch_approval",
    "active",
    "expansion",
    "dormant",
]


class BrandSummary(BaseModel):
    id: UUID
    name: str
    stage: str
    tagline: str | None
    category: str | None
    palette: list[str]
    concept_version: int | None
    image_count: int
    cover_asset_id: UUID | None
    created_at: datetime


class BrandCollection(BaseModel):
    id: UUID
    name: str
    concept: str
    artwork_ids: list[UUID]


class BrandDetail(BrandSummary):
    concept: dict[str, Any] | None
    concept_created_at: datetime | None
    images: list[ArtworkSummary]
    collections: list[BrandCollection]


class BrandStageRequest(Acting):
    stage: BrandStage


class Character(BaseModel):
    id: UUID
    name: str
    spec: dict[str, Any]
    reference_asset_id: UUID | None


class UniverseSummary(BaseModel):
    id: UUID
    name: str
    logline: str
    status: str
    character_count: int
    artwork_count: int
    cover_asset_id: UUID | None
    created_at: datetime


class UniverseDetail(UniverseSummary):
    spec: dict[str, Any]
    characters: list[Character]
    artworks: list[ArtworkSummary]


class UniverseStatusRequest(Acting):
    status: Literal["exploring", "developing", "established", "dormant"]


class CreativeMode(BaseModel):
    name: str
    kind: str
    enabled: bool
    priority: int
    daily_limit: int
    weekly_limit: int
    schedule: str | None
    allowance: str


class ModeUpdate(Acting):
    enabled: bool | None = None
    daily_limit: int | None = Field(default=None, ge=0, le=10_000)
    weekly_limit: int | None = Field(default=None, ge=0, le=100_000)


class ModePreset(Acting):
    preset: Literal["all", "art-only", "ideas-only", "brands-only"]


class ProductSpecOut(BaseModel):
    key: str
    kind: str
    placement: str
    method: str
    width_in: float
    height_in: float


# --- Sign-in --------------------------------------------------------------------------------


class AuthStatus(BaseModel):
    enabled: bool
    operator: str | None
    operators: list[str]
    with_passphrase: list[str]
    # This request came from another device (phone access); refused until sign-in is on.
    remote: bool = False


class LoginRequest(BaseModel):
    operator: str = Field(max_length=100)
    passphrase: str = Field(max_length=200)


class PassphraseRequest(BaseModel):
    actor: str
    operator: str
    passphrase: str = Field(max_length=200)
    current: str | None = Field(default=None, max_length=200)


class RemovePassphraseRequest(BaseModel):
    actor: str
    current: str = Field(max_length=200)


class ActorOnly(BaseModel):
    actor: str


# --- Idea relationship graph ---------------------------------------------------------------


class GraphNode(BaseModel):
    id: UUID
    title: str
    lane: str
    layer: str
    theme_id: UUID | None
    theme: str | None
    signature: str | None
    archetype: str | None
    degree: int


class GraphEdge(BaseModel):
    source: UUID
    target: UUID
    kind: str
    score: float | None


class IdeaGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    ideas_total: int
    links_total: int
    focus: UUID | None


# --- Art topics (topic library for themed art, e.g. gym apparel) -------------------------


class ArtTopic(BaseModel):
    id: UUID
    niche: str
    name: str
    category: str
    ip_basis: str
    franchise: str
    owner: str
    why_it_resonates: str
    visual_motifs: list[str]
    original_phrases: list[str]
    original_route: str
    popularity_note: str
    resonance: int
    used_count: int
    last_used_at: datetime | None
    status: Literal["active", "retired"]
    # Pick score (resonance discounted by use) and place in the order make-art takes them.
    score: float
    next_rank: int | None
    created_at: datetime


class ArtTopicList(BaseModel):
    niche: str
    niches: list[FacetCount]
    topics: list[ArtTopic]


class ArtTopicStatusRequest(Acting):
    status: Literal["active", "retired"]
    reason: str = Field(default="", max_length=500)
