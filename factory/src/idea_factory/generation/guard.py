"""One exclusion guard for every direct generation command (ADR 0023).

The Generation Control Center, presets, projects and autonomous expansion run through the
run engine, which records a run, resolves every scope's rules and screens each output.
The older direct commands (`generate`, `make-art`, `create-universe`, `incubate-brand`,
`develop`, `adapt`, `versions`, `visualize`, `edit-asset`, `discover-topics`) call the
workflows themselves; this module gives all of them the same protection:

- **Start.** When any global or mode exclusion is active, the command is recorded as a
  run (`origin = 'manual'`, requested by "command line") so its outputs are screened by
  the same layers as an engine run (keyword, semantic, visual). A run the exclusions make
  impossible is refused before any call.
- **During.** The run's rules are re-read at every check (`runs.run_rules` merges the
  persistent exclusions active *now*), so an exclusion added while a command runs applies
  to everything not yet checked. Multi-batch commands (`generate`) call
  `CommandGuard.refresh()` between batches: when the first exclusion appears mid-command,
  a run is recorded then and every idea this command already stored is screened too.
- **After.** Single-call commands (art, universe, brand) whose only call was already under
  way when the first exclusion appeared cannot be screened by the workflow; `hold_late`
  holds what they made, with a recorded reason, when that exclusion is strict (fail
  closed), and runs the keyword check when it is soft.
- **Sources.** Commands that build on existing work (variations, adaptations, development,
  visuals, edits) refuse a held source, and re-check its text against the exclusions as
  they are now, so work made before an exclusion existed is not extended after it.

Policy for changes during a run: tighten only. Exclusions added after a run started apply
to the rest of it; exclusions lifted after it started keep applying until it ends. Stored
configurations (presets, projects, run settings) can never lift a persistent exclusion,
because exceptions only lift exclusions of the same or a lower scope.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import psycopg

from idea_factory.generation import constraints as cs

GUARD_SCOPES = ("global", "mode")


class Blocked(Exception):
    """The command must not run: its message says why."""


def active_exclusions(conn: psycopg.Connection, business: UUID, mode: str | None) -> list[str]:
    """Ids of the persistent exclusions that apply to a direct command in `mode` now."""
    rows = conn.execute(
        """SELECT id FROM area_rule WHERE business_id = %s AND effect = 'exclude'
             AND (state = 'active' OR (suspended_until IS NOT NULL AND suspended_until <= now()))
             AND (scope = 'global' OR (scope = 'mode' AND scope_ref = %s))""",
        (business, mode or ""),
    ).fetchall()
    return [str(r[0]) for r in rows]


@dataclass
class CommandGuard:
    conn: psycopg.Connection
    business: UUID
    output_type: str
    count: int
    mode: str
    job_id: str | None = None
    run_id: str | None = None
    visual: bool = False
    late: bool = False  # the run was recorded after the command had started
    started_with: list[str] = field(default_factory=list)
    heartbeat: Any = None  # run_health.Heartbeat while the run is marked running

    @classmethod
    def start(
        cls,
        conn: psycopg.Connection,
        business: UUID,
        output_type: str,
        count: int,
        mode: str,
        *,
        job_id: str | None = None,
    ) -> CommandGuard:
        g = cls(conn, business, output_type, max(1, count), mode, job_id)
        g.started_with = active_exclusions(conn, business, mode)
        if g.started_with:
            g._record()
        return g

    def _record(self) -> None:
        from idea_factory.generation.runs import GenerationConfig, create_run, run_constraints

        cfg = GenerationConfig.model_validate(
            {
                "output_types": [self.output_type],
                # The run engine caps one run at 40; a direct command makes its total in
                # batches, so record a valid quantity (the summary has the real counts).
                "quantity": min(self.count, 40),
                "mode_name": self.mode,
                "auto_categorize": False,
            }
        )
        prep = create_run(self.conn, self.business, cfg, requested_by="command line")
        if prep.status == "blocked":
            raise Blocked(f"blocked by exclusions (run {prep.run_id})")
        self.conn.execute(
            "UPDATE generation_run SET status = 'running', started_at = now(), job_id = %s "
            "WHERE id = %s",
            (self.job_id, prep.run_id),
        )
        self.run_id = str(prep.run_id)
        # Liveness for the app's abandoned-run sweep (migration 0017, run_health): without
        # it a recorded command run is settled as abandoned after STALE_AFTER.
        from idea_factory.generation.run_health import Heartbeat

        self.heartbeat = Heartbeat(self.conn, prep.run_id).__enter__()
        _, eff = run_constraints(self.conn, prep.run_id)
        self.visual = any(r["strength"] == "strict" for r in eff.excluded_roots()) or any(
            k["strength"] == "strict" for k in eff.keywords
        )

    def refresh(self) -> bool:
        """Between batches: record the run now if the first exclusion appeared mid-command.
        Returns True when that happened (the caller screens what it already made)."""
        if self.run_id is not None:
            return False
        if not active_exclusions(self.conn, self.business, self.mode):
            return False
        self._record()
        self.late = True
        return True

    def direction(self) -> str:
        """The exclusions written into the prompt (empty without a run)."""
        if self.run_id is None:
            return ""
        from idea_factory.generation.runs import run_constraints

        tax, eff = run_constraints(self.conn, UUID(self.run_id))
        return cs.exclusion_direction(tax, eff)

    def close(self, result: dict[str, Any]) -> None:
        if self.run_id is None:
            return
        import json

        from psycopg.types.json import Jsonb

        status = "done" if result.get("status") == "done" else "partial"
        if result.get("status") == "excluded" or str(result.get("status", "")).startswith(
            "evaluation_"
        ):
            status = "failed"
        self.conn.execute(
            """UPDATE generation_run SET status = %s, finished_at = now(), summary = %s
               WHERE id = %s""",
            (status, Jsonb(json.loads(json.dumps(result, default=str))), UUID(self.run_id)),
        )
        if self.heartbeat is not None:
            self.heartbeat.__exit__(None, None, None)
            self.heartbeat = None

    # Single-call commands --------------------------------------------------------------

    def hold_late(
        self,
        kind: str,
        items: list[tuple[UUID, str, str]],
        extra: dict[str, list[tuple[UUID, str, str]]] | None = None,
    ) -> list[UUID]:
        """After a single-call command that started without exclusions: if exclusions are
        active now, check what it made. A strict one holds every output (the semantic and
        visual checks never ran on it); a soft one holds only keyword matches.
        `items` are (id, title, text) of `kind`; `extra` adds outputs of other kinds (a
        brand's logos and product artwork). Returns the ids held."""
        groups = [(kind, items), *(extra or {}).items()]
        if self.run_id is not None or not any(g for _, g in groups):
            return []
        if not active_exclusions(self.conn, self.business, self.mode):
            return []
        self._record()
        self.late = True
        return self._check_late(groups, unchecked_strict=True)

    def finish(
        self,
        result: dict[str, Any],
        kind: str,
        items: list[tuple[UUID, str, str]],
        extra: dict[str, list[tuple[UUID, str, str]]] | None = None,
    ) -> list[UUID]:
        """End a single-call command. Without a run: `hold_late`. With one that started
        without a strict exclusion (so its outputs skipped the visual check), a strict
        exclusion added meanwhile holds every output; otherwise the run just closes."""
        if self.run_id is None:
            return self.hold_late(kind, items, extra)
        groups = [(kind, items), *(extra or {}).items()]
        if not self.visual and any(g for _, g in groups):
            from idea_factory.generation.runs import run_constraints

            _, eff = run_constraints(self.conn, UUID(self.run_id))
            if any(r["strength"] == "strict" for r in eff.excluded_roots()) or any(
                k["strength"] == "strict" for k in eff.keywords
            ):
                return self._check_late(groups, unchecked_strict=True, result=result)
        self.close(result)
        return []

    def _check_late(
        self,
        groups: list[tuple[str, list[tuple[UUID, str, str]]]],
        *,
        unchecked_strict: bool,
        result: dict[str, Any] | None = None,
    ) -> list[UUID]:
        assert self.run_id is not None  # noqa: S101
        from idea_factory.generation.runs import run_constraints

        run = UUID(self.run_id)
        tax, eff = run_constraints(self.conn, run)
        strict = [r["area"] for r in eff.excluded_roots() if r["strength"] == "strict"] + [
            k["keyword"] for k in eff.keywords if k["strength"] == "strict"
        ]
        held: list[UUID] = []
        for item_kind, item_id, title, text in (
            (k, *item) for k, group in groups for item in group
        ):
            hits = cs.keyword_hits(tax, eff, f"{title} {text}")
            if strict and unchecked_strict:
                rule = {"rule": strict[0], "strength": "strict", "late": True}
                detail = (
                    "a strict exclusion was added while this command ran, after its checks; "
                    "held until a person checks it"
                )
            elif hits:
                rule = {"rule": _label(hits[0]), **hits[0], "late": True}
                detail = f"matches {_label(hits[0])} (exclusion added while this ran)"
            else:
                continue
            _hold(self.conn, self.business, run, item_kind, item_id, title, rule, detail)
            held.append(item_id)
        summary = dict(result or {})
        if held:
            summary.update(status="excluded", held=[str(h) for h in held])
        else:
            summary.setdefault("status", "done")
        self.close(summary)
        return held


def _hold(
    conn: psycopg.Connection,
    business: UUID,
    run_id: UUID | None,
    kind: str,
    item_id: UUID,
    title: str,
    rule: dict[str, Any],
    detail: str,
) -> None:
    ids = {"artwork": "artwork_id", "idea": "idea_id", "asset": "asset_id", "brand": "brand_id"}
    arg = {ids[kind]: item_id} if kind in ids else {}
    cs.record_violation(
        conn,
        business=business,
        run_id=run_id,
        subject=title,
        rule=rule,
        stage="keyword",
        severity="core",
        detail=detail,
        action="quarantined",
        **{k: v for k, v in arg.items() if k != "brand_id"},
    )
    if kind == "universe":
        conn.execute("UPDATE universe SET status = 'quarantined' WHERE id = %s", (item_id,))
    else:
        cs.quarantine(conn, **arg)


def _label(hit: dict[str, str]) -> str:
    return hit.get("area") or hit.get("keyword") or hit.get("term", "")


# Sources --------------------------------------------------------------------------------

_SOURCE_SQL = {
    "artwork": """SELECT w.business_id, w.title, concat_ws(' ', w.title, w.description,
                         w.style, w.subject), w.status = 'quarantined'
                  FROM artwork w WHERE w.id = %s""",
    "idea": """SELECT i.business_id, v.title, concat_ws(' ', v.title, v.summary, v.body::text),
                      i.status = 'quarantined'
               FROM idea i JOIN idea_version v ON v.idea_id = i.id
                AND v.version = i.current_version WHERE i.id = %s""",
    "asset": """SELECT a.business_id, a.storage_path, concat_ws(' ', a.brief, a.prompt),
                       a.status = 'quarantined'
                FROM asset a WHERE a.id = %s""",
}


def check_source(
    conn: psycopg.Connection, kind: str, item_id: UUID, *, action: str, mode: str | None = None
) -> None:
    """Refuse to build on a held source, or on one that matches a strict exclusion now
    (global, or scoped to `mode`, the creative mode the command works in).
    Raises Blocked with the reason; records the finding."""
    row = conn.execute(_SOURCE_SQL[kind], (item_id,)).fetchone()
    if row is None:
        return
    business, title, text, held = row
    if held:
        raise Blocked(f"{title!r} is held by an exclusion; release it first to {action}")
    if not active_exclusions(conn, business, mode):
        return
    from idea_factory.generation.runs import GenerationConfig, resolve_config

    cfg = GenerationConfig.model_validate({"mode_name": mode} if mode else {})
    tax, _, eff = resolve_config(conn, business, cfg)
    strict = [h for h in cs.keyword_hits(tax, eff, text or "") if h["strength"] == "strict"]
    if not strict:
        return
    cs.record_violation(
        conn,
        business=business,
        run_id=None,
        subject=str(title),
        rule={"rule": _label(strict[0]), **strict[0], "source": kind},
        stage="keyword",
        severity="core",
        detail=f"source matches a strict exclusion now; refused to {action}",
        action="blocked_run",
        **({f"{kind}_id": item_id} if kind in ("artwork", "idea", "asset") else {}),
    )
    raise Blocked(f"{title!r} matches the strict exclusion {_label(strict[0])!r}; not used")


def screen_ideas(
    conn: psycopg.Connection,
    env: str,
    run_id: str,
    ids: list[UUID],
    *,
    backend: str,
    model: str,
    effort: str | None,
    key_prefix: str,
) -> dict[str, Any]:
    """Screen ideas a direct command stored, exactly as the run engine screens its own:
    keyword layer, then the semantic check; unchecked ideas are held (fail closed)."""
    from pathlib import Path

    from idea_factory.generation import run_engine as re_
    from idea_factory.generation.runs import GenerationConfig

    row = conn.execute(
        "SELECT business_id, config FROM generation_run WHERE id = %s", (UUID(run_id),)
    ).fetchone()
    assert row is not None  # noqa: S101
    rt = re_.Runtime(
        conn=conn,
        env=env,
        business=row[0],
        asset_root=Path("."),
        reasoning=re_.Target(backend, model, effort),
        image=None,
        business_profile="",
        key_prefix=key_prefix,
    )
    st = re_.RunState(
        run_id=UUID(run_id),
        cfg=GenerationConfig.model_validate(row[1]),
        project_id=None,
        action=None,
    )
    out = re_.screen_ideas(rt, st, ids, "ideas")
    out["calls"] = rt.calls_used
    return out
