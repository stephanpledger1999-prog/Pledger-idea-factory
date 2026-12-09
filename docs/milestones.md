# Implementation milestones

Estimates are planning guesses, not commitments; each is revised at the end of the previous milestone from demonstrated progress. A milestone is complete only when its exit criteria pass in the [acceptance register](acceptance-register.md) and Stephan signs off.

The sequence validates the core concept early: a thin but real end-to-end **vertical slice** (M2) runs before the rest of Phase 1 is finished, with only the safety controls the slice needs built first (M1).

| Milestone | Scope | Paid services needed | Estimate | Exit criteria |
| --- | --- | --- | --- | --- |
| M0 Project setup | Environment inspection, repository, ADRs, standards, registers, logs, dependency list; tooling (uv, ruff, mypy, pytest), local Postgres + pgvector setup script, CI that runs lint and tests | None | Under 1 week | Documents reviewed by Stephan; repository created (needs authorization A-01); CI green on the empty project |
| M1 Safety core | Schema v1 for tenancy (workspace, businesses, brands as owners of data, sharing grants; ADR 0015) and operations (control state, budgets, reservations, external operations, price table, settings, audit log); reserve, arm, settle and sweeper; emergency stop, pause, stop; gateway interface with mock adapters; subscription-backed Claude Code CLI adapter, usage gate and per-workflow routing (ADR 0016); DBOS integration spike; fault-injection and concurrency harness | None (mock providers only) | 2 to 3 weeks | G-01 to G-09 pass against mock providers |
| M2 Vertical slice | Idea schema with versions and provenance claims; generation with structured output validation; facets and basic emergent themes; duplicate detection; relationship edges; hybrid semantic and keyword search; basic visual concept for a sample of ideas; usage and cost tracking; first metrics (generated vs distinct, duplication, category audit, retrieval benchmark); minimal command-line and read-only web views | Development LLM key and small image budget (A-02, A-03) | 2 to 3 weeks | V-01 to V-10 pass; a written slice report states which architectural assumptions held and which did not |
| M3 Phase 1 completion | Owned backup and restore onto plain Postgres; authentication; settings, status page and control screens, including AI Execution and Provider Management (ADR 0016); secret handling; production environment design (not activated); full CI | None, until production is authorized | 2 weeks | F-01 to F-08 pass |
| Phase 2 onward | Planned in detail after the M2 slice report | | | |

## Brand Incubation Engine track (ADR 0014)
The brand engine is built **on top of** each phase's components, so it adds work after the first functional release instead of delaying it. Only its data-model keys (ADR 0015) enter M1, because they are cheap now and costly to retrofit.

| Brand milestone | Runs alongside | Scope | Depends on |
| --- | --- | --- | --- |
| BR-1 Brand concepts | After Phase 2 release | Brand discovery and concept generation, brand records with provenance, categorization into industries and markets (emergent), brand rubric and swap test, dormancy, Brand Incubator list and profile views | Phase 2 knowledge and generation |
| BR-2 Brand identity | With Phase 3 | Brand profiles in the Studio, logo, type, palette, pattern, packaging and label directions with versions, distinctness checks, generated brand guidelines | Creative Studio |
| BR-3 Brand commercial case | With Phase 4 | Collections linked to brands with costing and margins, commercial evaluation, preliminary trademark, domain and username screening, feasibility across capability classes including outsourced | Evaluation, capabilities |
| BR-4 Brand portfolio intelligence | With Phase 5 | Idea-to-brand and cluster-to-brand detection, overlap detection, expansion proposals, capability-unlock re-evaluation of dormant brands, brand comparison | Advanced knowledge |
| BR-5 Validation and graduation | With Phase 6 | Market validation plans (public tests need authorization), launch readiness, graduation of a brand into its own business profile, sharing grants | Commercial intelligence |

Brand work has its own budget line. Proposed starting allocation inside the $200 ceiling, once BR-1 starts: **$25 a month**, funded by reducing raw discovery from $30 to $25, development from $40 to $35, and the reserve from $15 to $10. Subject to Stephan's approval; until BR-1 starts, the original allocation stands.

## What the vertical slice deliberately leaves out
Brand engine features (only its schema keys are present), planner autonomy, research missions, lanes beyond a fixed split, theme restructuring beyond create and merge, the full visual pipeline, evaluation judges beyond a basic score, any interface beyond read-only views, and any production hosting. These are later milestones; the slice exists to test whether the core pieces work together.
