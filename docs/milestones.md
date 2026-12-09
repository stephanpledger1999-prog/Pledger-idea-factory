# Implementation milestones

Estimates are planning guesses, not commitments; each is revised at the end of the previous milestone from demonstrated progress. A milestone is complete only when its exit criteria pass in the [acceptance register](acceptance-register.md) and Stephan signs off.

The sequence validates the core concept early: a thin but real end-to-end **vertical slice** (M2) runs before the rest of Phase 1 is finished, with only the safety controls the slice needs built first (M1).

| Milestone | Scope | Paid services needed | Estimate | Exit criteria |
| --- | --- | --- | --- | --- |
| M0 Project setup | Environment inspection, repository, ADRs, standards, registers, logs, dependency list; tooling (uv, ruff, mypy, pytest), local Postgres + pgvector setup script, CI that runs lint and tests | None | Under 1 week | Documents reviewed by Stephan; repository created (needs authorization A-01); CI green on the empty project |
| M1 Safety core | Schema v1 for operations (control state, budgets, reservations, external operations, price table, settings, audit log); reserve, arm, settle and sweeper; emergency stop, pause, stop; gateway interface with mock adapters; DBOS integration spike; fault-injection and concurrency harness | None (mock providers only) | 2 to 3 weeks | G-01 to G-09 pass against mock providers |
| M2 Vertical slice | Idea schema with versions and provenance claims; generation with structured output validation; facets and basic emergent themes; duplicate detection; relationship edges; hybrid semantic and keyword search; basic visual concept for a sample of ideas; usage and cost tracking; first metrics (generated vs distinct, duplication, category audit, retrieval benchmark); minimal command-line and read-only web views | Development LLM key and small image budget (A-02, A-03) | 2 to 3 weeks | V-01 to V-10 pass; a written slice report states which architectural assumptions held and which did not |
| M3 Phase 1 completion | Owned backup and restore onto plain Postgres; authentication; settings, status page and control screens; secret handling; production environment design (not activated); full CI | None, until production is authorized | 2 weeks | F-01 to F-08 pass |
| Phase 2 onward | Planned in detail after the M2 slice report | | | |

## What the vertical slice deliberately leaves out
Planner autonomy, research missions, lanes beyond a fixed split, theme restructuring beyond create and merge, the full visual pipeline, evaluation judges beyond a basic score, any interface beyond read-only views, and any production hosting. These are later milestones; the slice exists to test whether the core pieces work together.
