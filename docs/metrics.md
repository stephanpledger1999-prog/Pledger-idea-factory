# Creative intelligence metrics

All thresholds below are **initial values**, to be calibrated against Stephan and Dani's judgments. Each metric is computed per period (week and month) and can be sliced by lane, strategy, theme, mission and layer. Status: defined, not implemented.

## Productivity: generated versus distinct

| Term | Definition |
| --- | --- |
| Generated ideas | Idea records created in the period, including duplicates and variants |
| Distinct ideas | Generated ideas not folded into an existing idea as a duplicate, and whose most similar earlier idea is below the distinctness threshold (initial cosine similarity 0.85, calibrated) |
| Distinctness rate | Distinct ideas / generated ideas |
| Valuable discovery | A distinct idea that reaches the qualified layer with an originality score at or above threshold. Later tiers: approved by a human; prototyped; sold |

## Indicators

| Indicator | How it is measured | Initial healthy range |
| --- | --- | --- |
| Meaningful originality | Share of distinct qualified ideas with novelty (1 minus max similarity to the corpus and the competitor set) at or above threshold **and** a coherence score of at least 3 of 5; calibrated by human "is this meaningfully new?" ratings | Rising or stable |
| Creative diversity | (a) Diversity-map coverage: share of facet-grid cells holding a qualified idea; (b) mean pairwise semantic distance of the period's distinct ideas; (c) Shannon entropy of new ideas across themes; (d) the same three on image embeddings for visual concepts | Not falling for 3 consecutive weeks |
| Semantic duplication | Share of generated ideas folded as duplicates; precision and recall of duplicate detection on a seeded test set | Recall at least 90%, false merges at most 5% |
| Visual duplication | Share of new images within a perceptual-hash distance or image-embedding similarity threshold of an existing asset | Tracked; threshold calibrated in Phase 3 |
| Category quality | Human audit pass rate on sampled assignments; intra- versus inter-theme similarity; unsorted-pool share; automatic changes per week; themes with fewer than 3 members | Audit at least 80%; unsorted under 15% |
| Knowledge retrieval quality | A benchmark of at least 50 queries with human relevance judgments: recall@10, nDCG@10, mean reciprocal rank; p95 latency | Recall@10 at least 0.8; p95 under 1 s |
| Cross-domain innovation | Share of qualified ideas whose themes or facets come from clusters at least a set distance apart, and the share of those rated interesting | Tracked from Phase 5 |
| Development quality | Share of developed concepts passing the completeness checklist (required fields, share of sourced claims, visual checks); human packet rating; send-back rate | Completeness at least 90% |
| Commercial usefulness | Reported in separate signal classes: taste (approval rate), practical (prototype rate), commercial (test-sale conversion, revenue and margin per idea). Never combined into one number | Tracked; commercial from Phase 6 |
| Cost per valuable discovery | AI spend attributable to discovery and qualification / valuable discoveries, per tier | Tracked; trend matters more than level |

## Diminishing returns
For each strategy, lane, theme and mission type, the factory tracks **marginal yield**: valuable discoveries per dollar over a rolling 2-week window, compared with its 8-week average. A source is flagged as saturating when marginal yield falls below 50% of its average for 2 consecutive windows, or when its duplication rate rises above 30%. Responses follow ADR 0009: budget moves within bands are automatic and logged; larger changes are proposals with the evidence attached. The weekly digest lists saturating and improving sources.

## Brand indicators (ADR 0014)
| Indicator | How it is measured |
| --- | --- |
| Brand specificity | Swap-test similarity of mission, values and story to a generic-statement corpus and to other brands; blind human audit pass rate |
| Brand coherence | Judge scores for each pair of mission, values, personality, visuals and products, with cited links |
| Brand distinctness | Name, visual and positioning similarity to other brands in the portfolio and to Pledger Customs |
| Brand portfolio diversity | Spread of brands across discovered industries, audiences and price positions |
| Cost per developed brand | AI and image spend per brand reaching each stage group |
| Dormant reactivation yield | Share of re-evaluated dormant brands that advance a stage after reactivation |
