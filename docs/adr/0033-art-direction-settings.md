# ADR 0033: Art direction settings, interpretation methods, art director review and garment-aware design

- Status: Accepted (Stephan's art direction overhaul, 2026-12-12 07:13 UTC). Built and tested in the cloud container with simulated CLIs; the PC batch and a fresh blind benchmark decide whether the art actually got better
- Date: 2026-12-12
- Extends: ADR 0032 (artistic pipeline v2, critique v2), ADR 0031 (saved creative directions, quick feedback), ADR 0027 (front + back showcase), ADR 0030 (concept stage, Creative DNA)

## Context
Stephan: the art is "frequently too literal, too cartoony, and too dependent on obvious visual interpretations of slogans". He asked the system to think like a creative director, graphic designer, apparel designer and visual storyteller, in nine parts: interpretation methods that default to symbolic and conceptual work; a mature seinen / dark fantasy ink look for his Anime Gym Streetwear direction with a list of looks to avoid; audience, product, slogan, style, subject and meaning as independent inputs; six simple controls with visual examples saved in directions; several reference images with picks of what he likes about each; design for the actual garment (front emblem, back statement, type behind art, garment colour); an art director review that revises weak concepts before any image is made and checks the finished image against the direction; eleven new quick feedback tags with design / collection / direction / global scope; and all of it inside the existing workflow, in the real pipeline, with existing data kept.

The inspection found why the art was literal: nothing told any stage how to interpret the idea, the concept prompt named the audience and the niche next to the subject so models drew the audience's props, the panel had no criterion for literalness or cartoon traits, the saved direction stored only free text, and render prompts never repeated the person's look. ADR 0032 had the right stages; they lacked the person's art direction as structured settings.

## Decision

### 1. One structured art direction read by every stage (`generation/creative/art_direction.py`)
- `ArtControls`: interpretation (literal, symbolic, abstract; default **symbolic**), art maturity (playful, balanced, mature), visual intensity (subtle, bold, extreme), detail (minimal, detailed, intricate), gym imagery (none, subtle, prominent) and anime influence (subtle, recognizable, full manga). The last two are empty when they don't apply; the middle three are empty when left open.
- `ArtDirection` (stored as `GenerationConfig.art_direction`): the controls, optional interpretation methods (advanced), audience, subject matter and meaning as separate fields, looks to avoid, guidance learned from references, the garment layout, the type layout (above or behind) and the front emblem's pairing.
- Nine interpretation methods (literal, symbolic, metaphorical, psychological, mythological, abstract, narrative, atmospheric, minimalist). A batch rotates through the methods its Interpretation setting allows, so one batch never collapses on the obvious reading. Fan art, character design and pattern/texture keep the literal default, because there the subject is the point. Methods picked by hand replace the Interpretation setting everywhere: its wording is left out of the reasoning, review and critique text, each piece's render rule follows its own method, and a concept whose method is literal is not sent back or marked down for literalness.
- The same settings become text for the creative study, the concepts, the panel, the art direction and the critique (`settings_text`, `critique_text`), with a fixed paragraph that audience, product, slogan, style, subject and meaning are separate choices and that the slogan is never illustrated word for word.
- A short render rule (`render_rules`) is added to the image instruction only when the person set explicit settings, so older runs without settings render exactly as before.

### 2. Art director review before anything is drawn (`concepts.py`, `engine.py`)
- The concept panel fills `checks` for ten criteria: originality, storytelling, literalness, cartoon traits, maturity, streetwear credibility, composition, typography fit, preference fit and production.
- Failed checks pull a concept down in selection (`check_penalty`).
- A selected concept that fails literalness, cartoon traits, maturity or preference fit goes through one revision call ("CONCEPT REVISION.") that rewrites it with the notes; the revision is stored on the concept (`creative_store.revise_concept`) and shown in "Why it works". The batch estimate counts this call.

### 3. Image check against the direction (`critic.py`)
- Critique v2 receives the art direction and the piece's interpretation method and returns `direction_check`: whether the image matches, which avoided looks it shows, and which settings it misses. Misses count as `off_direction` (a fix reason) and appear on the artwork page and in benchmark summaries.
- Found on the PC while this was built: every Codex critique (v1 and v2) was rejected, because Codex has no schema enforcement and writes its own shapes (plain strings for rule breaks, `type`/`change` for fixes, severity "moderate", defects with a description and no kind). So no critique was stored and no automatic fix ran. Now the prompts spell out the exact answer shape, and `creative/lenient.py` maps the common variants onto the strict models item by item (unknown keys dropped, unreadable items dropped, nothing invented; "moderate" counts as minor). The reference study reads its answer the same way.

### 4. Saved directions carry the look (`knowledge/directions.py`, `api/directions.py`, migration `0027_art_direction_settings.sql`)
- New `creative_direction` columns: controls, interpretation methods, audience, subject, meaning, looks to avoid, reference traits and reference guidance, type layout. Existing directions keep their values; empty columns mean defaults.
- "Apply the mature look" updates the Anime Gym Streetwear starter in place (the person's other settings and own notes stay; the old values are in the audit log). The look: mature seinen and dark fantasy manga, detailed black ink, gothic and medieval influence, engraved linework, mature proportions, dramatic shadows, expressive silhouettes, distressed vintage texture, restrained palette, strong negative space. It avoids chibi, cute mascots, cartoon gym equipment, oversized eyes, childish proportions, generic cel shading, sticker style, generic motivational gym graphics, literal readings, unnecessary gym equipment and generic AI fantasy. Other styles stay selectable.
- Eight new knowledge entries (seed version 2) explain the interpretation ladder, audience vs subject, seinen dark-fantasy ink, the front/back system, type behind art, and three pitfalls (literal slogan trap, cartoon gym clip-art, cute by default), with citations.

### 5. References with picks per image (`creative/reference_study.py`, job `study_references`)
- A direction holds reference artworks and uploads, each with its own picks of nine aspects (illustration style, composition, typography, colour palette, character design, texture, mood, placement, level of detail).
- "Learn from these references" sends the images to the critic backend in one call (Codex by default; Claude once its vision check passed) and stores reusable guidance per image and combined. The prompt forbids naming or describing characters, logos, lettering, brands or artists; only traits are kept.

### 6. Feedback in the person's words (`knowledge/taste.py`)
- Eleven new tags (too literal, too cartoony, too generic, too childish, too busy (the old "too cluttered"), too simple, too much gym imagery, needs more symbolism, more mature, more artistic, more like this) plus the existing ones.
- A fourth scope, the direction, beside design, collection (project) and everything. Tags turn into guidance sentences for the next batch; Settings lists and resets learning per scope.

### 7. Garment-aware design
- The garment layout tells every stage what is being designed: back statement for a 12 x 16 inch area, a front emblem readable at 3 to 4 inches, the garment colour as the shadow on dark shirts.
- "Make a matching front emblem" starts a front emblem batch paired with the back piece. Try-on opens the showcase with the emblem on the chest and the back piece on the back.
- Type layout "behind" sets the slogan large in the upper back with the art over it in the showcase; lettering, art and front/back stay separate layers, as before.

### 8. Interface (kept inside Create)
- The direction editor gains "Look and feel" with the six controls as segmented choices, each with a small drawn example and a plain hint; advanced interpretation methods are folded away.
- Create shows the batch look with "this batch only", "Save as the direction's default" and "Back to the direction's look"; "More feedback…" opens the longer tag list; "What your references taught" is editable.

## Consequences
- Every v2 brief now stores `art_direction` (defaults included), so the image check runs for every v2 piece.
- Concept and art prompts move to `concepts-v3` and `direction-v3` versions; old runs keep their stored versions.
- Pipeline v1 is unchanged and stays the benchmark baseline.

## After the first real batch (run 976abecc, 12 Dec 2026)
Four pieces from the mature Anime Gym Streetwear direction: 4 made, none held. Codex saw no avoided looks and found none too literal. The art director judged 15 concepts (5 develop, 9 revise, 1 drop for cel outlines). Four things were changed:
- **Revise means rewrite.** One picked concept had verdict revise with two concerns and no fail, so `needs_revision` let it through and it was drawn as it stood; the image check then found both concerns. A revise verdict now rewrites the concept with its fails and its concerns (`concept-revision-v2`). A rewrite call that is made anyway also takes the spares that need one, so a spare that replaces a failed render is not drawn unrevised.
- **The back print is judged as a back print.** The critic read the layout line "must also give a small coordinated front emblem" and marked every back piece off direction for having none. `critique_text` now tells it the image is the back print and the emblem is made from it separately (Make emblem).
- **Recognizable anime names manga traits.** One piece came out as Gothic engraving. The setting and the render rule now ask for spotted blacks and brush-weight lines, not engraving alone (the render rule stays within its 700 characters with all 11 looks to avoid).
- **Motifs spread.** Most concepts reached for armour, gauntlets, rings and broken gothic stone. The concept rules now allow at most two concepts per central motif and no shared crop (`concepts-v4`), and the library summary each batch reads names the subject of recent pieces.

## Limits
- Measured only with simulated CLIs. Whether the art is less literal and less cartoony is decided on the PC: a real batch with the mature look, then a fresh benchmark with blind votes (the earlier benchmark is the "before").
- Reference study gives text guidance; the image model never sees the reference images (that keeps it from copying).
- The critic and the art director are models; their checks can be wrong. Feedback and votes outrank them.
- Hoodie try-on is not built (print files only).
