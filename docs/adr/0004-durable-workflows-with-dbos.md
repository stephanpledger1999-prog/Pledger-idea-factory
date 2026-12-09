# ADR 0004: Durable workflows with DBOS

- Status: Accepted; spike done 2026-12-09 with DBOS Transact 3.7.0 (G-05, G-06, G-09 pass). Datasource transactions use READ COMMITTED, which the ledger's locking design requires.
- Date: 2026-12-09

## Decision
Use DBOS Transact (Python, open source) for durable workflows, queues, scheduling and recovery, with its system database in the same PostgreSQL instance (separate schema).

## Semantics we rely on (from DBOS documentation, to be verified by our own tests)
- Workflows resume from the last completed step after a crash.
- Steps run **at least once**: a step can re-execute if the process dies after its side effects but before its checkpoint.
- Datasource transactions commit **exactly once**: application writes and the DBOS record commit atomically.
- Queues enforce concurrency limits; workflows can be cancelled and resumed.

Source: DBOS documentation, workflow and transaction tutorials (docs.dbos.dev), read 2026-12-09.

## Consequences
- All ledger and state changes that must not double-apply are datasource transactions.
- External calls are steps and therefore at-least-once; ADR 0007 defines how that is made safe and visible.
- Cancellation takes effect at step boundaries, not mid-step; ADR 0006 covers stopping in-flight paid calls.

## Verification
Acceptance register items G-05, G-06 and G-09. If the spike shows behavior different from the documentation, this ADR is revised before further building. Fallback option: Temporal.

## Spike findings (2026-12-09)
- DBOS 3.x replaced `@DBOS.transaction` with datasources (`SQLAlchemyDatasource`). The ledger (plain psycopg) runs inside the datasource transaction by using the session's underlying psycopg connection, so its `transaction()` blocks become savepoints.
- The session must have begun its transaction before the ledger runs. Otherwise psycopg starts and commits its own top-level transaction, outside DBOS's exactly-once record. The first spike run hit exactly this (a duplicate reservation). `_reserve_tx` now begins the session and refuses to run unless the connection is inside a transaction.
- The system database shares the application database (schema `dbos`). No DBOS cloud, Conductor or enterprise feature is used.
