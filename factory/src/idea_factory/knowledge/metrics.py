"""Slice metrics report (V-09; definitions in docs/metrics.md, ADR 0013).

Generated and distinct ideas are always reported side by side. A distinct idea is one
that is not a duplicate and has no `variant_of` edge to an earlier idea (the variant
threshold is the distinctness threshold, initially cosine 0.85).

The slice has no qualification layer yet, so "valuable discoveries" are not reported;
diversity coverage is computed over raw ideas and labelled as such.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg


@dataclass
class SliceMetrics:
    period_start: datetime
    period_end: datetime
    generated: int = 0
    exact_duplicates: int = 0
    near_duplicates: int = 0
    variants: int = 0
    distinct: int = 0
    by_lane: dict[str, dict[str, int]] = field(default_factory=dict)
    themes_active: int = 0
    themes_small: int = 0
    unsorted: int = 0
    theme_entropy_bits: float = 0.0
    facet_grid_coverage: float = 0.0
    mean_pairwise_distance: float | None = None
    generation_calls: int = 0
    generation_failures: int = 0
    calls_by_state: dict[str, int] = field(default_factory=dict)
    metered_usd: Decimal = Decimal(0)
    api_equivalent_usd: Decimal = Decimal(0)
    retrieval: dict[str, Any] | None = None
    # Structure (ADR 0018): wording-independent repetition.
    structure_labelled: int = 0
    structural_repeats: int = 0
    genuinely_distinct: int = 0
    effective_structures: float = 0.0
    top_structure_share: float = 0.0
    top_structures: list[tuple[str, int]] = field(default_factory=list)
    by_strategy: dict[str, dict[str, int]] = field(default_factory=dict)
    by_layer: dict[str, int] = field(default_factory=dict)
    # The embedding model similarity figures come from (ADR 0024): a hashing model measures
    # shared words, not meaning, so its figures are not semantic originality.
    similarity_model: str = "hashing-v1-512"
    # "Both": the word-overlap check also runs next to the semantic model.
    with_lexical: bool = False

    @property
    def similarity_basis(self) -> str:
        if self.similarity_model.startswith("hashing-"):
            return "lexical (shared words), not semantic"
        if self.with_lexical:
            return "semantic (local embedding model) and lexical (shared words), both checked"
        return "semantic (local embedding model)"

    @property
    def distinctness_rate(self) -> float:
        return self.distinct / self.generated if self.generated else 0.0

    @property
    def duplication_rate(self) -> float:
        dup = self.exact_duplicates + self.near_duplicates
        return dup / self.generated if self.generated else 0.0

    @property
    def unsorted_share(self) -> float:
        active = self.generated - self.exact_duplicates - self.near_duplicates
        return self.unsorted / active if active else 0.0


def _scalar(conn: psycopg.Connection, q: str, params: tuple[object, ...]) -> Any:
    row = conn.execute(q, params).fetchone()
    return None if row is None else row[0]


def compute(
    conn: psycopg.Connection,
    business_id: UUID,
    start: datetime,
    end: datetime,
    *,
    embedding_model: str | None = None,
    with_lexical: bool = False,
    retrieval: dict[str, Any] | None = None,
    sample: int = 400,
) -> SliceMetrics:
    m = SliceMetrics(period_start=start, period_end=end, retrieval=retrieval)
    m.with_lexical = with_lexical
    period = (business_id, start, end)
    rows = conn.execute(
        """SELECT i.lane::text,
                  count(*) AS generated,
                  count(*) FILTER (WHERE e.created_by = 'exact-hash') AS exact,
                  count(*) FILTER (WHERE i.status = 'duplicate'
                                   AND coalesce(e.created_by, '') <> 'exact-hash') AS near,
                  count(*) FILTER (WHERE i.status = 'active' AND EXISTS (
                      -- Edges point from the idea being linked to earlier ideas.
                      SELECT 1 FROM idea_edge v
                      WHERE v.source_id = i.id AND v.kind = 'variant_of')) AS variants
           FROM idea i
           LEFT JOIN idea_edge e ON e.source_id = i.id AND e.kind = 'duplicate_of'
           WHERE i.business_id = %s AND i.created_at >= %s AND i.created_at < %s
           GROUP BY i.lane ORDER BY i.lane""",
        period,
    ).fetchall()
    for lane, gen, exact, near, variants in rows:
        distinct = gen - exact - near - variants
        m.by_lane[lane] = {"generated": gen, "distinct": distinct}
        m.generated += gen
        m.exact_duplicates += exact
        m.near_duplicates += near
        m.variants += variants
        m.distinct += distinct

    _structure(conn, m, business_id, start, end)
    m.by_layer = {
        str(r[0]): int(r[1])
        for r in conn.execute(
            """SELECT layer::text, count(*) FROM idea WHERE business_id = %s
               AND status = 'active' GROUP BY layer ORDER BY layer""",
            (business_id,),
        )
    }

    m.themes_active = int(
        _scalar(
            conn,
            "SELECT count(*) FROM theme WHERE business_id = %s AND status = 'active'",
            (business_id,),
        )
        or 0
    )
    m.themes_small = int(
        _scalar(
            conn,
            """SELECT count(*) FROM theme t WHERE t.business_id = %s AND t.status = 'active'
             AND (SELECT count(*) FROM theme_membership m
                  WHERE m.theme_id = t.id AND m.removed_at IS NULL) < 3""",
            (business_id,),
        )
        or 0
    )
    m.unsorted = int(
        _scalar(
            conn,
            """SELECT count(*) FROM idea i
           WHERE i.business_id = %s AND i.created_at >= %s AND i.created_at < %s
             AND i.status = 'active'
             AND NOT EXISTS (SELECT 1 FROM theme_membership t
                             WHERE t.idea_id = i.id AND t.removed_at IS NULL)""",
            period,
        )
        or 0
    )
    counts = [
        int(r[0])
        for r in conn.execute(
            """SELECT count(*) FROM theme_membership t JOIN idea i ON i.id = t.idea_id
           WHERE i.business_id = %s AND i.created_at >= %s AND i.created_at < %s
             AND i.status = 'active' AND t.removed_at IS NULL
           GROUP BY t.theme_id""",
            period,
        )
    ]
    total = sum(counts)
    m.theme_entropy_bits = (
        -sum((c / total) * math.log2(c / total) for c in counts) if total else 0.0
    )

    grid = _scalar(
        conn,
        """SELECT count(DISTINCT (p.value, o.value))::float
                  / nullif((SELECT count(*) FROM facet_value WHERE facet = 'product_type')
                           * (SELECT count(*) FROM facet_value WHERE facet = 'occasion'), 0)
           FROM idea i
           JOIN idea_facet p ON p.idea_id = i.id AND p.facet = 'product_type'
           JOIN idea_facet o ON o.idea_id = i.id AND o.facet = 'occasion'
           WHERE i.business_id = %s AND i.created_at >= %s AND i.created_at < %s
             AND i.status = 'active'""",
        period,
    )
    m.facet_grid_coverage = float(grid or 0.0)

    if embedding_model is not None:
        m.similarity_model = embedding_model
        m.mean_pairwise_distance = _mean_pairwise_distance(
            conn, business_id, start, end, embedding_model, sample
        )

    ops = conn.execute(
        """SELECT state, count(*), coalesce(sum(actual_usd), 0),
                  coalesce(sum((result->>'api_equivalent_usd_estimate')::numeric), 0)
           FROM external_operation
           WHERE workflow IN ('raw_discovery', 'theme_curation', 'structure_labeling',
                              'qualification', 'development')
             AND created_at >= %s AND created_at < %s
           GROUP BY state""",
        (start, end),
    ).fetchall()
    for state, n, usd, api_eq in ops:
        m.calls_by_state[state] = int(n)
        m.generation_calls += int(n)
        m.metered_usd += Decimal(usd)
        m.api_equivalent_usd += Decimal(api_eq)
    m.generation_failures = int(
        _scalar(
            conn,
            """SELECT count(*) FROM generation_failure
           WHERE business_id = %s AND created_at >= %s AND created_at < %s""",
            period,
        )
        or 0
    )
    return m


def _structure(
    conn: psycopg.Connection, m: SliceMetrics, business_id: UUID, start: datetime, end: datetime
) -> None:
    from idea_factory.knowledge.structure import stats

    st = stats(conn, business_id)
    m.effective_structures = st.effective_structures
    m.top_structure_share = st.top_share
    m.top_structures = st.top[:5]
    rows = conn.execute(
        """SELECT i.id, coalesce(sf.value, 'gift_product (before strategies)'),
                  EXISTS (SELECT 1 FROM idea_structure s WHERE s.idea_id = i.id),
                  i.status = 'active' AND NOT EXISTS (
                      SELECT 1 FROM idea_edge e WHERE e.source_id = i.id
                      AND e.kind IN ('variant_of', 'duplicate_of'))
           FROM idea i
           LEFT JOIN idea_facet sf ON sf.idea_id = i.id AND sf.facet = 'strategy'
           WHERE i.business_id = %s AND i.created_at >= %s AND i.created_at < %s""",
        (business_id, start, end),
    ).fetchall()
    for idea_id, strategy, labelled, distinct in rows:
        row = m.by_strategy.setdefault(
            strategy, {"generated": 0, "distinct": 0, "structural_repeats": 0, "genuine": 0}
        )
        row["generated"] += 1
        repeat = idea_id in st.repeats
        if labelled:
            m.structure_labelled += 1
        if repeat:
            m.structural_repeats += 1
            row["structural_repeats"] += 1
        if distinct:
            row["distinct"] += 1
            if labelled and not repeat:
                m.genuinely_distinct += 1
                row["genuine"] += 1


def _mean_pairwise_distance(
    conn: psycopg.Connection,
    business_id: UUID,
    start: datetime,
    end: datetime,
    model: str,
    sample: int,
) -> float | None:
    rows = conn.execute(
        """SELECT e.idea_id FROM embedding e JOIN idea i ON i.id = e.idea_id
               AND e.version = i.current_version
           WHERE e.business_id = %s AND e.model = %s AND i.status = 'active'
             AND i.created_at >= %s AND i.created_at < %s""",
        (business_id, model, start, end),
    ).fetchall()
    ids = [r[0] for r in rows]
    if len(ids) < 2:
        return None
    if len(ids) > sample:
        ids = random.Random(0).sample(ids, sample)  # noqa: S311 - reproducible sample
    value = _scalar(
        conn,
        """SELECT avg(a.vec <=> b.vec) FROM embedding a JOIN embedding b
               ON a.idea_id < b.idea_id AND a.model = b.model
           WHERE a.model = %s AND a.idea_id = ANY(%s) AND b.idea_id = ANY(%s)""",
        (model, ids, ids),
    )
    return None if value is None else float(value)


def render_markdown(m: SliceMetrics) -> str:
    states = ", ".join(f"{k} {v}" for k, v in sorted(m.calls_by_state.items())) or "none"
    api_eq = f"${m.api_equivalent_usd:.2f}"
    lines = [
        f"# Slice metrics, {m.period_start:%Y-%m-%d %H:%M} to {m.period_end:%Y-%m-%d %H:%M} UTC",
        "",
        "## Generated versus distinct",
        f"Similarity model: {m.similarity_model}, {m.similarity_basis}. Near-duplicates and "
        "variants were judged when each idea was stored, by the model active then.",
        "",
        "| Measure | Value |",
        "| --- | --- |",
        f"| Generated ideas | {m.generated} |",
        f"| Distinct ideas | {m.distinct} |",
        f"| Distinctness rate | {m.distinctness_rate:.0%} |",
        f"| Exact repeats | {m.exact_duplicates} |",
        f"| Near-duplicates | {m.near_duplicates} |",
        f"| Variants of earlier ideas | {m.variants} |",
        f"| Duplication rate | {m.duplication_rate:.0%} |",
        "",
        "| Lane | Generated | Distinct |",
        "| --- | --- | --- |",
        *(f"| {lane} | {v['generated']} | {v['distinct']} |" for lane, v in m.by_lane.items()),
        "",
        "## Pipeline layers (whole library, active ideas)",
        "| Layer | Ideas |",
        "| --- | --- |",
        *(f"| {k} | {v} |" for k, v in m.by_layer.items()),
        "",
        "## Structure (wording-independent)",
        "| Measure | Value | Healthy range |",
        "| --- | --- | --- |",
        f"| Ideas with a structure label | {m.structure_labelled} of {m.generated} | all |",
        f"| Structural repeats (5+ earlier ideas share the full structure) | "
        f"{m.structural_repeats} | falling |",
        f"| Genuinely distinct (labelled, not a variant, not a structural repeat) | "
        f"{m.genuinely_distinct} | rising |",
        f"| Effective number of structures (whole library) | {m.effective_structures:.1f} | "
        "rising |",
        f"| Share held by the most common structure | {m.top_structure_share:.0%} | under 10% |",
        "",
        "Most common structures:",
        "",
        *(f"- {sig} ({n})" for sig, n in m.top_structures),
        "",
        "| Strategy | Generated | Distinct by wording | Structural repeats | Genuinely distinct |",
        "| --- | --- | --- | --- | --- |",
        *(
            f"| {k} | {v['generated']} | {v['distinct']} | {v['structural_repeats']} | "
            f"{v['genuine']} |"
            for k, v in sorted(m.by_strategy.items())
        ),
        "",
        "## Categories",
        "| Measure | Value | Healthy range |",
        "| --- | --- | --- |",
        f"| Active themes | {m.themes_active} | |",
        f"| Themes with fewer than 3 ideas | {m.themes_small} | |",
        f"| Unsorted share | {m.unsorted_share:.0%} | under 15% |",
        f"| Theme entropy (bits) | {m.theme_entropy_bits:.2f} | not falling between "
        "curations (a curation merge lowers it by design) |",
        f"| Product type x occasion coverage (raw ideas) | {m.facet_grid_coverage:.0%} | rising |",
        "| Mean pairwise semantic distance | "
        + ("n/a" if m.mean_pairwise_distance is None else f"{m.mean_pairwise_distance:.3f}")
        + " | not falling |",
        "",
        "## Generation calls and cost",
        "| Measure | Value |",
        "| --- | --- |",
        "| Calls, generation and theme curation (all businesses) | "
        f"{m.generation_calls} ({states}) |",
        f"| Outputs or items rejected by validation | {m.generation_failures} |",
        f"| Metered spend | ${m.metered_usd:.2f} |",
        f"| Subscription usage, API-equivalent estimate (not money spent) | {api_eq} |",
    ]
    if m.retrieval:
        lines += ["", "## Retrieval", "| Measure | Value |", "| --- | --- |"]
        lines += [f"| {k} | {v} |" for k, v in m.retrieval.items()]
    lines += [
        "",
        "Not yet measured in the slice: valuable discoveries (needs the qualification layer), "
        "category audit pass rate (needs a human audit), duplicate-detection recall (needs "
        "the seeded set and a semantic model).",
    ]
    return "\n".join(lines) + "\n"
