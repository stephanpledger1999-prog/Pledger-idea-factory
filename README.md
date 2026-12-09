# Pledger Customs Idea Factory

The autonomous creative, research, development and innovation system of Pledger Customs.

**Status (2026-12-09): Milestone M0, project setup. No application code exists yet.**
Nothing in this repository is functional until the acceptance criteria register says so.

## Where to start

| Document | Purpose |
| --- | --- |
| [Architecture review](https://claude.ai/artifact/Lmsm2vWxTYdu5aZs4GT7Mg) | Approved architecture (revision 2, approved 2026-12-09) |
| [docs/adr/](docs/adr/) | Architecture decision records |
| [docs/milestones.md](docs/milestones.md) | Implementation milestones, including the early vertical slice |
| [docs/acceptance-register.md](docs/acceptance-register.md) | Every acceptance criterion, how it is verified, and its current status |
| [docs/testing-standards.md](docs/testing-standards.md) | Testing rules and definition of done |
| [docs/metrics.md](docs/metrics.md) | Creative intelligence indicators and how they are computed |
| [docs/dependencies-and-authorizations.md](docs/dependencies-and-authorizations.md) | Everything that needs Stephan's authorization before use |
| [docs/environment.md](docs/environment.md) | Development environment inspection and setup |
| [docs/log/progress.md](docs/log/progress.md) | Progress log |
| [docs/log/decisions.md](docs/log/decisions.md) | Decision log (human decisions and ADR index) |
| [docs/known-limitations.md](docs/known-limitations.md) | Incomplete functionality, technical debt, unverified assumptions |

## Repository layout

```
factory/      Python 3.12 factory engine: API, workflows, gateway, knowledge (not started)
interface/    Next.js command center (not started; Phase 1 milestone M3)
infra/dev/    Local development environment scripts (not started)
scripts/      Developer utilities (not started)
docs/         Decisions, plans, standards, registers and logs
```

The planned module layout inside `factory/` is described in [ADR 0002](docs/adr/0002-repository-layout-and-languages.md).

## Ground rules

1. No paid service is activated and no charge is incurred without Stephan's explicit authorization.
2. Development and production are separate environments with separate keys, databases and budgets.
3. A guarantee is unverified until the test listed for it in the acceptance register passes.
4. Placeholder or partial functionality is never described as complete.
