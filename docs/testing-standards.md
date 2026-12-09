# Testing standards

Status: adopted 2026-12-09. Applies to all code from milestone M1 onward.

## Principles
1. **A guarantee is unverified until a test demonstrates it.** Every guarantee in an ADR has an acceptance register item and a named test.
2. **Tests never spend money by default.** Paid providers are reached only by tests marked `live`, run deliberately, against the development budget.
3. **The database is never mocked** in integration tests. They run against real PostgreSQL 16 with pgvector.
4. **A failing or flaky test is a bug.** Tests are not skipped, deleted or marked expected-to-fail to get a green run; if one must be quarantined temporarily, it is logged in `known-limitations.md` with a reason and owner.
5. **Placeholder code is labeled.** Any unfinished path raises `NotImplementedError` with a reference to its milestone, and is listed in `known-limitations.md`.

## Test categories
| Category | What it covers | Tooling | Runs |
| --- | --- | --- | --- |
| Unit | Pure logic: scoring math, estimators, state machines, parsers | pytest | Every change |
| Property-based | Invariants such as "reserved plus settled never exceeds limit" over random operation sequences | Hypothesis | Every change |
| Integration | Database, migrations, workflows, gateway with mock adapters | pytest + real Postgres | Every change |
| Concurrency | Parallel reservations, stop during load, sweeper versus late arm | pytest + multiple processes | Every change (short), nightly (long) |
| Fault injection | Worker killed at every step boundary and around external calls; database unavailable | Custom harness that kills processes at named points | Every change (core set), nightly (full) |
| Contract | Every adapter of an interface passes the same behavior tests | pytest with recorded responses | Every change |
| Recorded-response | Workflows using recorded real provider responses, no network | pytest + recorded fixtures | Every change |
| Live smoke | A few real calls per adapter, within a fixed small budget | pytest `-m live` | Manually, before milestone sign-off |
| Evaluation | Calibration sets, retrieval benchmark, duplicate test set | Scripts producing metric reports | Per milestone, and before changing models or prompts |
| Migration | Every migration applies cleanly to an empty database and to a copy with data | pytest | Every change |
| Interface | Key user journeys | Playwright | From M3 |

## Static checks
- `ruff` for linting and formatting; `mypy --strict` on `core`, `ops`, `knowledge` and `adapters`.
- Secret scanning on every commit.
- Dependencies pinned with `uv.lock`; new dependencies are noted in the progress log.

## Coverage
- Branch coverage at least 90% for `ops` (ledger, gateway, controls) and `core`.
- At least 80% overall. Coverage is a floor, not the goal; the acceptance register is the goal.

## Definition of done for any change
1. Code, tests and docs updated together.
2. All automated checks pass locally and in CI.
3. Acceptance register entries touched by the change updated with evidence.
4. Anything incomplete, failing or unverified written in `known-limitations.md`.
5. Progress log entry for meaningful changes.
