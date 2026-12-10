# ADR 0019: Art versions for different garments, and topic discovery for gym apparel art

- Status: Accepted (Stephan's request, 2026-12-10). Built and tested against simulated CLIs; live run pending
- Date: 2026-12-10
- Extends: ADR 0018 (artwork entity, IP tracking, modes, adaptations), ADR 0017 (image backend)

## Context
After the first live art runs Stephan said the art was better but "still kind of mid". He asked for versions of one artwork, such as a black and white version for black tees, and for better ways to find topics (anime included) for gym apparel art.

## Decision
1. **Colorway versions (migration 0011, `knowledge/colorways.py`).** `versions <artwork_id>` makes child artworks from an unchanged master with relation `colorway`. There are six kinds, all local with no AI call: black and white, one colour black, one colour white, dark tee (white ink for linework and tone plus the master's saturated accent colours), inverted, and duotone (default charcoal and gold). Every kind is transparent outside the art, so none prints as a box. The ink mask is measured against the background colour from the corners, so light, dark and cut-out masters all work. Partial ink in the one-colour and dark-tee versions becomes fine dots by default (`--edges dither`), so the film is a true single ink and tones survive; `threshold` and `soft` are options. `--preview-dir` writes each version on a black and a white swatch side by side. Versions are idempotent by content hash. (Revised after the first live look at the wolf: the first dark-tee method dropped the black linework and left a washed-out cream shape, and bw, inverted and duotone were opaque squares.)
2. **AI redraw (`generation/colorways.py`).** Mechanical conversion cannot redesign line weight or shading for dark fabric. `versions --redraw dark_tee|one_color_white|one_color_black|two_color` sends the master to Codex as an input image with a redraw prompt. It is one image call, max one attempt, through the existing image route and usage gate.
3. **Rights follow the master.** Every version inherits `ip_basis` and starts at the same default status (fan art: exploration only). No version clears itself. Versions count against the adaptation mode cap.
4. **Topic discovery (`art_topic` table, `generation/topics.py`).** `discover-topics --niche gym_apparel` asks the reasoning backend for topics in seven categories: anime and manga, mythology and legend, animals and beasts, history and warriors, sport culture, original concepts, and motivational themes. Each topic stores motifs, original phrases, why it resonates, a resonance score from 1 to 5, its IP basis and, for fan art, the franchise and owner plus an original route. Fan-art topics without an owner are refused. Repeats (normalised names) are refused.
5. **Rotation algorithm.** `make-art --topics gym_apparel` picks topics by `resonance × recency / (1 + times used)`, where recency recovers over 30 days, taking the best from each category in turn so one category cannot dominate. Used topics are marked after the run, so the next run moves on.
6. **Original route by default.** `--route original` (the default) turns fan-art topics into original art in the spirit of the source (no names, characters or logos) and requires original IP. `--route fan_art` makes exploration-only fan art; `--route any` allows both.
7. **Gym apparel art mode.** A new art mode with a brief for bold, screen-printable, high-contrast gym graphics.

## Limits (stated honestly)
- Topics come from the model's knowledge, not live trend or sales data. Popularity notes are labelled speculation. Live trend research would need a search provider or connector that Stephan has not authorized.
- Colorway versions are mechanical. They are good for checking how a piece reads on dark fabric; a print-ready dark-tee design usually needs the AI redraw or a person.
- Art quality depends on the image model. These changes improve what we ask for and how we vary it, not the model.
