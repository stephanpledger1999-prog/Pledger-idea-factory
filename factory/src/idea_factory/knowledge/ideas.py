"""Idea records: stable core row, append-only versions, claims with provenance (V-02).

Every substantive statement is a claim with one of five provenance classes. A model
can never produce a `verified` claim; only a named person can verify, and the database
enforces the same rule. Human ratings are stored as feedback, never as claims of demand.

All functions take a psycopg connection in autocommit mode and run their own transaction.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb


class Provenance(StrEnum):
    VERIFIED = "verified"
    SOURCED = "sourced"
    ESTIMATE = "estimate"
    ASSUMPTION = "assumption"
    SPECULATION = "speculation"


class Layer(StrEnum):
    RAW = "raw"
    QUALIFIED = "qualified"
    DEVELOPED = "developed"
    HUMAN_REVIEW = "human_review"
    PRODUCTION = "production"


class Lane(StrEnum):
    ESTABLISHED = "established"
    ADJACENT = "adjacent"
    EXPERIMENTAL = "experimental"


class IdeaError(ValueError):
    pass


@dataclass(frozen=True)
class ClaimInput:
    field: str
    statement: str
    provenance: Provenance
    value: Any = None
    confidence: float | None = None
    sources: Sequence[str] = ()
    inputs: Mapping[str, Any] | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class IdeaContent:
    title: str
    summary: str
    body: Mapping[str, Any]
    claims: Sequence[ClaimInput] = ()


@dataclass(frozen=True)
class Origin:
    """Who or what produced a version. `model` set means machine-generated."""

    created_by: str
    model: str | None = None
    prompt_version: str | None = None
    operation_id: UUID | None = None


@dataclass(frozen=True)
class ClaimRecord:
    id: int
    field: str
    statement: str
    provenance: Provenance
    value: Any
    confidence: float | None
    sources: list[str]
    model: str | None


@dataclass(frozen=True)
class IdeaRecord:
    id: UUID
    business_id: UUID
    lane: Lane
    layer: Layer
    status: str
    duplicate_of: UUID | None
    version: int
    title: str
    summary: str
    body: dict[str, Any]
    content_hash: str
    claims: list[ClaimRecord] = field(default_factory=list)


_SPACE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text).strip().lower()


def content_hash(content: IdeaContent) -> str:
    """Hash of normalized title, summary and body; identical content means an exact duplicate."""
    canonical = json.dumps(
        {"t": _norm(content.title), "s": _norm(content.summary), "b": content.body},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _check(content: IdeaContent, origin: Origin) -> None:
    if not content.title.strip() or not content.summary.strip():
        raise IdeaError("title and summary are required")
    for c in content.claims:
        if c.provenance is Provenance.VERIFIED and origin.model is not None:
            raise IdeaError("a model cannot produce a verified claim")
        if c.provenance is Provenance.VERIFIED and not (c.verified_by and c.verified_at):
            raise IdeaError(f"verified claim {c.field!r} needs verified_by and verified_at")
        if c.provenance is Provenance.SOURCED and not c.sources:
            raise IdeaError(f"sourced claim {c.field!r} needs at least one source link")
        if c.provenance is Provenance.ESTIMATE and c.inputs is None:
            raise IdeaError(f"estimate {c.field!r} must show its inputs")
        if c.confidence is not None and not 0 <= c.confidence <= 1:
            raise IdeaError(f"confidence of {c.field!r} must be between 0 and 1")


def _insert_version(
    conn: psycopg.Connection,
    idea_id: UUID,
    business_id: UUID,
    version: int,
    content: IdeaContent,
    origin: Origin,
) -> None:
    conn.execute(
        """INSERT INTO idea_version (idea_id, business_id, version, title, summary, body,
               content_hash, operation_id, model, prompt_version, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            idea_id,
            business_id,
            version,
            content.title.strip(),
            content.summary.strip(),
            Jsonb(dict(content.body)),
            content_hash(content),
            origin.operation_id,
            origin.model,
            origin.prompt_version,
            origin.created_by,
        ),
    )
    for c in content.claims:
        conn.execute(
            """INSERT INTO claim (idea_id, business_id, version, field, statement, value,
                   provenance, confidence, sources, inputs, verified_by, verified_at,
                   model, prompt_version, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                idea_id,
                business_id,
                version,
                c.field,
                c.statement,
                None if c.value is None else Jsonb(c.value),
                c.provenance.value,
                c.confidence,
                Jsonb(list(c.sources)),
                None if c.inputs is None else Jsonb(dict(c.inputs)),
                c.verified_by,
                c.verified_at,
                origin.model,
                origin.prompt_version,
                c.expires_at,
            ),
        )
    conn.execute(
        "UPDATE idea SET current_version = %s, updated_at = now() WHERE id = %s",
        (version, idea_id),
    )


def create_idea(
    conn: psycopg.Connection,
    *,
    business_id: UUID,
    environment: str,
    lane: Lane,
    content: IdeaContent,
    origin: Origin,
    brand_id: UUID | None = None,
) -> UUID:
    _check(content, origin)
    with conn.transaction():
        row = conn.execute(
            """INSERT INTO idea (business_id, brand_id, environment, lane)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (business_id, brand_id, environment, lane.value),
        ).fetchone()
        if row is None:  # pragma: no cover - INSERT ... RETURNING always returns a row
            raise IdeaError("idea insert returned nothing")
        idea_id: UUID = row[0]
        _insert_version(conn, idea_id, business_id, 1, content, origin)
        conn.execute(
            """INSERT INTO idea_layer_event (idea_id, business_id, from_layer, to_layer,
                   reason, actor)
               VALUES (%s, %s, NULL, 'raw', 'created', %s)""",
            (idea_id, business_id, origin.created_by),
        )
    return idea_id


