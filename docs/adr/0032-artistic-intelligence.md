# ADR 0032: Artistic intelligence: knowledge base, artistic pipeline v2, image critique, preserve-aware fixes

- Status: Accepted (Stephan's "Artistic Intelligence & Graphic Design Development" directive, 2026-12-12). Build 1 of 3. Built and tested in the cloud container with simulated CLIs. Not yet proven on real artwork: the 12-category benchmark on the PC decides whether v2 becomes the default for good (see "Gate")
- Date: 2026-12-12
- Extends: ADR 0030 (Creative Intelligence Engine, which stays as pipeline v1 and as the benchmark baseline), ADR 0031 (saved directions), ADR 0025 (Studio area edits)
- Strategy: "Artistic Intelligence: inspection and implementation strategy" (Claude Doc in the project thread), which lists what was inspected, reused, consolidated and left alone

## Context
Stephan's directive: "Art first. Technology second. Business third. We are not building an image generator. We are building an intelligent artistic and graphic design partner." The system should understand why artistic decisions work, reason from principles instead of prompt templates or style keywords, look at the finished image, and fix what is wrong without destroying what works. It asked for an expandable knowledge system with traceable sources, an 8-stage pipeline, specialist roles, an 11-dimension evaluation without arbitrary scores, Creative DNA, creative control, education, originality safeguards, three levels of use, and a 12-category benchmark against the existing pipeline on real artwork. Success is measured by the art, not by features or passing tests.

The inspection (strategy doc) found that ADR 0030 already had concepts, strategies, niches, diversity, Creative DNA, quality modes, a vision review and a benchmark. Its gaps: no knowledge of why things work (strategies were labels), the review gave a 1-10 overall score and averaged criteria, concepts were not grounded in an understanding of the request, refinement redrew the whole image, and the Claude reviewer never saw pixels (only Codex did). Build 1 fills these gaps inside the same engine instead of building a parallel one.

## Decision

### 1. Artistic knowledge base (`knowledge/art_knowledge.py`, `knowledge/art_seed/`, migration `0026_art_knowledge.sql`)
- Tables: `art_source` (book, museum page, standard; author, year, publisher, URL, when the URL was checked), `art_knowledge` (key, kind, name, summary, why it works, how to use it, when breaking it works, how it fails, what it looks like in an image, applications, status, provenance), `art_knowledge_citation` (entry ↔ source with a locator), `art_knowledge_link` (typed relations: influenced by, reacts against, pairs with, contrasts with, part of, uses, evokes, risks, alternative to, related), `art_knowledge_use` (which entries each stage of each piece used).
- 13 kinds: principle, composition, colour, typography, illustration, drawing, symbolism, storytelling, movement, discipline, aesthetic, production, pitfall.
- Seed: about 150 entries and 95 sources (Arnheim, Albers, Itten, Bringhurst, Lupton, Dondis, Loomis, Wong, museum pages and others), written once per business. It is labelled "curated by Claude from the cited literature, not checked by a person" until someone marks an entry reviewed. A later seed never overwrites a person's edit or a retirement.
- It learns principles, not designs. Entries describe reasons and visible effects; no entry holds or copies an artwork. A model may only propose new entries (status `proposed`); they are used after a person accepts them.
- Page Library → Art knowledge (`/knowledge`): search, filter by kind and status, read the reasons and sources, see where an entry was used, add, edit, review, retire, reject, add sources and relations. Every write is audited.

### 2. Artistic pipeline v2 (`ArtRequest.engine = "v2"`, `ENGINE_VERSION creative-engine-v2`)
The eight stages, each a separate step recorded by DBOS:
1. **Understanding** and 2. **Research** (`creative/study.py`, one reasoning call per batch, table `creative_study`): what the person actually wants (also from slang and shorthand), the audience and its culture, must-haves and must-nots, open questions with the assumption taken, which knowledge entries apply and why, a few genuinely different directions built from them, and the pitfalls the brief invites. Unknown keys are dropped.
3. **Concepts**: ADR 0030's concept stage, now given the study and the relevant entries. Each concept names its influences and any rule it breaks on purpose. A panel of specialist lenses reviews them (creative director, graphic designer, illustrator, typographer, colour specialist, cultural researcher, art historian, visual storyteller, experimental artist, production designer), each with its own focus, at most five notes per concept. Diversity-aware selection is kept.
4. **Art direction** with reasons: the brief carries `decisions` (aspect, choice, purpose, knowledge entries), so every choice states what it is for.
5. **Generation**: unchanged (Codex image generation on the ChatGPT plan).
6. **Visual critique** (`creative/critic.py`): the critic looks at the rendered image. It first describes what is there, then gives a located observation for each of 11 dimensions (originality, conceptual depth, composition, typography, colour harmony, visual impact, execution, emotional expression, cohesion, audience relevance, technical quality), an assessment in words (strong, works, mixed, weak, not applicable), the principle that explains it, and one improvement. It also lists what must be preserved, intentional rule breaks that work, familiar AI-image habits, located defects with a box, and up to four targeted fixes. **There is no overall score.** Counts of what was found are reported as counts.
7. **Intelligent refinement** (`art._review_and_refine_v2`): a fix aimed at a region builds a mask from the critic's box (padded 4 percent) and uses the Studio area edit (ADR 0025). The result is composited onto the original and checked pixel for pixel outside the mask. Other fixes are worded with the preserve list. The revision is critiqued again with a fix check (problem resolved, anything made worse) and is kept only if the check passes. Otherwise the original stays and the attempt is recorded.
8. **Learning**: entries used per stage are recorded (`art_knowledge_use`), and quick feedback and Creative DNA from ADR 0030/0031 still apply. Learning from selected or uploaded art is Build 2.

"Why it works" (`GET /api/artwork/{id}/why`, panel on the artwork page) shows the study, the concept, each art direction decision with its purpose, the critique and the knowledge used, with provenance.

Advanced art direction: a batch can pin up to 8 entries to build on and keep up to 12 out (`GenerationConfig.art_knowledge`), from the Advanced fold on Create and on Runs and all controls.

### 3. Who critiques: Codex by default, Claude after a vision check
- The Claude CLI runner can attach images (`--input-format stream-json` with base64 image blocks, downscaled to at most 1568 px). This is taken from the Claude Code docs and **has not yet been run on the PC**.
- `vision-check` (`creative/vision.py`) draws three shapes in three colours and a word, attaches them, and checks the answer. A backend that gets no image cannot pass. The critic setting refuses Claude until it has passed on that computer (Settings → Creative pipeline).

### 4. Benchmark (`creative/benchmark.py`)
- `benchmark create --baseline engine_v1` (the default) compares v1 against v2 on 12 categories: gym, anime-inspired original, streetwear, gothic, luxury, minimalist, typography-driven, religious/symbolic, humorous/slang, traditional illustration, experimental, engraving-oriented. Each has one fixed brief, with equal pieces per arm. `--baseline legacy` keeps ADR 0030's old-prompts comparison.
- One judge (`critique-v2@<critic>`) critiques every piece of both arms. The report shows counts per arm and category (strong and weak findings, major defects, AI habits, misspellings, intentional breaks), a tally per dimension, refinement accuracy (fixes made, kept, resolved, region fixes that left the rest untouched), repetition, production checks, acceptance and AI calls. It shows each piece side by side, and no average score.
- People vote blind on pairs (the brief is shown). Their votes decide.

## Gate (proposed to Stephan; not yet confirmed)
v2 stays the default only if, on the PC benchmark with real artwork:
- it wins the blind vote overall and in at least 8 of 12 categories;
- misspellings and major defects do not rise;
- AI calls per accepted piece are at most 1.5 times v1's.

If it fails, the setting goes back to v1 (Settings → Creative pipeline) and the findings decide what changes. Build 2 (analysis of selected and uploaded art, learning from it, an originality monitor, sourced live research) and Build 3 (layers and live lettering in generation, vectorization, Studio hand-off of fixes) start after the gate.

## Cost
Per batch, v2 adds one study call. Per piece, it adds at most one critique and, when a fix is made, one edit and one fix check, as with ADR 0030's high-quality mode. Everything runs on the subscriptions (Claude plan, ChatGPT plan); no paid API is used or switched to.

## Limits (also in known-limitations)
- Unproven on real artwork until the benchmark runs on the PC.
- Claude image input is from the docs only; the vision check must pass on the PC before Claude can critique.
- The seed knowledge is Claude's curation of cited sources, not checked by a person. URLs were not fetched in the cloud.
- The critic is a model. Its observations can be wrong, and a fix check can be fooled. People's votes and feedback outrank it.
- "Research" means reasoning over the knowledge base and the model's own knowledge. Live, sourced research is Build 2.
- Region fixes depend on the critic's box being right. A wrong box edits the wrong place, but the pixels outside the mask are proven unchanged, and a failed fix check discards the revision.
