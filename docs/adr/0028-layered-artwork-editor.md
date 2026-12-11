# ADR 0028: Layered artwork editor in the Studio

- Status: Accepted (Stephan's request, 2026-12-11). Built and tested in the cloud container; PC check with "PR or Die Trying" pending
- Date: 2026-12-11
- Extends: ADR 0026 (area editing, arrangement), ADR 0027 (front + back showcase)

## Context
Stephan wants to edit artwork as layers inside the Studio's Edit artwork step, before placing it on a product: click any layer and drag, resize, rotate or stretch it, with proportions locked by default and an "Unlock proportions" toggle; editable text, SVGs and transparent images; a Layers list to reorder, hide, lock and group; a lasso that lifts part of flat artwork onto its own layer, with a preview and a way to fill the gap left behind; save and reopen the editable artwork, then place it on the front or back of a shirt with separate placement and transparent print files for each side. Acceptance: on "PR or Die Trying", move the slogan on its own, stretch it wider, reposition a cut-out of the existing art, and both edits survive saving and reopening.

## Decision
1. **Fabric.js 7 in the browser** (`interface/src/components/studio/LayerEditor.tsx`). The document is the art's own pixel size; the canvas is only zoomed for display. Proportions are kept by showing corner handles only and turning off Shift-to-free-scale; "Unlock proportions" (per layer, saved) adds side handles that stretch width or height alone. Skewing is off. Undo and redo keep 40 steps.
2. **Edit step has two tabs**: "Edit layers" (default, this ADR) and "Change an area with AI" (ADR 0026, unchanged).
3. **Lasso → Cut to new layer** (`interface/src/lib/layers.ts`): the lasso is mapped into the image's own pixels through the inverse of its transform, so it works on a moved, scaled or rotated layer. The cut-out keeps its exact place and transform on a new layer above. The gap can be left transparent, filled with one colour (starts at the average colour around it) or blended from the surrounding art (onion-peel fill, then a light blur), always keeping the art's own outline. Preview shows both pieces before anything changes. A drawn repair is the AI area edit on the saved result.
4. **Saved document** (`studio_layered_doc`, migration 0023): Fabric's JSON with layer names, sources and lock/proportion flags. Every embedded image (upload, cut-out, art with its gap filled) is taken out by the server, stored as a `layer_image` asset and replaced by `asset:<id>`; any other image source (an outside link) is refused. Reopening loads exactly what was saved.
5. **Each save is a new version.** The browser renders the flattened, transparent PNG at the document size; the server records it as a new artwork (revision of the base) and an accepted `layer_edit` version of the design (no pass). Updating a document adds another version; the earlier result stays, so nothing already placed on a product changes. Rights follow the base art and any other design versions used as layers; an uploaded image or SVG makes the result need a rights review. The exclusion guard runs on the base art.
6. **Front and back** reuse the showcase (ADR 0027) instead of a second shirt editor: after saving, "Front of the shirt" / "Back of the shirt" open `/showcase?new=1&artwork=<id>&side=front|back` with the result already on that side; the showcase keeps separate placement per side and writes a transparent 300 dpi print file for each side. "Other products" opens the existing arranger.

## Limits
- Fonts come from the computer (Impact, Arial Black etc. on Windows); a missing font falls back.
- "Blend from the surrounding art" is a simple local fill: good for flat colour and soft texture, not for redrawing detail.
- SVGs are converted to Fabric shapes; filters, masks and embedded outside images in an SVG are not kept.
- Text typed in the editor is not screened against exclusions (same as typed lettering in ADR 0026).
