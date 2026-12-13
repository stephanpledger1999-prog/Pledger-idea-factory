"""Artwork DNA analysis (ADR 0035): one image-reading call by the art critic looks at the
rendered image and writes its DNA; the pixels are also measured here.

The prompt tells the critic to describe the image before reading the brief, so the
observed profile is about the pixels, and then to compare it with the original brief.
When the image was made from a DNA request, the stored result is also compared with the
requested profile (dna.requested_vs_observed).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import dna
from idea_factory.knowledge import dna_store as ds
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "artwork_dna"


@dataclass
class DnaRequest:
    business_id: str
    environment: str
    backend: str
    category: str
    idempotency_key: str
    image: str
    prompt: str
    by: str
    measured: dict[str, Any] = field(default_factory=dict)
    brief_text: str = ""
    artwork_id: str | None = None
    asset_id: str | None = None
    generation_id: str | None = None  # made from a DNA request: compare with it
    model: str | None = None  # the Claude CLI; None = Codex analysis
    effort: str | None = None


def brief_text(brief: dict[str, Any], prompt: str, title: str) -> str:
    """The original creative brief in a few lines (what was asked for)."""
    b = brief or {}
    bits = []
    for key in (
        "description",
        "style",
        "subject",
        "composition",
        "palette_direction",
        "look",
        "emotional_objective",
        "message",
    ):
        v = b.get(key)
        if isinstance(v, str) and v.strip():
            bits.append(f"{key.replace('_', ' ')}: {' '.join(v.split())[:300]}")
    typo = b.get("typography")
    if isinstance(typo, dict) and typo.get("text"):
        bits.append(f"lettering: “{str(typo.get('text'))[:80]}” {typo.get('lettering') or ''}")
    if not bits and prompt:
        bits.append("prompt: " + " ".join(prompt.split())[:900])
    return ("; ".join(bits) or title)[:2500]


def inputs(
    conn: psycopg.Connection,
    business: UUID,
    asset_root: Path,
    *,
    artwork_id: UUID | None = None,
    asset_id: UUID | None = None,
) -> dict[str, Any]:
    """The image, its measurements and the prompt for one artwork or uploaded asset."""
    requested = ""
    generation_id = None
    if artwork_id is not None:
        row = conn.execute(
            """SELECT a.storage_path, w.title, w.brief, w.prompt FROM artwork w
               JOIN asset a ON a.id = w.master_asset_id
               WHERE w.id = %s AND w.business_id = %s""",
            (artwork_id, business),
        ).fetchone()
        if row is None:
            raise LookupError("no such artwork")
        path, title = asset_root / str(row[0]), str(row[1])
        btext = brief_text(dict(row[2] or {}), str(row[3] or ""), title)
        g = conn.execute(
            """SELECT g.id, g.guidance FROM dna_result r
               JOIN dna_generation g ON g.id = r.generation_id
               WHERE r.artwork_id = %s AND r.business_id = %s
               ORDER BY g.created_at DESC LIMIT 1""",
            (artwork_id, business),
        ).fetchone()
        if g is None:
            g = conn.execute(
                """SELECT g.id, g.guidance FROM generation_output o
                   JOIN dna_generation g ON g.run_id = o.run_id
                   WHERE o.artwork_id = %s AND o.business_id = %s LIMIT 1""",
                (artwork_id, business),
            ).fetchone()
        if g is not None:
            generation_id, requested = str(g[0]), str(g[1])
    elif asset_id is not None:
        row = conn.execute(
            "SELECT storage_path, coalesce(nullif(brief, ''), 'uploaded reference') FROM asset "
            "WHERE id = %s AND business_id = %s",
            (asset_id, business),
        ).fetchone()
        if row is None:
            raise LookupError("no such asset")
        path, title, btext = asset_root / str(row[0]), str(row[1]), ""
    else:
        raise LookupError("name an artwork or an asset")
    if not path.is_file():
        raise LookupError(f"the image file is missing on this computer: {path.name}")
    measured = dna.measure(path)
    return {
        "image": str(path),
        "measured": measured,
        "brief_text": btext,
        "generation_id": generation_id,
        "prompt": dna.analysis_prompt(
            title=title, brief_text=btext, measured=measured, requested=requested
        ),
    }


@DBOS.step()
def store_step(req_fields: dict[str, Any], operation_id: str, data: Any) -> dict[str, Any]:
    req = DnaRequest(**req_fields)
    profile = dna.read_analysis(data)
    if profile is None:
        return {"status": "unusable_output"}
    business = UUID(req.business_id)
    art = UUID(req.artwork_id) if req.artwork_id else None
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.transaction():
        op = None
        if operation_id:
            ok = conn.execute(
                "SELECT 1 FROM external_operation WHERE id = %s", (UUID(operation_id),)
            ).fetchone()
            op = UUID(operation_id) if ok else None
        dna_id = ds.insert_dna(
            conn,
            business,
            artwork_id=art,
            asset_id=UUID(req.asset_id) if req.asset_id else None,
            profile=profile,
            measured=req.measured,
            brief_text=req.brief_text,
            backend=req.backend,
            model=req.model,
            by=req.by,
            operation_id=op,
            requested=req.generation_id is not None,
        )
        comparison = None
        if req.generation_id and art is not None:
            g = conn.execute(
                "SELECT requested, keep FROM dna_generation WHERE id = %s",
                (UUID(req.generation_id),),
            ).fetchone()
            if g is not None:
                comparison = dna.requested_vs_observed(dict(g[0]), profile, list(g[1] or []))
                ds.record_result(
                    conn,
                    business,
                    UUID(req.generation_id),
                    art,
                    observed_dna_id=dna_id,
                    comparison=comparison,
                )
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'artwork.dna_analyzed', %s, %s)""",
            (
                req.environment,
                req.by,
                req.artwork_id or req.asset_id,
                Jsonb(
                    {
                        "dna_id": str(dna_id),
                        "backend": req.backend,
                        "operation_id": operation_id,
                        "compared": comparison is not None,
                    }
                ),
            ),
        )
    return {
        "status": "analyzed",
        "dna_id": str(dna_id),
        "summary": profile.get("summary", ""),
        "top": ds.top_traits(profile),
        "comparison": (
            {"followed": comparison["followed"], "deviated": comparison["deviated"]}
            if comparison
            else None
        ),
    }


@DBOS.workflow()
def artwork_dna(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.generation.constraints import extract_json

    req = DnaRequest(**req_fields)
    payload: dict[str, Any] = {
        "prompt": req.prompt,
        "input_images": [req.image],
        "workflow": WORKFLOW,
    }
    if req.model is not None:
        payload.update({"model": req.model, "effort": req.effort})
    else:
        payload["analyze"] = True
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": payload,
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {
            "status": out.get("status"),
            "detail": str(out.get("reason") or out.get("error") or ""),
        }
    result = out["result"]
    data = result.get("structured_output")
    if data is None:
        data = extract_json(str(result.get("text") or ""))
    return store_step(dict(req.__dict__), str(out.get("operation_id") or ""), data)
