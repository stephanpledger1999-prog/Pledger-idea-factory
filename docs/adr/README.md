# Architecture decision records

Each record states a decision, why it was made, and what would make us revisit it.
Status values: **Proposed**, **Accepted** (approved design, not yet built), **Implemented** (built, and its verification items in the acceptance register pass), **Superseded**.
An Accepted record is a design commitment, not evidence that it works.

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-repository-layout-and-languages.md) | Repository layout and languages | Accepted |
| [0003](0003-postgres-system-of-record-and-portability.md) | Postgres as system of record; data ownership and portability | Accepted |
| [0004](0004-durable-workflows-with-dbos.md) | Durable workflows with DBOS | Accepted, pending spike |
| [0005](0005-provider-independence.md) | Provider independence for all external services | Accepted |
| [0006](0006-budget-reservation-and-emergency-stop.md) | Budget reservation, dispatch arming and emergency stop | Accepted |
| [0007](0007-external-operations-and-uncertain-charges.md) | External operations, retries and uncertain charges | Accepted |
| [0008](0008-pipeline-layers-and-capability-classes.md) | Pipeline layers and the four capability classes | Accepted |
| [0009](0009-exploration-lanes-and-automatic-adjustment.md) | Exploration lanes and limits on automatic adjustment | Accepted |
| [0010](0010-autonomous-research-missions.md) | Autonomous research missions | Accepted |
| [0011](0011-environments-and-budgets.md) | Separate development and production environments | Accepted |
| [0012](0012-manufacturing-verification.md) | Manufacturing verification against authoritative sources | Accepted |
| [0013](0013-creative-intelligence-metrics.md) | Creative intelligence metrics and diminishing returns | Accepted |
| [0014](0014-brand-incubation-engine.md) | Brand Development and Incubation Engine | Accepted |
| [0015](0015-owner-business-brand-entity-model.md) | Owner, legal entity, business, brand and product line model | Accepted |
| [0016](0016-execution-backends-and-subscription-execution.md) | Execution backends, subscription-backed Claude Code, and spending categories | Accepted; adapter proof of concept in progress; terms question open |
| [0017](0017-codex-cli-image-backend.md) | OpenAI Codex CLI on a ChatGPT plan as the image backend | Accepted; live factory run pending |
| [0018](0018-creative-studio-artwork-universes-modes.md) | Creative expansion: structural diversity, artwork, universes, modes, adaptations, later pipeline layers | Accepted; live runs in progress |
| [0019](0019-art-versions-and-topic-discovery.md) | Art versions for garments and topic discovery for gym apparel art | Accepted; live run pending |
| [0020](0020-creative-projects-generation-controls.md) | Creative Projects, Generation Control Center, exclusions, artwork-to-brand development | Accepted; live run pending |
| [0021](0021-equipment-registry-and-equipment-driven-generation.md) | Equipment registry, My Equipment, Equipment Selection, manufacturing plans, deterministic compatibility checks, opportunity reports | Accepted; live run pending |
| [0022](0022-notifications-and-new-content-tracking.md) | Notifications, new-content counters and per-person read state | Accepted; live use pending |
| [0023](0023-exclusion-guard-and-remote-sign-in.md) | One exclusion guard for every generation entry point, tighten-only policy for mid-run changes, sign-in before remote access | Accepted; live check pending |
| [0024](0024-local-semantic-similarity-backups-and-file-readiness.md) | Local semantic and image similarity with calibration, owned backups with restore check, production-file readiness | Accepted; PC calibration and drill pending |
| [0025](0025-creative-studio-visual-workspace.md) | Creative Studio visual workspace: designs, versions, Keep/Change/Avoid passes, references with role and strength, product layouts on planned equipment | Accepted; PC acceptance run pending |
| [0026](0026-studio-area-editing-and-product-arrangement.md) | Studio guided flow, area editing through a mask with an outside-pixel check, art and text arranged on products and saved apart from the art | Accepted; PC acceptance run pending |
| [0027](0027-front-and-back-product-showcase.md) | Front + Back showcase: drawn garment maps, saved artwork placed unchanged and lit into the folds, per-side print files and a combined picture | Accepted; PC check pending |
| [0028](0028-layered-artwork-editor.md) | Layered artwork editor (Fabric.js): move, stretch, lasso cut-outs with gap fill, text/SVG/image layers, saved documents whose results are new versions for products and the showcase | Accepted; PC check pending |
| [0029](0029-artwork-color-and-colorways.md) | Artwork Color (Original, Grayscale, Black Ink, White Ink) drawn once for editor, preview and print file; per-side ink with swap; colorways; server checks single-ink print files | Accepted; PC check pending |
| [0030](0030-creative-intelligence-engine.md) | Creative Intelligence Engine: output intents, concept stage with strategies and niche maps, diversity-aware selection, quality modes, vision review separate from production checks, targeted refinement | Accepted; benchmark pending |
| [0031](0031-saved-creative-directions.md) | Saved creative directions, three ways to start, artwork and slogan refined separately, actions beside results, scoped quick feedback | Accepted |
| [0032](0032-artistic-intelligence.md) | Artistic intelligence: knowledge base with sources, artistic pipeline v2 (study, influence-aware concepts, purposeful art direction), observation-based image critique without scores, preserve-aware region fixes, vision check, 12-category v1-vs-v2 benchmark | Accepted; benchmark gate pending |
| [0033](0033-art-direction-settings.md) | Art direction settings: nine interpretation methods (symbolic default), six simple controls saved in directions, separate audience/subject/meaning, art director review that revises weak concepts, image check against the direction, references with per-image picks, direction-scoped feedback, garment-aware front emblem and type behind art | Accepted; PC batch and blind benchmark pending |
| [0034](0034-visual-style-studio.md) | Visual Style Studio: 107-style expandable library in five categories, blending by aspect ownership with influence and a lead style, conflicts with compatible fixes, presets with revisions, favourites, locks, Surprise me, rule-based recommend, styles from an image, custom styles from words, remembered per direction/project/brand/person, restyle a whole version or a selected area | Accepted; sample images and real restyles pending on the PC |
| [0035](0035-artwork-dna.md) | Artwork DNA: image analysis into shares (estimates, with confidence and evidence), independent intensities and pixel measurements; editable DNA with revisions; Generate Using Artwork DNA (keep/change, close/balanced/experimental) with requested-vs-observed checks; blending with conflicts; compare and search; saved styles in the shared style library; project/brand DNA; preference report | Accepted; PC acceptance on real images pending |
| [0038](0038-creative-decision-overhaul.md) | Creative decision overhaul: emotion-first competing concepts (8-12 per piece), ordinary-object guard, blind 100-point image rubric with calibrated target, art director verdicts that recompose or replace, creative ambition levels and eight dials, narrative slogans | Accepted; PC rerun of the weak pieces pending |
| [0039](0039-creative-interpretation.md) | Creative interpretation: audience psychology first, ten interpretation lenses, subject study, wider quality gate, concept boards (12 written, best 6 shown; choose/combine/explore/refine before drawing), natural-language refinement with remembered preferences, brand creative worlds (Shredded Empire first) | Accepted |
