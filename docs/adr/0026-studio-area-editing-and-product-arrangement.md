# ADR 0026: Studio area editing and product arrangement

- Status: Accepted (Stephan's request, 2026-12-11). Built and tested in the cloud container with a simulated image backend; PR or Die Trying acceptance run on the PC pending
- Date: 2026-12-11
- Extends: ADR 0025 (Studio workspace)

## Context
Stephan wants two hands-on tools in the Studio, easy for a first-time user: change only part of an artwork (for example the lettering, keeping the lifter, bowed barbell and chalk cloud exactly), and place art and separate text on a product by dragging, with a saved layout he can reopen. The flow should read Choose artwork → Edit artwork → Place on product → Save, with advanced controls folded away.

## Decision
1. **Guided steps.** The design page opens on four steps; each shows one main next action. The ADR 0025 three-panel workspace (whole-image refine, variations, references, equipment layouts) moves under an "Advanced" section.
2. **Area edit as a pass** (`studio_pass.action = 'area_edit'`, migration 0020). The browser paints the selection (brush, lasso, erase; undo/redo/reset on the client) and sends it as a PNG mask the size of the version. The mask is stored as a `selection_mask` asset. Codex has no mask input, so it gets the artwork and a copy with the selection highlighted in magenta, plus an instruction to change only that area.
3. **Composite, then check.** The model's image is fitted to the version's size and composited onto the original through the mask (feathered inward only). Every pixel outside the selection is compared with the original; the result records `outside_unchanged`. Transparent art gets the background knocked out of the patch first.
4. **Proposed until accepted.** The result is a `studio_version` with `state = 'proposed'`. It can't be refined, made lead or placed until a person accepts it; discard marks its artwork rejected (kept, hidden); undo returns a decided edit to proposed (and the lead to its parent).
5. **Arrangement** (`studio_arrangement`): art layers (accepted versions) and text layers (wording, font from a fixed list of common system fonts, colour, bold/italic) with centre, size and rotation in inches on the product's print area. The browser renders the 300 dpi transparent print file and a product picture from exactly what was arranged (so fonts match what the person saw); the server checks the print file's pixel size, stores both as assets, records production and mockup adaptations (counted under the adaptation mode) and keeps the layers for reopening. Exclusion and mode checks match `adapt`.

## Limits
- Codex sees the selection only as a highlight; it may still redraw the area differently than asked, and lettering spelling is not guaranteed. Outside the selection nothing can change.
- Product pictures are flat outlines (tee back, cap front, unrolled tumbler), not photographic mockups; the Advanced section's AI mockup still exists.
- Text fonts are whatever the computer has installed under those names; the print file uses the same rendering as the screen.
- Print areas are common defaults, not measured on Stephan's blanks.
