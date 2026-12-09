# ADR 0003: Postgres as system of record; data ownership and portability

- Status: Accepted
- Date: 2026-12-09

## Decision
- PostgreSQL 16+ with `pgvector` is the single system of record: ideas, claims, knowledge structures, embeddings, graph edges, workflow checkpoints, budget ledger, external operations, settings and audit log.
- The core uses only standard PostgreSQL features and `pgvector`. Provider-specific features (for example a hosting provider's auth schema, edge functions or proprietary extensions) are not used by the core. User records live in our own tables even if a hosted auth service is used.
- Files go to S3-compatible object storage, addressed by content hash, behind a storage adapter.
- Owned backups: a nightly logical dump and file sync to storage in an account Pledger Customs controls, independent of the hosting provider. A documented restore onto plain PostgreSQL outside the hosting provider is tested quarterly and before any production launch.
- Exports in open formats (SQL dump, JSON/CSV for records, original files for assets) are available on demand.

## Why
Stephan requires ownership and portability. One store keeps transactions simple (a reservation and the step using it can commit together).

## Revisit when
Vector or graph workloads outgrow Postgres (unlikely below millions of ideas), measured by retrieval latency criteria in the acceptance register.
