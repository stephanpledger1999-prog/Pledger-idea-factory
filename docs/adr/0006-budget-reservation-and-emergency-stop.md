# ADR 0006: Budget reservation, dispatch arming and emergency stop

- Status: Accepted (design). Every guarantee below is **unverified** until its acceptance register item passes.
- Date: 2026-12-09

## Problem
Many workflows call paid APIs concurrently. Three things race: (1) a worker reserving budget, (2) an operator activating emergency stop, (3) the worker actually sending the request. A naive design checks the stop flag at reservation time, then sends later; a stop that lands in between would not prevent the send.

## Decision: reserve, arm, send, settle

State lives in PostgreSQL:

- `control_state`: one row per environment: `mode` (`running`, `paused`, `stopped`, `emergency`) and `epoch` (integer, incremented on every stop or emergency).
- `budget`: one row per scope (global day, global month, layer, mission, workflow run) with `limit`, `reserved`, `settled`.
- `external_operation`: one row per paid call attempt: `state` (`reserved`, `armed`, `succeeded`, `failed`, `uncertain`, `cancelled`), `reservation_amount`, `epoch_at_reserve`, `armed_at`, `idempotency_key`.

### 1. Reserve (one datasource transaction)
1. Lock the needed `budget` rows `FOR UPDATE` **in ascending id order** (prevents deadlocks).
2. For every row require `settled + reserved + estimate <= limit`; otherwise abort and defer the work.
3. `SELECT mode, epoch FROM control_state ... FOR SHARE`. If `mode != running`, abort: no reservation.
4. Increase `reserved`; insert `external_operation` with `state = reserved`, `epoch_at_reserve = epoch`.
5. Commit.

Revised 2026-12-09: control_state is locked **last**, not first. When it was locked first, every reserver waiting in the queue for a busy budget row already held its share lock on control_state, so an emergency stop had to wait for that whole queue (test G-08 hung with 80 workers on one budget). With control_state last, the share lock is held only for the final statements, and G-08 measured p99 16 ms. Arm already locks its operation row before control_state.

### 2. Arm (separate short transaction, immediately before sending)
1. `SELECT mode, epoch FROM control_state ... FOR SHARE`.
2. `SELECT ... FROM external_operation WHERE id = ? FOR UPDATE`; require `state = reserved`.
3. If `mode != running` or `epoch != epoch_at_reserve`: set `state = cancelled`, release the reservation, commit, **do not send**.
4. Otherwise set `state = armed`, `armed_at = now()`, commit, then send.

### 3. Emergency stop (one transaction)
1. `UPDATE control_state SET mode = 'emergency', epoch = epoch + 1`.
   This takes a row lock that conflicts with the `FOR SHARE` locks held by in-progress reserve and arm transactions, so it waits for them to finish, and every reserve or arm transaction that starts afterwards sees the new mode.
2. Commit. Then publish a `NOTIFY` so workers abort in-flight HTTP requests and stop dequeuing, and record the set of operations in state `armed` at that moment in the stop report.

### 4. Settle (datasource transaction after the response)
Record actual cost from reported usage, set `state = succeeded` or `failed`, move the actual amount from `reserved` to `settled`, release the remainder.

## Guarantees and their limits
| Guarantee | Holds because | Limit |
| --- | --- | --- |
| G-01 Reserved plus settled spend never exceeds any budget row | Row locks serialize reservations; check and increment in one transaction | Only as accurate as the worst-case estimate (ADR 0007) |
| G-02 No operation is armed after an emergency stop commits | Arm re-reads `control_state` under a lock that conflicts with the stop's update | Operations armed **before** the stop committed may still be sent; they are listed in the stop report |
| G-03 Fail-closed: with the database unreachable, nothing is sent | Sending requires a committed arm | n/a |
| G-04 A reservation whose worker died before arming is released safely | A sweeper cancels `reserved` operations older than a TTL using the same `FOR UPDATE` lock; a late arm then finds `state != reserved` and does not send | TTL must exceed the longest normal reserve-to-arm gap |
| G-08 Emergency stop commits within 1 second under load | Reserve and arm transactions are a few milliseconds | To be measured: PostgreSQL row-lock queuing under many `FOR SHARE` holders must be tested, not assumed |

Remaining exposure after an emergency stop: at most the operations already armed, bounded by the configured maximum in-flight paid calls (per worker times number of workers). Their reservations are already counted against the budget. A provider may bill a request it received even if we abort the connection.

## Outer safety layer
Provider-side spend limits where offered and a written key-revocation runbook. These do not depend on our code working.

## Pause and stop
`paused` and `stopped` use the same arming check, so neither can let a new paid call start after it commits. `paused` lets running steps finish; `stopped` also cancels workflows at their next step boundary.
