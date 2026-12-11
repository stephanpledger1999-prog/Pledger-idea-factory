# ADR 0027: Front + Back product showcase

- Status: Accepted (Stephan's request, 2026-12-11). Built and tested in the cloud container; PC check pending
- Date: 2026-12-11
- Extends: ADR 0026 (Studio arrangement)

## Context
Stephan wants to present one shirt with separate artwork on the front (a small emblem or chest graphic) and the back (a large illustration, optional headline lettering), shown together the way apparel shops show them: the front toward the upper left, the back overlapping toward the lower right, on a neutral textured backdrop with soft studio light. He chooses an oversized drop-shoulder tee in washed black, charcoal or gray. Each artwork must move, resize and rotate on its own; there must be a clear switch between "Edit placement" and "Realistic preview"; his saved designs must be used faithfully (lettering, colours, proportions) while the print follows the folds and fabric. The flow is Choose shirt → Choose front artwork → Choose back artwork → Adjust placement → Preview → Save. His two reference photos are a third-party listing: they set garment cut, wash, layout and lighting only; none of their artwork, lettering or logos is used.

## Decision
1. **Drawn garment maps, not photos and not an image model.** `scripts/showcase/make_garments.py` draws the tee's front and back from geometry and seeded noise into maps in `interface/public/garments/`: light and shadow, a displacement field (how a print shifts along the folds), the outline, a wear map (where mineral wash fades: seams, hem, collar, fold crests), a tileable wash texture and the backdrop. Nothing is copied from anyone's photo.
2. **The artwork is never redrawn.** The browser places the saved artwork's own pixels on the print area, moves them along the displacement field, and multiplies them by the fabric's light and wash ("Soft, washed-in" or "Clean" print look). An image model would repaint lettering and drift colours, which Stephan ruled out.
3. **Showcase record** (`studio_showcase`, migration 0021): shirt colour, print look, and for each side its placement preset and layers (art layers reference any usable artwork by `artwork_id`; text layers as in ADR 0026), plus three assets: a transparent 300 dpi print file per side that has layers and the combined 3000 × 3000 picture. Art waiting for an area-edit decision, held, archived or turned down cannot be placed; the exclusion guard runs in the adaptation mode.
4. **Adaptations.** Each print file is a production adaptation and the picture a mockup adaptation (`product_adaptation.showcase_id/showcase_side`), carrying the most restrictive rights of the art on them and counting under the adaptation mode's caps. A side emptied in a later save is marked rejected, not deleted.
5. **Print areas** (estimate): front 12 × 14 in, back 12 × 16 in, checked server-side against the print file's pixel size; the garment maps use the same numbers (a test keeps them in step).

## Limits
- The picture is a studio-style render made by the app, not a photograph; folds are fixed per view (no per-shirt drape, no model wearing it).
- Fonts for lettering come from the computer (Impact etc. on Windows).
- Print areas are common defaults, not measured on Stephan's blanks or checked against his press.
