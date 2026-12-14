"""Request and response models for Creative Projects and the Generation Control Center
(ADR 0020). Kept apart from models.py, which holds the older screens' models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from idea_factory.api.models import Acting as Acting
from idea_factory.api.models import Job
from idea_factory.generation.runs import GenerationConfig

MemberKind = Literal["artwork", "idea", "asset", "brand", "character", "universe", "adaptation"]
Role = Literal[
    "primary",
    "style",
    "subject",
    "character",
    "composition",
    "color",
    "typography",
    "supporting",
    "excluded",
]
ProjectKind = Literal["project", "album", "board", "collection"]
SLUG = r"^[a-z0-9][a-z0-9_]{0,79}$"


class ItemIn(BaseModel):
    kind: MemberKind
    id: UUID


# ---- projects ------------------------------------------------------------------------------


class ProjectSummary(BaseModel):
    id: UUID
    name: str
    kind: str
    description: str
    folder: str | None
    status: str
    intake: str
    autonomy_enabled: bool
    brand_id: UUID | None
    brand_name: str | None
    parent_id: UUID | None
    member_count: int
    pending_count: int
    preview_asset_ids: list[UUID]
    updated_at: datetime
    created_at: datetime
    # Set when a run made this collection and ended before adding any piece.
    generation_failed: str | None = None


class Member(BaseModel):
    id: UUID
    kind: str
    item_id: UUID | None
    title: str
    detail: str
    thumbnail_asset_id: UUID | None
    role: str
    strength: float
    state: str
    position: int | None
    note: str | None
    ip_basis: str | None
    commercial_status: str | None
    item_status: str | None
    added_by: str
    added_at: datetime
    source_run_id: UUID | None
    other_projects: int


class Profile(BaseModel):
    version: int
    profile: dict[str, Any]
    source: str
    visual: bool
    created_by: str
    created_at: datetime
    member_ids: list[str]


class RuleView(BaseModel):
    id: UUID
    scope: str
    scope_ref: str
    scope_label: str
    effect: str
    area: str | None
    area_name: str | None
    keyword: str | None
    strength: str
    exception: bool
    weight: float
    state: str
    suspended_until: datetime | None
    note: str
    created_by: str
    created_by_kind: str
    updated_at: datetime


class RunSummary(BaseModel):
    id: UUID
    status: str
    action: str | None
    output_types: list[str]
    quantity: int
    exploration: str
    project_id: UUID | None
    preset_id: UUID | None
    preset_name: str | None
    requested_by: str
    origin: str
    job_id: str | None
    made: int
    quarantined: int
    conflicts: int
    created_at: datetime
    finished_at: datetime | None
    failure_reason: str | None = None
    heartbeat_at: datetime | None = None
    # A queued run that starts by itself once the app is free: why it is waiting now.
    waiting: str | None = None


class Proposal(BaseModel):
    id: UUID
    kind: str
    project_id: UUID | None
    project_name: str | None
    related_project_id: UUID | None
    title: str
    rationale: str
    members: list[dict[str, Any]]
    created_at: datetime


class ProjectLayout(BaseModel):
    """A saved product layout (Studio arrangement) of the project's artwork."""

    id: UUID
    design_id: UUID
    design_title: str
    name: str
    product: str
    mockup_asset_id: UUID | None
    updated_at: datetime


class ProjectDetail(ProjectSummary):
    autonomy: dict[str, Any]
    cover_artwork_id: UUID | None
    members: list[Member]
    profile: Profile | None
    profile_versions: int
    runs: list[RunSummary]
    rules: list[RuleView]
    proposals: list[Proposal]
    related_projects: list[ProjectSummary]
    children: list[ProjectSummary]
    layouts: list[ProjectLayout] = []


class CreateProject(Acting):
    name: str = Field(min_length=2, max_length=120)
    kind: ProjectKind = "project"
    description: str = Field(default="", max_length=2000)
    folder: str | None = Field(default=None, max_length=80)
    intake: Literal["auto", "review"] = "review"
    items: list[ItemIn] = Field(default_factory=list, max_length=200)
    brand_id: UUID | None = None


