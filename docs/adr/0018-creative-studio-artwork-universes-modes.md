# ADR 0018: Creative expansion: structural diversity, artwork as an entity, universes, modes, adaptations and the later pipeline layers

- Status: Accepted (Stephan's implementation review and creative expansion, 2026-12-09). Built and tested against simulated CLIs; live runs in progress
- Date: 2026-12-09
- Extends: ADR 0008 (pipeline layers and capability classes), ADR 0013 (creative intelligence metrics), ADR 0014 (brand incubation), ADR 0017 (image backend)

## Context
The first 576 live ideas were distinct by wording but repeated one shape: a demographic plus a personalised object. Stephan asked for the factory to detect structural repetition, widen what it makes (standalone art, fan art with IP tracking, all apparel and headwear, universes, brands), move ideas beyond the raw layer on its own, and run each kind of creative work under its own limits. He asked us to extend the existing architecture, not redesign it or start a separate application.

## Decision
1. **Structure, not wording (migration 0008, `knowledge/structure.py`).** A reasoning call labels each idea on six closed facets: archetype, personalization, object count, audience specificity, value driver and product type. The six together form a signature. An idea is a *structural repeat* when 5 or more earlier ideas share its signature. The report shows how many ideas are genuinely distinct, the effective number of structures and the top structure's share. Generation prompts name the over-used structures to avoid.
2. **Strategies (`generation/strategies.py`).** There are 12 creative strategies: artistic compositions, signature designs, premium and luxury, standalone artwork, clothing graphics, collections, innovative products, brand concepts, unconventional manufacturing, new opportunities, gift products and experimental. `generate --strategy rotate` cycles through them. Each idea records its strategy as a facet, so the report can compare strategies.
3. **Artwork is an entity of its own (`artwork` and related tables, `knowledge/artwork.py`, `generation/art.py`).**
   - An artwork needs no idea, product, brand or collection.
   - It keeps its master file, a thumbnail, its measured palette, tags, prompt, provider and IP basis.
   - There are 14 art modes. Every mode is a direction, not a limit.
   - Artistic merit and commercial suitability are evaluated as separate kinds in `artwork_evaluation`.
4. **IP never clears itself.**
   - Each artwork's `ip_basis` is one of original, fan_art, public_domain, licensed or reference_inspired.
   - Fan art starts as `exploration_only`; everything else starts as `needs_rights_review`.
   - Clearing needs a named person, a stated basis and a time. A database trigger refuses clearing by the application role, so no workflow can clear anything.
   - Fan-art briefs must name the work and its owner.
5. **Universes and characters (`generation/universe.py`).**
   - A universe is a world bible: setting, tone, visual rules, palette and art directions, plus a cast of 2 to 5 characters with fixed signature details.
   - Each character gets a reference sheet. Art set in a universe sends the sheets of the characters it shows as reference images, and `artwork_character` links them.
   - Universe art is original only.
6. **Brands (`generation/brand.py`).** One run produces a concept (mission, vision, values, palette, voice), three logo concepts, three product designs and a first collection. Market statements are labelled assumption or speculation.
7. **Adaptations (`knowledge/adaptation.py`).**
   - Production files are made locally from the untouched master for 18 product placements. The operations are removing the background only when it is plain, Lanczos fitting that never stretches (upscaling is reported, never hidden), limiting colours after resizing for embroidery and screen print, and 1-bit dithering for laser engraving.
   - Mockups are made separately by the image backend.
   - `product_adaptation.purpose` keeps production files and mockups apart.
   - Print areas are starting values, not supplier specifications.
8. **Creative modes (`knowledge/modes.py`).**
   - Every art mode, plus ideas, brand, universe and adaptation, has its own switch, priority, daily and weekly caps and quality minimum.
   - The presets are `all`, `art-only`, `ideas-only` and `brands-only`.
   - A cap of 0 means the mode has no cap of its own. The subscription gates still apply.
   - Schedules are stored but not run. Scheduled and unattended runs stay off until Stephan enables them.
9. **Later pipeline layers (migrations 0009 and 0010).**
   - Qualification: a rubric score goes on the Claude plan, then code promotes the top share of each lane that reaches the minimum score. Variants, duplicates and structural repeats are not eligible.
   - Development: a packet per qualified idea, holding capabilities with their class and no equipment assumed, cost estimates and a price hypothesis labelled as speculation.
   - Review: developed ideas go to human review only within the weekly capacity, using the same setting and count as the command center, with a Markdown review packet.
   - None of these steps authorizes production.
10. **One asset store.** The `assets.root` setting is shared by the command line and the app.

## Consequences
- Diversity is measured on structure, so "574 of 576 distinct" no longer hides one repeated shape. The baseline is 500 genuinely distinct ideas and 75 structural repeats.
- Product-type × occasion coverage fell from 82% to 26% on the same ideas, because the facet vocabulary grew. The measure is comparable only within one vocabulary version.
- Each stage of the pipeline is a separate command, so a person (or a later schedule) chooses how far work goes.
- Rendering more art uses ChatGPT plan limits (about 52,000 tokens of Codex context per image, ADR 0017).

## Limitations
- Structure labels, rubric scores and development packets are a model's judgement, labelled as such.
- Background removal works only on plain backgrounds; busy ones are left as they are and reported.
- Character consistency depends on the image model's use of reference images. It has not yet been measured on live output.
- Mode caps count UTC days and rolling ISO weeks, not Stephan's local day.
