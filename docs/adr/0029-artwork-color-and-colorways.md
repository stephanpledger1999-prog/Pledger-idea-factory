# ADR 0029: Artwork Color and colorways

- Status: Accepted (Stephan's request, 2026-12-11). Built and tested in the cloud container; PC check pending
- Date: 2026-12-11
- Extends: ADR 0026 (Studio arrangement), ADR 0027 (Front + Back showcase)

## Context
Stephan wants an Artwork Color control in Creative Studio: Original, Grayscale, Black Ink and White Ink. Grayscale keeps the shading. Black and White Ink turn the design into a single-colour print and keep the transparent background. In the Front + Back showcase the setting applies to either side or both, the realistic preview updates at once, and the shirt colour does not change. The result can be saved as a reusable colorway, and the matching transparent print files can be exported. Acceptance: white ink on the washed black tee, black ink on the washed gray tee, with the preview and the exported artwork matching.

## Decision
1. **One recolour step, used everywhere.** `interface/src/lib/artColor.ts` recolours an artwork image once (cached per image and mode). The placement editor, the realistic preview and the 300 dpi print file all draw through it, so what you see is what exports. Lettering layers take the ink colour (or their own gray for Grayscale).
2. **Modes.** Grayscale: each pixel's brightness (Rec. 709), alpha unchanged. Black/White Ink: every pixel becomes the ink colour and only its coverage (alpha) varies. Art that is one flat colour prints as its shape. Shaded art is separated by brightness: by default white ink goes on the light parts and black ink on the dark parts. "Ink goes on: light / dark parts" swaps this, for art drawn for the other shirt colour (for example, light lettering printed solid in black ink, with its dark outlines left as gaps). Very faint coverage is dropped so the background stays clean.
3. **Stored with the layout.** A showcase keeps `ink` and `ink_swap` per side in its front/back JSON. A product layout keeps `art_color` and `art_color_swap` (migration 0023). The adaptation records note the colour in their operations.
4. **The server checks the print file.** `knowledge/art_color.check_print` refuses a Black/White Ink print file whose solid pixels are not the ink colour, a Grayscale file with colour in it, and an ink print without transparency.
5. **Colorways** (`studio_colorway`): a named set of shirt colour, print look and each side's Artwork Color and swap. Saving the same name again (any case) replaces it. "Use" applies one to the open showcase.
6. **Export.** "Download print files" writes each side's transparent 300 dpi PNG from the same drawing code as the saved files. A browser test checks that the download equals the stored file pixel for pixel and contains only the ink colour.

## Consequences
- Partial coverage in ink prints (soft edges, mid-tones) is kept as transparency. Whether a printer turns it into halftone or drops it depends on the print process; check before production.
- Which tone takes the ink is a choice for shaded art. The default is predictable, and the swap is per side.
