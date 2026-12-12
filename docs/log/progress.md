# Progress log

Newest first. Each entry: date, milestone, what changed, what was verified, what remains.

## 2026-12-10: Art versions and gym topic discovery (ADR 0019)
- Built: migration 0011 (colorway relation, `art_topic`), local colorway versions with black/white previews, Codex redraw for dark tees, topic discovery with rotation scoring, `make-art --topics` with original route by default, gym apparel art mode.
- Verified: 251 tests pass against simulated CLIs.
- Not done: live run on Stephan's PC.

## 2026-12-09: Creative expansion (ADR 0018)
- Built on branch `claude/creative-studio`: structure labels and strategies (0008), artwork library with IP tracking, brand incubation, qualification (0009), adaptations, creative modes, universes, development and review packets (0010), shared asset root.
- Verified: 214 tests pass against simulated Claude Code and Codex CLIs. Live on Stephan's PC: all 576 ideas labelled (500 genuinely distinct, 75 structural repeats); the 10 assets the app had written to its own folder were copied into the shared store.
- Found and fixed while testing: resizing after colour reduction added 129 colours to a 6-colour embroidery file; art runs could render more briefs than asked.
- Not done: live strategy, art, universe and brand runs; dashboard pages for the new entities (Library in progress in the dashboard thread); scheduled runs remain off.

## 2026-12-09: M3 command center app, first version
- Built: FastAPI app in `factory/src/idea_factory/api` (status, controls, ideas with hybrid search, idea detail with claims and provenance, feedback, archive, review queue with weekly capacity and decisions, categories with rename and undo, Creative Studio statuses and image serving, AI execution routes, gates and backend enable, budgets, settings, activity log, metrics, jobs), migration 0007 `review_decision` (append-only, row-level security), and the Next.js interface in `interface/` (static export served by the same app). Windows launcher and desktop shortcut in `scripts/windows/`.
- Verified: 14 new API tests against a real database (local-only request checks, operator check, stop and resume, jobs refused while stopped, search, review capacity and decisions, theme undo, asset path traversal refused, routes and gates, budgets, metrics, job runner). Interface type check and build pass; screens checked by hand in a browser against a seeded database.
- Not done: sign-in (F-02), automated browser tests, lanes and schedules settings, studio editing, knowledge graph, Brand Incubator. See known-limitations.md.

## 2026-12-09: 500-idea live run with emergency stop (V-10)
- Stephan's PC, Claude Max subscription, 50 calls of 10 ideas: 500 new ideas (576 total) in 76 minutes; no usage-limit messages, gate pauses, validation failures or errors.
- Emergency stop at 250 new ideas: the call armed before the stop finished and stored its ideas (as ADR 0006 intends); no operation was created or armed after it; the process exited cleanly 2m21s later; 0 rows left armed, uncertain or reserved. Resume then finished the remaining 240.
- Report: 574 of 576 distinct (2 variants, 0 near-duplicates); 14 themes, none under 3 ideas, 0% unsorted; product type x occasion coverage 82% (from 51%); mean pairwise distance 0.568 (from 0.552); $0 metered, $7.27 API-equivalent.
- Search spot checks: "church" top 10 all relevant; "memorial gift" top 4 relevant, 5th off-topic (hashing embedder; a semantic model is still pending).
- Not verified yet: valuable-discovery rate, category audit (V-03, V-05), duplicate-detection recall (V-04, V-06).

## 2026-12-09: Codex image backend (ADR 0017)
- Proof of concept on Stephan's PC: `codex exec` with `$imagegen` makes images headless on his ChatGPT plan; edits with `-i` work.
- Built: Codex adapter (API keys stripped from its environment, ChatGPT sign-in checked before every run, limit and sign-in detection that pauses the queue, timeout stop, per-run logs), migration 0006 asset store with lineage, `visual_concept` workflow for concepts and edits, commands `authorize-codex`, `visualize`, `edit-asset`, `assets`.
- Verified: 166 tests pass locally (16 new), against a simulated Codex CLI: key stripping, API-key sign-in refused before any run, limit closes the gate and later runs wait without calling Codex, edits link to their parent, $0 settled per image.
- Live run on Stephan's PC: 3 mockups (47 to 67 s, about 52k input tokens each) and 1 edit (88 s, 86k tokens); all matched their ideas, text spelled correctly; no limit messages. The edit saved an unchanged intermediate render as well as the final image, so the provider now keeps only the newest image and lists the others as discarded intermediates.
- Not verified yet: Windows timeout path, wording of real limit messages.

