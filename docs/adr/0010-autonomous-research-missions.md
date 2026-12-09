# ADR 0010: Autonomous research missions

- Status: Accepted
- Date: 2026-12-09

## Decision
The planner can establish **research missions**: bounded, persistent investigations with their own objective and budget.

### Mission types
Market research, creative exploration, product development, collection development, material research, manufacturing research, competitive analysis, equipment and outsourcing opportunity analysis, commercial feasibility evaluation.

### Every mission record has
| Field | Meaning |
| --- | --- |
| Objective | One sentence stating what the mission must find out or produce |
| Type and scope | Mission type; themes, facets, capabilities or questions in scope; explicit exclusions |
| Budget | Dollar cap drawn from the mission budget pool, reserved per iteration (ADR 0006) |
| Iteration limit | Maximum number of iterations (each iteration is one workflow run) |
| Completion criteria | Typed and checkable, for example "at least 10 qualified distinct ideas in theme X", "answer question Q with at least 3 sourced claims", "compare at least 4 verified suppliers" |
| Origin | What prompted it: a knowledge gap, a growing theme, an empty diversity cell, ideas blocked by capability, stale claims, a human request, or a previous mission |
| Parent mission | For follow-ups; the depth of the follow-up chain is recorded |
| Findings | Persistent outputs: ideas, claims with provenance, sources, relationships, and a written summary |
| Outcome | Completed, criteria not met (with reason), budget exhausted, iteration limit reached, or cancelled |

### Lifecycle
Proposed, then approved (automatically or by a human), active, then finished with one of the outcomes above. Each iteration reviews progress against the completion criteria before starting the next.

### Autonomy limits
- The planner may auto-start a mission when its budget is at or below the per-mission automatic cap (setting, suggested $2) and the monthly mission pool (setting, suggested $15 within the development and qualification budgets) has room. Larger missions are proposals.
- Follow-up missions are proposed with a rationale citing the findings that motivated them. Chains deeper than a set depth (default 3) without a human look are paused for review.
- Missions use the same gateway, reservations and emergency stop as everything else. A mission cannot raise its own budget or change any human-owned setting.

### Where missions come from
Weekly, the planner scans the knowledge base for: empty or weak diversity-map cells, themes growing fast or with high qualification rates, high-value ideas blocked by capability, claims past their expiry, contradictions, and unanswered questions recorded in earlier findings. Each candidate is scored by expected value per dollar; the top candidates become proposals or auto-started missions.
