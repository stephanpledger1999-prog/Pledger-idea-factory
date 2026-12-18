# ADR 0039: Creative interpretation, audience psychology and concept boards

Status: Accepted (2026-12-18)

## Context

Stephan asked (2026-12-18) for the factory to think about people before pictures: start
from what an audience lives through (for gym culture: body dysmorphia, training after
heartbreak, the pursuit of perfection, quiet confidence, loneliness of self-improvement,
fear of becoming who you used to be...), interpret each idea in fundamentally different
ways, prefer subtle over literal, explore the subject itself (anatomy, gaze, hands,
posture, drapery, vulnerability, backstory, before and after), and in a Deep mode show
him the strongest six of twelve directions before anything is drawn, so he can choose,
combine, explore and refine them in his own words, with lasting preferences remembered
per brand, project or audience. Shredded Empire is the first brand to get its own
creative world; nothing of it may leak into other brands.

What the pipeline did before (after ADR 0038):

- concepts started from the theme and strategy, not from people; the study had no
  audience experiences;
- the only interpretation spread was ADR 0033's nine methods (literal .. minimalist),
  which are degrees of abstraction, not different ways of communicating;
- no concept decided anything about its subject (gaze, hands, posture, material...);
- concepts were selected automatically and drawn at once: nobody chose before render;
- feedback was quick tags and star ratings; there was no way to say "less literal" or
  "sexier and more feminine" and have it understood, applied to one concept and,
  when it is a taste, remembered;
- no brand had its own creative world (experiences, source material, subject treatment,
  things to avoid) separate from its visual identity;
- the concept gate lacked "is the pose intentional", "does it speak to the audience",
  "memorable silhouette", "interesting without the slogan" and "practical to print";
- a batch could hold restyles of one idea (same subject and composition, new colours or
  accessories) and concepts carried by gym equipment, and both competed as equals.

## Decision

1. **Audience psychology** (`generation/creative/psychology.py`). A `CreativeProfile`
   (experiences, source worlds, subject treatment, avoid, favoured lenses, what varies).
   Built-in `gym` profile with Stephan's twelve experiences, detected from the brief. The
   creative study now returns 8-14 `experiences` (behaviour, motivation, insecurity or
   desire, emotion; at least four discovered by the model) before any concept is written.
2. **Ten interpretation lenses** (`interpretation.py`): human behaviour, body language,
   mythological, historical, psychological symbolism, physical transformation,
   environmental storytelling, visual contradiction, metaphorical storytelling, the moment
   before or after. Each candidate gets one lens on its line; a batch of ten or more covers
   all ten; a brand's favoured lenses repeat (weights 1..3). Accessories, colours and
   backgrounds never count as a new interpretation.
3. **Subtlety and the subject.** Concept rules ask for the culture to be read from a
   ritual, a body or a moment (Stephan's marble empress gathering her hair before training)
   and for a `subject_study` (physique, gender expression, allure, expression, gaze, hands,
   posture, drapery, camera, material, vulnerability, backstory, before, after). The
   visible-only critic sees the visible parts of the study and the human experience, never
   the explanation; the direction call carries the subject decisions into the brief.
4. **Quality gate.** The critic also answers pose, audience, depth, silhouette,
   without-slogan and print (1-5). A concept whose gate average is below 0.4 fails; the
   gate adds to the visual score. Deterministic checks mark down surface variants (same
   lens, same subject/composition/posture/camera words once accessories and colours are
   removed: -2) and concepts whose hero is held gym equipment (-1, unless the person asked
   for prominent gym imagery or the prop is transformed).
5. **Concept boards** (migration 0031, `creative_board`, `creative_concept.board_*`). A
   run with `concept_board` writes and judges 12 candidates and stops: the six best are
   shown with name, visual, human experience, artistic direction, audience connection,
   hidden meaning, typography and why someone would wear it; the rest wait under More.
   `board_action` jobs (two reasoning calls each) **explore** one (four new lenses),
   **combine** two to four (one or two new concepts, one hero, one moment) or **refine**
   one with the person's words. Draw = a run with `chosen_concepts`: one direction call per
   chosen concept, no new concept writing, the concept linked to its artwork.
6. **Natural-language refinement.** The refine call returns a reading: intent, changes,
   what is preserved, lasting preferences with a scope (brand, project, audience,
   everything) or "this concept only". The refined concept replaces the original on the
   board (the original waits under More). Lasting preferences are stored in
   `creative_preference` (deduplicated, forgettable) and reach every later study,
   concept, refine call in their scope as REMEMBERED PREFERENCES.
7. **Brand creative world** (`brand_creative_world`): a brand's own profile, read only for
   that brand's work and labelled "this brand only". Shredded Empire's
   (`profiles/shredded_empire.json`) holds 19 experiences, its sources (sculpture, myths of
   effort, Stoics, the ancient athlete, kintsugi gold), subject treatment (weathered marble,
   antique gold accent, men and women, tasteful sensuality), what varies and what to avoid
   (mascots, generic slogans, centred warrior poses, equipment as the idea, red skies, the
   crown monogram). Set with `creative-profile --brand NAME --file JSON`.
8. **Screens.** Create has a "Show me concepts first" switch; a board run's results link to
   its board. `/concepts` lists boards and shows one: Choose, Reject, Explore further,
   Refine (with example phrases), select to Combine, Draw N chosen, More concepts, and
   what the factory remembers here with Forget.

## Budget

A board costs what a Deep concept stage costs (2-3 reasoning calls, no images). Each
explore/combine/refine is two reasoning calls. Drawing costs one direction call plus the
usual render and review per chosen concept. Nothing uses a paid API.

## Not built (follow-ups)

- Refining an already drawn image in words ("darker without changing the composition" on
  the artwork itself) still goes through Studio area edits; the board refines concepts.
- Editing a brand's creative world on screen (the API exists; the CLI sets it).
- Board-only runs still need an authorised image route (the runtime is set up for
  drawing); writing a board while image generation is paused is not supported yet.
- Lens and gate calibration against Stephan's and Dani's choices on boards.
