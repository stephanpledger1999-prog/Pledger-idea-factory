# ADR 0025: Creative Studio visual workspace

- Status: Accepted (Stephan's request, 2026-12-11). Built and tested in the cloud container with a simulated image backend; PR or Die Trying acceptance run on the PC pending
- Date: 2026-12-11
- Extends: ADR 0017 (Codex image backend), ADR 0018 (artwork, adaptation), ADR 0020 (exclusions), ADR 0021 (equipment registry), ADR 0024 (file readiness)

## Context
The Studio only reviewed idea visuals. Stephan wants a workspace to direct and refine one artwork over several passes, compare versions, pick a lead design and turn it into product layouts for the planned xTool equipment, without losing the original art.

## Decision
1. **Design, version, pass, reference, layout** (migration 0019: `studio_design`, `studio_version`, `studio_pass`, `studio_reference`, `studio_layout`; `product_adaptation.layout_id`). A design started from an artwork gets version 1 = that artwork (action `source`), untouched. Every pass result is a new artwork row (relation revision/variation/derived to its base) and a new version with its parent version, pass, references and instruction. Branching = choosing any earlier version as the base. The lead version is a per-design pointer the person sets.
2. **Four actions**: Generate from brief, Refine this version, Create variations (1-4, each with a different variation angle), Apply to product.
3. **Keep / Change / Avoid plus six controls** (subject, composition, palette, typography, texture, format). Everything compiles into one instruction the person previews before generating; any edit clears the preview.
4. **Honest capability table per backend.** For the Codex CLI backend: start image and references are passed directly as input images; aspect ratio, exact colours and typography are only prompt instructions; transparent background and palette restriction are also enforced locally after generation (background knock-out, palette check with snap to the listed colours); seed and exact pixel size are not supported.
5. **References** carry a role (composition, subject, palette, typography, style) and a strength 0-100 that becomes wording ("light hint", "loosely", "clearly", "closely"). Uploaded references mark the result `needs_rights_review` with IP basis `reference_inspired`; fan-art lineage propagates.
6. **Product layouts** (tee back 12x16 in, hat front 4.5x2.25 in, tumbler wrap from diameter and height) are rendered locally at 300 dpi from the chosen version, stored as production-file assets with a `production` adaptation, and checked against the selected equipment: process steps, which machines in the registry do each step (with capability class, so planned is shown as planned), working-area fit, rotary diameter range and effective dpi. Mockups are a separate `mockup` adaptation and never replace the base art or the production file.
7. **Same safeguards as other image work**: exclusion guard on base, references and prompts, creative-mode caps, visual check, held results quarantined.

## Limits
- Print areas are common defaults, not measured on Stephan's garments, hats or tumblers.
- Layout checks are deterministic against registry specs; they are not a machine test. Every layout is a production draft.
- No vectorizing, separations or embroidery digitizing; hat embroidery shows as missing a machine.
- Codex has no seed: a pass cannot be reproduced exactly, only re-run with the same instruction.
