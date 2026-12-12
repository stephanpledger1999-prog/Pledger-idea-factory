# ADR 0035: Artwork DNA and creative style inheritance

- Status: Accepted (Stephan's "Artwork DNA & Creative Style Inheritance Engine" request, 2026-12-12 18:53 UTC). Built and tested in the cloud container with simulated CLIs; the PC acceptance run on real generated images decides whether inheritance keeps a look across new work
- Date: 2026-12-12
- Extends: ADR 0034 (Visual Style Studio: style library, `style_preset`), ADR 0033 (art direction settings), ADR 0032 (critique v2, vision check), ADR 0030 (Creative DNA as taste from feedback, vision review)

## Context
Stephan asked for each finished artwork to be read into a structured, reusable creative profile ("Artwork DNA"): influences, movements, illustration styles, mediums, rendering, textures, brushwork, linework, shading, palette, lighting, composition, perspective, typography, symbolism, emotion, themes, storytelling, realism, stylization, brand identity and manufacturing suitability, from the image itself and compared with the brief. He wanted the profile shown as percentages with confidence and evidence, editable (sliders, % inputs, locks, randomize, copy from another piece, restore), usable to make new work that keeps some characteristics and changes others (close, balanced, experimental), blendable across pieces with conflicts surfaced, savable as named styles, aggregated per project and brand, compared side by side and searchable, with requested and observed DNA kept apart and never presented as measured when it is not. Learning from liked work must never force future runs.

"Creative DNA" from ADR 0030 is something else: a taste profile built from feedback buttons. It stays as it is. The Visual Style Studio thread built the shared style library and the one saved-style table (`style_preset`, ADR 0034) at the same time; this ADR builds on it rather than adding a second style system.

## Decision

### 1. Three kinds of numbers, never mixed (`generation/creative/dna.py`)
- **Distributions** (20 categories, e.g. influences, textures, typography): shares of how strongly each characteristic shows, normalized to 100 per category, each with a confidence and the visible evidence. They are an AI analyst's estimate, labelled as such everywhere ("not a measurement of how the image was made").
- **Intensities** (11 scores, e.g. contrast, realism, symbolism): independent 0–100 values, never normalized against each other.
- **Measured properties** (luminance contrast, saturation, colourfulness, edge density, ink coverage, dark share, distinct colours): computed from the pixels by the app, shown separately as real measurements.
- Editing keeps distributions at 100 (largest remainder; locked items keep their share), keeps intensities independent, and keeps "never use" exclusions and typography/colour/emotion guidelines on the profile.

### 2. Analysis reads the image, then the brief (`dna_analysis.py`, `cli_dna.py`, job `analyze_dna`)
- One image-reading call by the configured art critic (Codex by default; Claude when chosen and its vision check passed). The prompt asks for what is visible first and only then compares with the brief (followed, deviated, not asked for). It forbids naming living artists, brands or characters.
- Answers are read leniently (`read_analysis`); a thin answer (fewer than three usable categories) is rejected rather than stored half-empty.
- Analysis runs serially through the same usage gate and routes as other model calls, at most 24 images per job (`analyze-dna` with ids, `--run`, `--project`, `--missing N`).

### 3. Separate records (migration `0029_artwork_dna.sql`)
- `artwork_dna`: every analysis as it came back (append-only), with measurements, the brief text, backend and model. Re-analysing adds a row.
- `dna_profile` + `dna_profile_revision`: everything a person made or derived (an artwork's adjusted DNA, blends, project and brand DNA, saved-style DNA). Each save is a revision; optimistic `expected_revision` refuses stale overwrites; any revision can be restored; the analysed row is never changed.
- `dna_generation`: the requested DNA, keep/change, fidelity, the guidance text and the run it started.
- `dna_result`: each result piece with the DNA observed in it and the requested-vs-observed comparison, in words ("strong", "present", "weaker than asked", "missing"; intensities "close", "higher", "lower"), with a note that requested shares were guidance, not proof.
- `style_preset.dna_profile_id` links a saved style (ADR 0034's table) to its full DNA.

### 4. Generate Using Artwork DNA (`api/dna.py` `/generate`)
- The person picks per group (style, texture, medium, linework, typography, contrast, lighting, palette, emotion, symbolism, composition, story, brand) whether to keep, change or leave free; subject, characters and slogan can only change. Fidelity: close, balanced or experimental.
- The DNA becomes guidance text in `ArtDirection.style_dna` (plus a one-line render hint), so the concept stage, art director review, render prompt and critic all read it through the existing art-direction path. The run is an ordinary generation run, with the same exclusions, limits, quality modes and rights checks. The guidance says never to reproduce the source's composition, characters, logos or lettering; a source with rights notes keeps its look only, and quarantined pieces cannot be a source.
- When the run finishes, its pieces are analysed (one call per piece, can be switched off) and compared with what was asked.

### 5. Blending, comparison and search (local, no model calls)
- Blend: weighted sources, each optionally limited to some categories ("textures from A, typography from B"). Opposed styles and widely spread intensities are listed as conflicts; the person resolves each (favour one side, or "coherent interpretation", which adds a note for the concept stage).
- Compare: per-category shares and intensities side by side, overall and per-group cosine similarity.
- Search: every condition must match (a characteristic by category and minimum share, any word in labels or evidence, or an intensity range).

### 6. Saved styles, project and brand DNA, preferences
- Save as style writes a `style_preset` (origin `dna`) with picks matched to the shared library; characteristics with no library match become custom library entries (source `dna`). The full DNA stays linked.
- Project and brand DNA are computed from their analysed pieces: shared characteristics (signature), recurring textures and typography, where pieces differ, intensity spread and unexplored categories. A person can save it as working DNA or make it the signature, or apply any artwork's DNA as a project's or brand's DNA. Signatures are offered as a source for new runs, never applied automatically.
- Preferences: characteristics that appear more often in liked work (favourites, ratings of 4–5, positive quick feedback, plus the person's own adjusted and saved DNA) than in analysed work overall (lift), per person, project or brand. Shown as a report only; a third of every batch stays exploratory as before.

### 7. Interface
- Artwork page: an Artwork DNA panel (beginner categories and four intensities first, everything else folded), brief match, measurements, lineage (made from which DNA, used as a source for what), and actions: Analyze, Generate using this style, Edit DNA, Blend, Compare, Save as style, Apply to project or brand, Reset to analysed.
- Library > Artwork DNA: search, compare, blend, saved DNA (edit, restore revisions, archive, generate, save as style) and "What we like".
- Project and brand pages: a DNA card with the shared look, build/signature buttons, "Analyse N pieces" and "Generate in this DNA".

## Consequences
- Analysis costs one subscription call per image, so it runs on request, after DNA runs, or for a project, not for every image automatically.
- Percentages are estimates by a model reading an image; two analyses of the same image can differ. Confidence and evidence are shown so a person can judge them, and measurements are kept separate.
- Image models have no native style weights. Requested shares are turned into prose guidance, and success is judged by re-analysing the result, which is itself an estimate.