AutonomyOutput = Literal["artwork", "ideas", "apparel", "product_concepts"]


class Autonomy(BaseModel):
    enabled: bool = False
    per_run: int = Field(default=4, ge=1, le=12)
    weekly_limit: int = Field(default=12, ge=0, le=100)
    outputs: list[AutonomyOutput] = Field(default=["artwork"], min_length=1, max_length=4)
    schedule: Literal["daily", "weekly"] | None = None


class UpdateProject(Acting):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    folder: str | None = Field(default=None, max_length=80)
    clear_folder: bool = False
    kind: ProjectKind | None = None
    intake: Literal["auto", "review"] | None = None
    status: Literal["active", "archived"] | None = None
    cover_artwork_id: UUID | None = None
    autonomy: Autonomy | None = None


class AddMembers(Acting):
    items: list[ItemIn] = Field(min_length=1, max_length=200)
    role: Role = "supporting"
    strength: float = Field(default=0.5, ge=0, le=1)


class AddNote(Acting):
    text: str = Field(min_length=3, max_length=4000)
    role: Role = "primary"


class Upload(Acting):
    filename: str = Field(min_length=1, max_length=200)
    data_base64: str = Field(min_length=8, max_length=16_000_000)
    description: str = Field(default="", max_length=500)
    role: Role = "style"


class UpdateMember(Acting):
    role: Role | None = None
    strength: float | None = Field(default=None, ge=0, le=1)
    state: Literal["member", "declined"] | None = None


class Reorder(Acting):
    member_ids: list[UUID] = Field(min_length=1, max_length=500)


class EditProfile(Acting):
    profile: dict[str, Any]


class SubjectProfile(BaseModel):
    kind: str
    id: UUID
    profile: Profile | None
    versions: int


# ---- taxonomy and rules ------------------------------------------------------------------


class AreaView(BaseModel):
    id: UUID
    parent_id: UUID | None
    slug: str
    name: str
    kind: str
    synonyms: list[str]
    origin: str
    status: str
    description: str
    assigned: int


class TaxonomyView(BaseModel):
    areas: list[AreaView]


class NewArea(Acting):
    name: str = Field(min_length=2, max_length=80)
    parent: str | None = Field(default=None, pattern=SLUG)
    kind: Literal[
        "category", "area", "style", "subject", "product_type", "material", "process",
        "franchise", "industry", "audience", "keyword",
    ] = "area"  # fmt: skip
    synonyms: list[str] = Field(default_factory=list, max_length=12)
    description: str = Field(default="", max_length=400)


class AreaStatus(Acting):
    status: Literal["active", "retired"]


class NewRule(Acting):
    scope: Literal["global", "project", "mode", "brand"]
    scope_ref: str = Field(default="", max_length=80)
    effect: Literal["include", "exclude"] = "exclude"
    area: str | None = Field(default=None, pattern=SLUG)
    keyword: str | None = Field(default=None, min_length=2, max_length=80)
    strength: Literal["strict", "soft"] = "strict"
    exception: bool = False
    weight: float = Field(default=1.0, gt=0, le=10)
    note: str = Field(default="", max_length=400)


class UpdateRule(Acting):
    strength: Literal["strict", "soft"] | None = None
    state: Literal["active", "suspended"] | None = None
    suspended_until: datetime | None = None
    weight: float | None = Field(default=None, gt=0, le=10)
    note: str | None = Field(default=None, max_length=400)


class Suggestion(BaseModel):
    id: UUID
    area: str | None
    area_name: str | None
    keyword: str | None
    reason: str
    evidence: dict[str, Any]
    created_at: datetime


# ---- presets and runs ---------------------------------------------------------------------


class Preset(BaseModel):
    id: UUID
    name: str
    description: str
    config: dict[str, Any]
    action: str | None = None
    schedule: str | None
    schedule_enabled: bool
    schedule_authorized_by: str | None
    last_scheduled_run_at: datetime | None
    updated_by: str
    updated_at: datetime


