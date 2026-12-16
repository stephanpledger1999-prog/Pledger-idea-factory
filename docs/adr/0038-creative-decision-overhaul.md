# ADR 0038: Creative decision overhaul: emotion-first competing concepts, low-effort guard, blind 100-point image rubric, art director authority, creative ambition

- Status: Accepted (Stephan's creative pipeline overhaul, 2026-12-15 22:26 UTC). Built and tested in the cloud container with simulated CLIs; the rerun of Day 412, Empty Rack Long Shadow and The Gate of Eos on the PC decides whether the art actually got better
- Date: 2026-12-15
- Extends: ADR 0032 (artistic pipeline v2, critique v2), ADR 0033 (art direction settings), ADR 0030 (concept stage, quality modes)
- Leaves alone: pipeline v1 (the benchmark baseline) renders and scores exactly as before

## Context
Stephan: the art is mundane. Paper with checkmarks, compasses, empty rooms, shadows, clocks and doors, each with an elaborate explanation. "Not asking for items." "Has no purpose, doesn't really speak for itself." He asked for a change to the decision-making system, not another prompt or settings page.

### Audit: why weak concepts won
Evidence: the three weak pieces' records exported from the PC database (concepts, panel reviews, image critiques), the last 150 concepts, and every rating Stephan has given.

1. **The prompts asked for objects.** The symbolic interpretation (the default since ADR 0033) said "one symbol ... not a scene". Minimalist, atmospheric and psychological named a shadow, one mark, silence and empty space as the way to show an idea. So the concept writer was told to draw one object.
2. **Showing a subject was punished.** Literalness was a fix-first criterion: a concept that showed a lifter, a warrior or a figure was sent back as "too literal". Ordinary objects never failed it.
3. **The concept panel scored the explanation.** The panel read each concept's core idea, message and originality notes. Day 412 (graph paper with checkmarks) scored 8.43, the batch's best; Empty Rack Long Shadow 7.92 and The Gate of Eos 7.91 beat Wolf at the Threshold (7.25), the only one with a living subject. A well-written paragraph about paper beat a wolf.
4. **Selection weights favoured words.** Originality and message clarity weighed as much as visual potential; nothing measured whether a stranger would stop for the picture.
5. **The image critic could not change anything.** It saw the brief (including the explanation), gave no score, and could only propose small fixes. Day 412's image review was weak (4.17 on the old scale) and the piece was kept anyway.
6. **Scale of the problem.** Of the last 150 concepts, 57% had an inanimate object as the subject. Selected concepts with a living figure averaged 7.67 against 7.60 for ordinary objects: the panel saw no difference.
7. **Stephan's taste is clear and was never used.** Five stars: The Weight of Grace (winged man kneeling in a ruined cathedral), PR or Die Trying, Reliquary of the Last Rep (skeletal fist cracking a bar), The Second Before It Rolls (Sisyphus), The Last Grip on the Rope ("the image speaks for itself"). Dislikes: single small objects on empty space, near-empty dark minimalism, soft cartoon looks.

## Decision

### 1. Emotion first, a real subject (`creative/ambition.py`, `concepts.py` concepts-v5)
- Concepts start from the emotion and motivation, then find who carries it (a figure, a creature, a myth, a transformed body or material), then the decisive moment, then the world around it. Sources named: psychology, storytelling, character, history, mythology, philosophy, symbolism, surrealism, culture, dramatic anatomy, environmental storytelling, visual contradiction, hidden meaning.
- Each concept now states its `emotional_core`, `hero_subject` (what the image actually shows), `visual_hook` and `wordless_read` (what a stranger understands with no caption).
- The interpretation wording was rewritten: symbolic is a compelling subject charged with symbols, never a lone object; atmospheric is a subject that holds the eye, never an empty place; psychological lives in a face and body; minimalist is for logos and emblems. Minimalist was removed from the methods the symbolic setting rotates through. Literalness now means "illustrates the slogan word for word", not "shows a figure".
- Eleven principles learned from Stephan's liked work and the Shredded Empire references (strong living subject, emotion in the body, decisive moment, visible struggle, material transformation, environment tells the story, craftsmanship, restrained palette with one accent, reads on a garment, props stay props, it speaks for itself). They describe qualities, not Greek statues; Shredded Empire's own look stays in its brand.

### 2. Low-effort guard
- A deterministic check (`ambition.low_effort`) flags a concept whose subject is an ordinary object (paper, documents, calendars, checklists, compasses, clocks, empty chairs, empty rooms, plain shadows, doors, windows, arrows, simple mountains, quote graphics, generic gym equipment) with no living subject and no real transformation. Flagged concepts lose 3 points on the 10-point concept scale and cannot be selected.
- Objects may still support a composition or be transformed ("a colossal clock face cracking under a titan's grip" passes; "a clock" does not).
- Intentional minimalism stays: the Minimalist ambition, logos, emblems, icons, patches, headwear and front emblems are exempt.

### 3. Competing candidates (`modes.py`, `engine.py`)
- Each requested artwork gets 8 to 12 competing candidates (balanced 8, high quality 10, deep 12; capped at 36 per batch), written 12 per call so each call stays focused, each call told the titles already written. Quick mode is unchanged.
- The panel scores what the image would show (hero subject, visual, hook, what a stranger sees, words, style, palette), not the explanation, and applies the visual desirability test (would someone wear it, stop scrolling, understand it without explanation, recognise it, look longer than 3 seconds, feel something, pay a premium price, see imagination). Its verdicts gain "replace subject".
- When too few concepts pass, the rejected ones go through one redevelopment round ("CONCEPT REDEVELOPMENT.") that keeps their emotional truth and finds a stronger subject; the new concepts are critiqued like the others.
- Selection weights visual potential, emotional impact and desirability over message clarity; failing concepts are treated as dropped. Half as many spares as pieces are kept for replacement.
- Everything runs inside the existing budget and headroom controls; the batch call estimate (`run_engine.art_calls`) counts the extra calls.

### 4. Blind 100-point image rubric (`critic.py` critique-v3, `rubric.py`)
- The image critic no longer sees the concept's explanation: only the subject, style, composition, medium, background and products. It scores Visual impact 20, Originality 15, Artistic execution 15, Emotional impact 15, Composition 10, Visual storytelling 10, Audience & brand 10, Commercial desirability 5, answers the desirability test, says whether an ordinary object is the whole subject, and gives a verdict.
- Targets: statement 80, artistic and highly imaginative 78, experimental and commercial 75, minimalist 72. `rubric-calibrate` compares scores with the person's star ratings (favourites count 5, rejected 1) and suggests a statement target once 6 or more rated pieces have scores; `--apply --by NAME` saves it and the other ambitions move with it.

### 5. Art director authority (`engine.review`, `art.py`)
- Verdicts: approve, minor refinement, major revision, replace composition, replace subject, abandon and start again. The verdict that stands is the critic's made stricter (never milder) by the score against the target and by the ordinary-object finding.
- Actions: approve keeps; minor refinement runs the targeted fix; major revision and replace composition render the same concept again with the critic's redirect (recorded as a revision, kept only if it scores higher); replace subject and abandon set the piece aside and render the next spare concept. Rejected pieces are kept in the library; nothing is deleted.

### 6. Creative ambition (`ArtControls.ambition`, `ArtControls.dials`)
- Minimalist, Commercial, Artistic, Highly imaginative, Experimental, Statement piece; plus eight dials 1 to 5 (visual complexity, emotional depth, symbolism, realism, darkness, dramatic intensity, artistic detail, creative risk). Unset = from the output: statement for shirts and prints, minimalist for marks, artistic otherwise.
- The ambition is not a page of its own: it changes what the concept stage asks for, how the guard behaves, the rubric target and the render words. It sits on the existing art controls (directions, Create) and the command line (`--look ambition=statement --look darkness=4`).

### 7. Slogans (`slogans.py` slogans-v2, concept rules)
- Narrative fragments, philosophical statements, emotional observations and culturally precise lines ("He was not always a man of war."), never captions of the image. Generic motivational phrases are listed and caught; a concept leaning on one is marked down and stored slogans that match are skipped.

## Consequences
- More text calls per batch (roughly two to three times the concept calls), the same number of renders unless the art director replaces or recomposes a piece (at most one extra render and review per piece).
- Old critiques (critique-v2) still display; new ones (critique-v3) show the score and verdict on the artwork page.
- No migration. Version strings changed: creative-engine-v2.1, concepts-v5, critique-panel-v2, concept-revision-v3, critique-v3, rubric-v1, slogans-v2.
- Open: calibrate the target once Stephan and Dani rate a dozen new pieces.
