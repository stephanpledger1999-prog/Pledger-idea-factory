# ADR 0034: Visual Style Studio: an expandable style library, intelligent blending, presets and restyling

- Status: Accepted (Stephan's Visual Style Studio request, 2026-12-12 18:48 UTC). Built and tested in the cloud container with simulated CLIs; sample images and a real restyle run on the PC decide how good it looks
- Date: 2026-12-12
- Extends: ADR 0033 (ArtDirection read by every stage), ADR 0031 (saved directions), ADR 0025/0026 (Studio refine, variations, area edits). Shares the library and presets with ADR 0035 (Artwork DNA, built in parallel)

## Context
Stephan asked for a Visual Style Studio: choose several styles, techniques, finishes and influences at once and blend them into one cohesive piece; five categories (artistic style, medium/finish, tattoo style, texture, colour treatment) with 107 named entries and room for more; an influence slider per style with a primary and supporting styles; conflicts detected with compatible alternatives; a browser with thumbnails, beginner descriptions, search, favourites, presets, randomize, locks, reference upload with style extraction and custom styles from plain words; apply styles to existing artwork (whole, or a selected element) keeping subject, composition, proportions and placement, original kept; "Surprise me" and "AI recommend"; styles remembered across projects, collections, brands and directions; all of it influencing generation, regeneration and evaluation without breaking anything.

The inspection found that `ArtDirection` (ADR 0033) is already carried by every stage of the creative pipeline (study, concepts, art director panel and revision, render rules, critique), so styles belong there and need no new path. The Studio already has refine, variation and masked area edits that keep the original as its own version.

## Decision

### 1. One library, seeded and expandable (`generation/creative/visual_styles.py`, `knowledge/style_library.py`)
- 107 seed styles (every name Stephan listed), each with a beginner description, the words an image model follows (`look`), what it brings to each of eight aspects (form, composition, line, shading, texture, colour, mood, lettering), tags, a drawn swatch and, for colour treatments, a chroma level (none, one hue, few, full; contrast and accents are modifiers).
- Custom styles live in `visual_style` (category open, source person / extracted / dna). From plain words, `style_from_words` infers the category and the aspects without a model call. A blend embeds its custom styles' definitions, so a preset or run still reads after a custom style is retired.

### 2. Blending, not keyword appending
- `plan()` gives every aspect to one owner: influence × category affinity, × 1.35 for the primary. Strong enough others support it (≥ 45 % of the owner's score and influence ≥ 25); two colour treatments never split the colour plan.
- `compile_style_guidance()` is the single compiler: reasoning text for the study, concepts and art director (`settings_block`, with the rule that the styles fuse into one look), a render sentence of at most 520 characters ending "One coherent style, not a collage.", review checks for the critique (new criterion `style_fit`), and the excluded styles as looks to avoid.
- `conflicts()` reports clashes (black and white with full colour), tensions (tag opposites, monochrome techniques under full colour) and overlaps (two colour treatments), skipping curated pairs. `suggestions()` offers good pairings and, per conflict, a swap that leaves no new conflict, else removing the weaker style.
- `surprise()` keeps locked styles and draws a compatible mix; `recommend()` reads the brief, the six settings, garments, placement, favourites and locks. **Recommend is rule-based and says so; it calls no model.**

### 3. Where styles live and how they reach a batch
- `ArtDirection.styles` (a `StyleBlend`: up to 12 picks with influence, lock, exclude; primary; palette; note; custom definitions). Every stage reads it through `settings_text`, `render_rules` (render rules max 700 → look max 1221) and `critique_text`.
- Saved directions have `style_blend`. Compose takes the request's styles, else recalls: direction → project → collection → brand → the person's last used (`style_memory`), and reports the source. Starting a run remembers its styles for the person and the project.
- Presets (`style_preset`, every save a new row in `style_preset_revision`, origin preset or dna, scope person / project / brand / direction / collection). Favourites per person (`visual_style_favorite`).

### 4. Restyling existing artwork (Studio)
- Whole version: refine or variation with `controls.restyle`; the instruction says "Redraw it in a new artistic treatment" plus a fixed preserve paragraph (subject, composition, proportions, pose, placement). Six quick transforms (pencil sketch, tattoo, realistic, engraved, black and white, distressed) are presets of the same mechanism.
- One element: the masked area edit takes `styles` ("RESTYLE the highlighted area"); outside pixels stay the original's (ADR 0026) and the result is a proposed version.
- No new Studio action and no change to its constraints; originals stay as earlier versions.

### 5. Reading styles from an image and sample images (jobs on the image subscription)
- `extract-styles` (job `extract_styles`): one Codex image-reading call returns library keys, influences, a primary, a summary and up to two new looks (added as custom styles, source extracted). The answer is read leniently: unknown keys dropped, one colour treatment kept, at most six. Stored in `visual_style_extraction`. Artwork DNA (ADR 0035) may later replace the analyser behind it.
- `style-thumbnails` (job `style_thumbnails`, at most 24 per job): one generated sample image per style without one. Until then cards draw a swatch labelled "swatch", never presented as generated art.

### 6. Interface
- `components/StyleStudio.tsx`: a collapsible panel (closed: the chosen styles as a line); chips with influence slider, ★ lead, lock, avoid, remove; Surprise me; AI recommend with reasons; presets load/save/archive; "How they will be combined" with conflicts and one-click fixes and the exact wording; a browser with category tabs, search, favourites and chosen; Advanced: styles from an uploaded image, your own style from words, sample images, remember for me / this project.
- Placed in Create (per batch, with its source and "Save as direction default"), the direction editor, the Studio's Refine/Variations (Restyle with quick transforms) and area edit ("Restyle this area"), and a Library tab "Visual styles" with saved presets.

## Data
Migration `0028_visual_style_studio.sql`: `visual_style`, `visual_style_thumbnail`, `visual_style_favorite`, `style_preset`, `style_preset_revision`, `style_memory`, `visual_style_extraction`, `creative_direction.style_blend`. Row-level security like the other design tables. ADR 0035's migration 0029 adds `style_preset.dna_profile_id`.

## Consequences
- Runs without styles render and are reviewed exactly as before (no style text added).
- The direction summary stays short; styles show in the look line and the panel.
- Limits: see known-limitations (sample images need a job on the PC; recommend is rule-based; extraction is one model's reading; the blend quality is judged on real images only on the PC).
