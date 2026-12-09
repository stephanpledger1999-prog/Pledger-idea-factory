# ADR 0001: Record architecture decisions

- Status: Accepted
- Date: 2026-12-09

## Decision
Significant technical decisions are recorded as numbered ADRs in `docs/adr/`. Human business decisions are recorded in `docs/log/decisions.md` and linked from the ADRs they affect. An ADR is never edited to change its decision; a new ADR supersedes it.

## Why
The factory is meant to be permanent infrastructure. Future maintainers, including future Claude sessions with no memory of this one, must be able to see why things are the way they are.
