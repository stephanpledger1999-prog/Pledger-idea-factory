# ADR 0002: Repository layout and languages

- Status: Accepted
- Date: 2026-12-09

## Decision
One repository (monorepo) with:

- `factory/`: Python 3.12 (pinned with `uv`), FastAPI API, DBOS workflows, gateway, knowledge, studio. Typed with Pydantic and checked with mypy in strict mode for core modules.
- `interface/`: Next.js + TypeScript, Tailwind, shadcn/ui. API types generated from the factory's OpenAPI schema.
- `infra/`: local development environment and, later, deployment configuration.
- `docs/`: decisions, plans, registers, logs.

Planned Python package layout (created only when each module is built):

```
factory/src/idea_factory/
  core/          ideas, claims, versions, layers, lifecycle state machine
  knowledge/     facets, themes, graph, embeddings, categorization, retrieval
  generation/    strategies, constraint cards, lanes, novelty, diversity map
  evaluation/    gates, rubrics, judges, calibration
  research/      research missions and the bounded research agent
  studio/        visual briefs, provider routing, preparation, mockups, visual checks
  capabilities/  equipment, processes, materials, capability classes, suppliers, safety rules
  brands/        brand records, brand lifecycle, identity systems, collections, portfolio, screening
  tenancy/       owner, legal entities, businesses, brand ownership, sharing grants (ADR 0015)
  commerce/      products, sales, clients, partners (Phase 6)
  ops/           planner, gateway, budget ledger, external operations, controls, settings, audit
  metrics/       creative intelligence indicators
  adapters/      provider adapters (LLM, embeddings, image, storage)
  api/           FastAPI routers
factory/migrations/   SQL migrations
factory/tests/        unit, integration, concurrency, fault-injection, contract
```

Business-specific content (Pledger's profile, brand rules, seed constraint sets, prompts tuned to the brand) lives under `factory/business_packs/pledger_customs/` as data and versioned files, never as code branches.

## Why
Python has the strongest ecosystem for model SDKs, clustering and image processing; TypeScript gives the best interface tooling. Python 3.12 rather than 3.13 because some scientific and ML dependencies lag the newest interpreter; revisit once all dependencies publish 3.13 wheels.
