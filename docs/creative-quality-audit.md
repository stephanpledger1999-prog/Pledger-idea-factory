# Creative prompt audit (2026-12-11)

Review of the instructions that shaped generated artwork and ideas before the Creative Intelligence Engine (ADR 0030). Each finding names what narrowed or conflicted, and what changed.

| # | Where | Finding | Change |
|---|---|---|---|
| 1 | `art.py` gym_apparel mode | Described one look: "powerful on a black shirt", "big back prints", "dramatic lighting, strong silhouettes". Results converged on a muscular figure + barbell + slogan, back print on black. | Rewritten as a culture map (powerlifting, bodybuilding, gym humour and slang, PR culture, training arcs, discipline, resilience, transformation, competition, old-school strongmen, underground gyms, mythology and strength, original anime, manga storytelling, minimalist athletic identity, premium streetwear). Placement and garment colour are chosen per concept. The cliché is named as something to avoid. |
| 2 | Render instruction | Every image got "no text" unless the mode was typography, so lettering could not live inside an illustration for apparel. | Text is decided per concept (`typography_role`: none, integrated, headline, primary). When there is text, the render says exactly which words and to spell them letter by letter; otherwise "no text anywhere". |
| 3 | Mockups vs artwork | Standalone art and product pictures shared one instruction set. | Templates per output. Standalone art has no render rules; apparel/merch graphics are a flat design on a plain background, explicitly not a mockup. "Product mockups" is labelled "pictures of a product". |
| 4 | Default idea rotation | Included equipment-business, innovative-product, unconventional-manufacturing and new-opportunity strategies, so art and merchandise runs got machines and mechanisms. | Those four are only used when "New physical products (inventions)" or business opportunities are chosen. Merchandise product concepts use a new design-on-a-blank strategy. |
| 5 | One-call briefs | One call wrote N finished briefs at once; nothing compared alternatives and nothing measured repetition beyond titles. | Concepts → critique → diversity-aware selection → art direction, with nine-level repetition checks against the batch and the library. |
| 6 | No look at the result | Rendered images were only checked for exclusions. | Vision review of the image (12 criteria, spelling, defects, suggested edits) plus measured production checks, kept apart. |
| 7 | Fixed system prompt | "Precise briefs an image model can render" put renderability above ideas. | System prompts now ask for subject, audience, message, emotional objective, composition, hierarchy, typography, originality and application per piece, and to avoid generic stock imagery. |

The old prompts are kept in `generation/creative/legacy.py` (version `art-brief-v1`) only so the benchmark can run the old system on the same briefs.