class SavePreset(Acting):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)
    config: GenerationConfig
    # The contextual action the form was opened with: the preset stores the effective
    # configuration and keeps the action, so reusing or scheduling it makes the same thing.
    action: str | None = Field(default=None, pattern=r"^[a-z_]{2,40}$")


class UpdatePreset(Acting):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    config: GenerationConfig | None = None
    schedule: Literal["hourly", "daily", "weekly"] | None = None
    clear_schedule: bool = False
    schedule_enabled: bool | None = None


class PreviewRequest(BaseModel):
    config: GenerationConfig
    preset_id: UUID | None = None
    action: str | None = Field(default=None, pattern=r"^[a-z_]{2,40}$")


class Preview(BaseModel):
    effective: dict[str, Any]
    conflicts: list[dict[str, Any]]
    blocked: bool
    plan: list[dict[str, Any]]
    direction_preview: str
    config: dict[str, Any]
    estimated_calls: int
    equipment: dict[str, Any] = Field(default_factory=dict)  # the resolved Equipment Selection


class StartRun(Acting):
    config: GenerationConfig
    preset_id: UUID | None = None
    action: str | None = Field(default=None, pattern=r"^[a-z_]{2,40}$")
    start: bool = True


class RunOutput(BaseModel):
    kind: str
    id: UUID
    title: str
    output_type: str
    novelty: str
    state: str
    thumbnail_asset_id: UUID | None
    area_slugs: list[str]
    source_ids: list[str]


class Violation(BaseModel):
    id: int
    subject: str
    rule: dict[str, Any]
    stage: str
    severity: str
    detail: str
    action: str
    artwork_id: UUID | None
    idea_id: UUID | None
    created_at: datetime


class RunDetail(RunSummary):
    config: dict[str, Any]
    resolved: dict[str, Any]
    conflict_list: list[dict[str, Any]]
    summary: dict[str, Any]
    outputs: list[RunOutput]
    violations: list[Violation]
    started_at: datetime | None


class StartedRun(BaseModel):
    run: RunDetail
    job: Job | None
    message: str


class Quarantined(BaseModel):
    kind: Literal["artwork", "idea", "asset", "brand", "character", "universe"]
    id: UUID
    title: str
    thumbnail_asset_id: UUID | None
    run_id: UUID | None
    violations: list[Violation]
    created_at: datetime


class Release(Acting):
    kind: Literal["artwork", "idea", "asset", "brand", "character", "universe"]
    id: UUID
    reason: str = Field(min_length=3, max_length=500)


class AnalyzeRequest(Acting):
    kind: Literal["project", "artwork", "idea", "brand"]
    id: UUID
    member_ids: list[UUID] = Field(default_factory=list, max_length=40)
    text_only: bool = False


class Capability(BaseModel):
    parameter: str
    supported: Literal["yes", "partial", "no"]
    how: str


class Capabilities(BaseModel):
    reasoning_backend: str
    image_backend: str
    parameters: list[Capability]
    notes: list[str]
    actions: dict[str, str]
    output_types: dict[str, str]


# ---- concept development and brands ------------------------------------------------------


class PathItem(BaseModel):
    kind: str
    id: UUID
    title: str
    relation: str
    created_at: datetime
    thumbnail_asset_id: UUID | None = None
    detail: str = ""


class DevelopmentPaths(BaseModel):
    """Everything developed from one artwork or idea, so alternative paths can be compared."""

    kind: str
    id: UUID
    title: str
    unchanged: bool  # the source's master file still matches its recorded hash
    brands: list[PathItem]
    projects: list[PathItem]
    runs: list[PathItem]
    derived: list[PathItem]
    profile: Profile | None


class BrandSourceIn(Acting):
    kind: Literal["artwork", "idea", "project"]
    id: UUID


class Screening(BaseModel):
    subject: str
    kind: str
    risk: str
    findings: list[Any]
    method: str
    still_needed: str
    created_at: datetime


class BrandDevelopment(BaseModel):
    brand_id: UUID
    sources: list[PathItem]
    workspace_project_id: UUID | None
    screening: list[Screening]
    runs: list[RunSummary]
    gaps: list[str]
