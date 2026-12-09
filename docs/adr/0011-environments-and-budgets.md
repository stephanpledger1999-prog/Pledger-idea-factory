# ADR 0011: Separate development and production environments

- Status: Accepted
- Date: 2026-12-09

## Decision
| | Development | Production |
| --- | --- | --- |
| Database | Local PostgreSQL 16 + pgvector in the development environment | Hosted PostgreSQL (planned: Supabase Pro), activated only with Stephan's authorization |
| Provider keys | Separate development keys with their own provider-side spend limits | Separate production keys |
| Budget | Development budget, set by Stephan per milestone | $200 a month proposed ceiling, configurable |
| Default adapters | Mock adapters; real adapters only when a dev key is authorized | Real adapters |
| Data | Synthetic and test data; may be reset | Real knowledge base, backed up and exported |

Rules:
- No code path lets a development process read production keys or write to the production database.
- The environment name is part of every ledger row and every log line.
- No paid service, subscription or charge is activated in either environment without Stephan's explicit authorization (see `docs/dependencies-and-authorizations.md`).