## 2026-12-09: M2 slice pieces in place
- Themes (create from suggestions, rename, merge, undo, history), embeddings with near-duplicate and variant detection, relationship edges, hybrid search with filters (10,000 ideas: p95 65 ms locally), slice metrics report, and a command line (`python -m idea_factory.cli`) for setup, authorizing the subscription backend, generating, searching, reporting, stopping and resuming.
- Verified: 145 tests pass locally, including the command line end to end against the simulated Claude Code CLI.
- Found: the cloud container cannot download embedding models (network policy), so semantic quality is measured on Stephan's PC later.
- Not verified yet: any live generation; V-04 recall, V-06 recall benchmark, human audits (V-03, V-05), V-07 visuals, V-08 reconciliation.

## 2026-12-09: M2 started: idea records and validated generation
- Migration 0005: ideas with append-only versions and claims, the five provenance classes enforced by database checks, layer events, feedback, generation failures, facets, themes with change log, relationship edges, embeddings (pgvector), row-level security on all of them.
- Raw discovery workflow on durable dispatch: constraint card prompt (versioned), JSON schema passed to the backend, per-item validation with pydantic, retries on unusable output, idempotent storing per operation.
- Decision: generation runs without tools, so the model may only make assumption, speculation or estimate claims; `sourced` and `verified` are excluded from its output contract.
- Verified: 129 tests pass locally.
- Not verified yet: a live generation run on the subscription backend (needs Stephan's PC), V-02 50-idea inspection.

## 2026-12-09: M1 safety core complete (except load and nightly items)
- Claude Code subscription backend wired into durable dispatch: success costs $0 against metered budgets; usage limits and timeouts defer the work with nothing charged; overage marks the call uncertain and never retries.
- G-03 passing: nothing is sent without a committed arm (database unreachable, cancelled operation).
- G-10 passing: development processes refuse production variables and production-marked databases.
- G-11 passing: attempt cap holds across crash recovery; every attempt is a ledger row.
- Verified: 89 tests pass locally; mypy strict and ruff clean.
- Not verified yet: 200-worker load (needs pooling), nightly long trials, Windows timeout path, sign-in expiry alert.

## 2026-12-09: M1 safety core (most of it)
- Schema v1 (migrations 0001 to 0004): tenancy with row-level security, control state, budgets, external operations, spending categories, backend authorization, routing, shared usage gate.
- Reservation ledger and controls. G-08 found that emergency stop waited behind every reserver queued on a busy budget row, and hung with 80 workers. Fixed by locking control_state last (ADR 0006 revised). p99 is now 16 ms.
- Per-workflow routing: never uses an unauthorized or paid backend automatically; work waits instead (E-12). The usage gate is now shared through Postgres (E-11).
- DBOS spike: durable dispatch with crash recovery at five kill points (G-05, G-06) and controls checked at each step (G-09). Found and fixed a way the ledger could commit outside DBOS's exactly-once record.
- Verified: 74 tests pass locally (unit, integration, concurrency, property, fault injection).
- Not verified yet: G-03, G-10, G-11 complete, 200-worker load, Windows timeout path.

## 2026-12-09: Real subscription smoke test passed (E-10)
- Ran `scripts/claude_cli_smoke.py` on Stephan's Windows 11 PC through Remote Control, after he signed in the CLI with `claude auth login` himself. Claude Code 2.1.280, Claude Max plan.
- Both calls succeeded with `apiKeySource: none`; overage disabled on the account (`out_of_credits`); five-hour 14%, weekly 19% utilization at the time.
- Found: utilization is reported under `rate_limit_info.unifiedWindows`, not at the top level. Adapter and gate fixed to read every window; 2 new tests. Child processes now set `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`.
- Found: about 9.5k cached system-prompt tokens per call; batching needed (technical debt).

## 2026-12-09: Subscription-backed execution (ADR 0016) and proof of concept
- Stephan approved the $200 ceiling incl. $25 brand budget, review capacity 10/week, and asked for subscription-backed Claude Code execution with multiple backends.
- Researched Anthropic's current terms and Claude Code docs; findings and limits in ADR 0016.
- Built `adapters/claude_cli`: locked-down headless CLI runner, stream-json parser, usage gate (hard limit, headroom, overage stop, auto-resume), credential safety checks, timeouts, cancellation, concurrency limit, per-run logs.
- Verified: 22 contract and unit tests against a simulated CLI and recorded real CLI 2.1.340 output (unauthenticated, no model call). Ruff, mypy strict clean.
- Not verified: behavior with a real subscription sign-in (needs Stephan's machine, A-14); Windows process handling; whether unattended use is permitted (A-15).

## 2026-12-09: M0 tooling
- Added `factory/` Python 3.12 project (uv, locked): ruff, mypy strict, pytest, pytest-cov, Hypothesis, psycopg. Package `idea_factory` is a skeleton with no functionality.
- Added `infra/dev/db.sh` (local PostgreSQL 16 + pgvector without Docker) and `scripts/cloud-env-setup.sh` (setup script for the cloud environment).
- Added GitHub Actions CI: lint, format, mypy, tests against a pgvector/pgvector:pg16 service; gitleaks secret scan. Never runs `live` tests.
- Verified locally: ruff, format and mypy clean; 3 tests pass (package import, Postgres major version 16, pgvector distance query).
- Verified on GitHub: CI run 48329455057 on dd444ea green (factory job and secret scan).
- Not yet verified: whether the cloud environment's setup script matches `scripts/cloud-env-setup.sh`.
- New dependencies (all free, open source): ruff, mypy, pytest, pytest-cov, hypothesis, psycopg[binary], hatchling.

## 2026-12-09: Repository connected (A-01 done)
- Stephan created the private repo `stephanpledger1999-prog/Pledger-idea-factory`; M0 and brand-design commits pushed to `main`.
- Verified: `git push` succeeded. Still no functional code.
- Next: M0 tooling (uv, ruff, mypy, pytest), dev Postgres+pgvector setup script, CI. A-02 still open.

## 2026-12-09: Brand Incubation Engine added to the plan
- New ADRs 0014 (brand engine) and 0015 (owner, legal entity, business, brand, product line model).
- Milestones: brand track BR-1 to BR-5 alongside Phases 2 to 6; only tenancy keys enter M1, so the first Idea Factory release is not delayed.
- Acceptance register: T-01 to T-03 and B-01 to B-12 added. Metrics: brand indicators added.
- Proposed $25 monthly brand budget from BR-1 onward, within the $200 ceiling; awaiting approval.
- GitHub repository authorized by Stephan, but this session cannot create repositories; Stephan needs to create an empty private repo and add it to the project.
- Verified: nothing functional; still no code.

## 2026-12-09: M0 project setup started
- Architecture approved by Stephan (revision 2), with final requirements: four capability classes, research missions, creative intelligence metrics, early vertical slice, engineering safeguards, provider independence, development authorization for Phase 1 foundations.
- Development environment inspected (see `docs/environment.md`). pgvector installed in the session container.
- Repository skeleton created locally (not yet pushed; awaiting A-01).
- Written: ADRs 0001 to 0013, milestones, testing standards, acceptance register, metrics definitions, dependencies list, known limitations.
- Verified: nothing functional; no code yet.
- Next: Stephan's review of these documents and authorizations A-01 and A-02; then M0 tooling and CI, then M1.

## 2026-12-10: Creative Projects, Generation Control Center, exclusions, artwork-to-brand
- Built (ADR 0020, migration 0013): projects on the existing collections with reference roles and uploads; creative profiles that look at the images; creative-area taxonomy; include/exclude rules at global, project, mode and brand scope with conflicts reported; enforcement before, during and after generation with quarantine; recorded runs with lineage; presets with authorized schedules; concept actions; Develop into a brand with name screening; pages for all of it.
- Verified: 318 Python tests and 26 browser tests pass against simulated Claude and Codex CLIs. Not yet verified live on Stephan's PC.


## 2026-12-10: Equipment registry and equipment-driven generation
- Built (ADR 0021, migration 0016): equipment taxonomy (26 categories, about 110 types) in the creative-area tree; 10 sourced machine profiles with evidence per specification; 38 processes, 49 materials and 93 material rules; My Equipment (person-only); machine, manufacturer, category and type rules at every scope; Equipment Selection with eight strategies and presets in the Generation Control Center; manufacturing plans checked deterministically; strict holds; artwork readiness levels; production authorization guard; opportunity reports; research proposals; the /equipment dashboard and brand/project equipment cards.
- Verified against simulated CLIs: equipment end-to-end tests for acceptance criteria 1-14, API tests and browser tests. Not yet verified live on Stephan's PC.
## 2026-12-10: Real-time notifications and new-content tracking
- Built (ADR 0022, migration 0015): DB triggers that announce only committed content, grouped and deduplicated notifications, per-person read state for Stephan and Dani, sidebar counters, bell, Notification Center with bulk read, grouping, summaries, preferences and follow/mute, "New" marks and filters on every library, live updates by Server-Sent Events.
- Verified: 355 Python tests (15 for notifications) and 28 browser tests pass. Not yet verified live on Stephan's PC.

## 2026-12-11: Business ideas on selected equipment
- Business opportunities generated with equipment selected (any strategy except future/unrestricted exploration) use the new `equipment_business` strategy: sellable product lines, collections and services for a clear buyer, made only with the selected machines and add-ons; no invented tools. Each idea must include an `offer` (buyers, design direction, items with the design and the machine or add-on for each, optional services); ideas without one are rejected and retried. Facet value stays `new_opportunity` (no migration). Prompt version raw-discovery-v5.
- Idea page shows "What we'd sell" and the idea's checked manufacturing plan.
- scripts/equipment/add_xtool_o1_planned.py registers Stephan's planned xTool O1 Omni DT+UV Print and Press Deluxe setup (O1, OR1, LM1, RF1, WonderPress, Craft Oven Module) as Planned with sourced/estimate specs and the preset "xTool O1 Print and Press (planned)". Applied on the PC 2026-12-11.

## 2026-12-12: Artistic intelligence, Build 1 (ADR 0032)
- Built (migration 0026): artistic knowledge base (about 150 entries with reasons, 95 cited sources, typed relations, usage records; Library → Art knowledge to read, edit, review and retire); artistic pipeline v2 (creative study of the request and the relevant knowledge, influence-aware concepts reviewed by a panel of specialist lenses, art direction where every decision states its purpose, observation-based critique of the rendered image across 11 dimensions with no overall score, region fixes from the critic's box that keep every pixel outside it, fix check before a revision is kept); "Why it works" on artwork; Claude image input in the CLI runner plus a vision check that must pass before Claude may critique; Settings → Creative pipeline; pin/avoid knowledge in Advanced; 12-category v1-vs-v2 benchmark with one judge and counts instead of scores.
- Verified in the cloud container against simulated Claude and Codex CLIs only. Not yet run on real artwork: the PC benchmark with blind votes is the gate.

## 2026-12-12: Art direction overhaul (ADR 0033)
- Built (migration 0027): structured art direction read by every pipeline v2 stage (nine interpretation methods rotated per batch with symbolic as the default; six controls for interpretation, maturity, intensity, detail, gym imagery and anime influence; audience, subject and meaning kept apart; looks to avoid; garment layout); art director checks on every concept with a revision call for selected concepts that fail literalness, cartoon traits, maturity or preference fit; image check of the finished piece against the direction; reference uploads with per-image trait picks and a reference study job; eleven new feedback tags and a direction scope; Anime Gym Streetwear updated to a mature seinen / dark fantasy ink look; front emblem paired with a back piece and type behind art in the showcase; eight new knowledge entries.
- Verified in the cloud container against simulated Claude and Codex CLIs only. Not yet run on real artwork.
- Fixed: Codex image critiques were all rejected on the PC (its JSON shapes differ from the strict models; no schema enforcement for Codex). Prompts now spell out the shape and a lenient reader maps the variants (v1 review, critique v2, reference study).

## 2026-12-12: Visual Style Studio
- Built (ADR 0034, migration 0028): a 107-style expandable library (styles, media, tattoo styles, textures, colour treatments) with beginner descriptions and swatches; blending by aspect ownership with influence sliders and a lead style; conflicts with compatible swaps; presets with revisions, favourites, locks, Surprise me, rule-based recommend; styles read from an uploaded image and sample images as Codex jobs; custom styles from plain words; styles remembered per direction, project, brand and person; restyling a Studio version or a selected area with the original kept. The style panel is in Create, the direction editor, the Studio and a Library tab.
- Verified: new unit, integration and browser tests pass against simulated CLIs. Not yet run on real artwork.