def add_version(
    conn: psycopg.Connection, idea_id: UUID, content: IdeaContent, origin: Origin
) -> int:
    _check(content, origin)
    with conn.transaction():
        row = conn.execute(
            "SELECT business_id, current_version FROM idea WHERE id = %s FOR UPDATE",
            (idea_id,),
        ).fetchone()
        if row is None:
            raise IdeaError(f"no idea {idea_id}")
        business_id, current = row
        version = int(current) + 1
        _insert_version(conn, idea_id, business_id, version, content, origin)
    return version


def move_layer(
    conn: psycopg.Connection, idea_id: UUID, to_layer: Layer, *, reason: str, actor: str
) -> None:
    if to_layer is Layer.PRODUCTION:
        # Production needs a named human authorization and a current capability (ADR 0008,
        # ADR 0012); that path is built in a later phase and is not reachable from here.
        raise IdeaError("production authorization is not available in this release")
    with conn.transaction():
        row = conn.execute(
            "SELECT business_id, layer FROM idea WHERE id = %s FOR UPDATE", (idea_id,)
        ).fetchone()
        if row is None:
            raise IdeaError(f"no idea {idea_id}")
        business_id, from_layer = row
        if from_layer == to_layer.value:
            return
        conn.execute(
            "UPDATE idea SET layer = %s, updated_at = now() WHERE id = %s",
            (to_layer.value, idea_id),
        )
        conn.execute(
            """INSERT INTO idea_layer_event (idea_id, business_id, from_layer, to_layer,
                   reason, actor) VALUES (%s, %s, %s, %s, %s, %s)""",
            (idea_id, business_id, from_layer, to_layer.value, reason, actor),
        )


def mark_duplicate(
    conn: psycopg.Connection, idea_id: UUID, of: UUID, *, score: float | None, actor: str
) -> None:
    """Keep the duplicate (it is evidence of how often a concept recurs) but link it."""
    with conn.transaction():
        row = conn.execute(
            "SELECT business_id FROM idea WHERE id = %s FOR UPDATE", (idea_id,)
        ).fetchone()
        if row is None:
            raise IdeaError(f"no idea {idea_id}")
        conn.execute(
            "UPDATE idea SET status = 'duplicate', duplicate_of = %s, updated_at = now() "
            "WHERE id = %s",
            (of, idea_id),
        )
        conn.execute(
            """INSERT INTO idea_edge (source_id, target_id, business_id, kind, score, created_by)
               VALUES (%s, %s, %s, 'duplicate_of', %s, %s)
               ON CONFLICT DO NOTHING""",
            (idea_id, of, row[0], score, actor),
        )


def record_feedback(
    conn: psycopg.Connection,
    idea_id: UUID,
    *,
    actor: str,
    rating: int | None = None,
    note: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO idea_feedback (idea_id, business_id, rating, note, actor)
           SELECT id, business_id, %s, %s, %s FROM idea WHERE id = %s""",
        (rating, note, actor, idea_id),
    )


def load_idea(conn: psycopg.Connection, idea_id: UUID, version: int | None = None) -> IdeaRecord:
    row = conn.execute(
        """SELECT i.id, i.business_id, i.lane, i.layer, i.status, i.duplicate_of, v.version,
                  v.title, v.summary, v.body, v.content_hash
           FROM idea i JOIN idea_version v ON v.idea_id = i.id
           WHERE i.id = %s AND v.version = coalesce(%s, i.current_version)""",
        (idea_id, version),
    ).fetchone()
    if row is None:
        raise IdeaError(f"no idea {idea_id} at version {version}")
    claims = [
        ClaimRecord(
            id=r[0],
            field=r[1],
            statement=r[2],
            provenance=Provenance(r[3]),
            value=r[4],
            confidence=None if r[5] is None else float(r[5]),
            sources=list(r[6]),
            model=r[7],
        )
        for r in conn.execute(
            """SELECT id, field, statement, provenance::text, value, confidence, sources, model
               FROM claim WHERE idea_id = %s AND version = %s ORDER BY id""",
            (idea_id, row[6]),
        ).fetchall()
    ]
    return IdeaRecord(
        id=row[0],
        business_id=row[1],
        lane=Lane(row[2]),
        layer=Layer(row[3]),
        status=row[4],
        duplicate_of=row[5],
        version=row[6],
        title=row[7],
        summary=row[8],
        body=row[9],
        content_hash=row[10],
        claims=claims,
    )
