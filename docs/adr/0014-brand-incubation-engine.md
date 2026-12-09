# ADR 0014: Brand Development and Incubation Engine

- Status: Accepted (design). Requested by Stephan 2026-12-09. Nothing built.
- Date: 2026-12-09

## Decision
Brands are a first-class entity in the same factory, not a separate application. The engine reuses the gateway, workflow engine, budget controls, knowledge architecture, provenance system, Creative Studio, research missions, evaluation framework, capability registry and commercial intelligence. It adds brand-specific entities, workflows, rubrics, lifecycle controls and an interface section (Brand Incubator).

Brands are **not** bound to Pledger Customs' equipment, aesthetic or markets. Pledger Customs is one possible manufacturing and creative provider for a brand, alongside outsourced partners and future capabilities.

## Brand pipeline layer
Brand work runs as its own configurable layer group with independent budget, schedule, throughput limits and quality thresholds (settings), so it cannot starve the idea pipeline and vice versa:

| Brand stage group | Lifecycle stages | Who acts |
| --- | --- | --- |
| B-discovery | 1 Discovery, 2 Concept generation, 3 Automatic categorization, 4 Preliminary evaluation | Factory |
| B-development | 5 Identity, 6 Visual, 7 Collections, 8 Commercial research, 9 Feasibility, 10 Strategic development | Factory, within budget |
| B-review | 11 Human review | Stephan |
| B-validation | 12 Market validation | Factory designs tests; **any public test needs authorization** |
| B-launch | 13 Launch approval, 14 Active brand, 15 Expansion | Stephan authorizes; operation becomes a business profile (ADR 0015) |

**Dormant** is a state reachable from any stage before launch. A dormant brand keeps everything. Re-evaluation is triggered by: a capability changing class (for example equipment becoming current or a supplier verified), a new market signal or research finding linked to the brand's themes or audiences, a budget change, or a periodic review (default quarterly). Re-evaluation runs as a small research mission (ADR 0010) and may propose reactivation; it never reactivates spending beyond the brand layer's budget.

## Brand development record
Persistent, versioned, every field stored as a claim with a provenance class (ADR 0003 and the review's provenance rules): names and alternatives; concept; purpose; mission; vision; short- and long-term goals; core values; philosophy; story; slogan and tagline; personality; target audience; personas; emotional appeal; positioning; differentiation; unique selling proposition; pricing position; revenue streams; expansion opportunities.

## Identity, visuals and collections
- Visual identity work is a set of Creative Studio briefs owned by the brand: primary and secondary logos, symbols and monograms, typography system, palette, signature style, patterns and textures, packaging, labels, website and social concepts, advertising concepts, photography direction, and a generated brand guidelines document. Several visual directions per brand, each evaluated and versioned.
- Each brand has its own **brand profile** (palette, type, voice, style references) that the Studio uses instead of Pledger Customs' profile. A brand-distinctness check compares new identities against other brands in the portfolio and Pledger's own.
- Collections belong to a brand; products belong to collections. Collection records hold name, mission and inspiration, signature products, artwork, specifications, materials, manufacturing requirements and capability classes, mockups, cost estimates, proposed prices, margins, target customers, differentiation and future collections.

## Quality: avoiding generic brands
A brand rubric scored with evidence, like the idea rubrics:
- **Coherence**: mission, values, personality, visuals and products support each other (judge checks each pair and cites the link).
- **Specificity (swap test)**: how easily the mission, values or story could belong to a different brand; measured by similarity to a corpus of generic statements and to other brands, plus a judge. High similarity fails the gate.
- **Name quality**: distinctiveness, pronounceability, memorability, non-descriptiveness, and screening risk.
- **Audience truth**: personas grounded in sourced research or labelled as assumption.
- **Commercial case**: market, competition, demand, barriers, startup capital, feasibility, outsourcing options, acquisition strategy, profitability, scalability, growth, all with provenance.
Speculative brands with little market evidence are preserved and scored on originality and coherence, like the experimental lane.

## Availability screening, stated honestly
| Screening | Source approach | Status of result |
| --- | --- | --- |
| Trademark | Knock-out search of official public trademark data (to be confirmed in Phase research: USPTO open data and search tools) for identical and similar marks in relevant classes | **Preliminary screening only. Never legal clearance.** Every report says so; launch requires review by an attorney |
| Domain | Public registration data (RDAP) for chosen extensions | Point-in-time; availability can change at any moment |
| Social usernames | Only where a platform offers a permitted method; otherwise listed for manual checking | Marked unverified unless checked by a person |
No screening tool registers, reserves or purchases anything.

## Portfolio organization
The knowledge graph gains brand, collection, product, market, audience and style nodes. Workflows detect and propose: an idea that could become a brand; a cluster of ideas that could form a cohesive brand; a product that fits an existing brand; two brands that overlap excessively (merge or differentiate proposal); a brand that could expand to another market; a capability change or verified supplier that unlocks a brand. Every brand stores its **lineage**: the ideas, missions, sources and decisions that contributed to it.

## Operational authority
The factory may research, conceive, design, categorize and develop brands within authorized budgets. It has no ability to register businesses, buy domains, file trademarks, create public accounts, contact suppliers or anyone else, publish products, run public tests or commit money. Any future integration that does such things is draft-only behind a named human authorization recorded in the audit log.
