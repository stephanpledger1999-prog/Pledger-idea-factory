# Acceptance criteria register

Every criterion, how it is verified, and its current status. Status values: **Not started**, **In progress**, **Passing** (automated evidence linked), **Failing**, **Accepted** (Stephan signed off). Updated with each change that affects an item.

Last updated: 2026-12-09. Nothing has been built; every item is Not started.

## Guarantees (ADRs 0004, 0006, 0007, 0011)
| ID | Criterion | Verification | Milestone | Status |
| --- | --- | --- | --- | --- |
| G-01 | With 500 concurrent reservation attempts against a $1.00 budget, reserved plus settled never exceeds $1.00 | Concurrency test + property-based test | M1 | Not started |
| G-02 | No operation reaches `armed` after an emergency stop commits; operations armed before it are listed in the stop report | Concurrency test with stop injected at random points (1,000 trials) | M1 | Not started |
| G-03 | With the database unreachable, the gateway sends no request | Fault-injection test against mock provider | M1 | Not started |
| G-04 | A reservation released by the TTL sweeper can never be armed afterwards | Concurrency test racing sweeper and late arm | M1 | Not started |
| G-05 | After a crash between send and settle, a recovered step does not resend a `succeeded` operation, marks an `armed` one `uncertain`, and retries only with a new reservation | Fault-injection test, kill points before and after send | M1 | Not started |
| G-06 | Reserve and settle transactions apply exactly once across crashes and DBOS recovery | Fault-injection test on DBOS datasource transactions | M1 | Not started |
| G-07 | Uncertain operations stay counted at their full reservation until reconciled | Integration test | M1 | Not started |
| G-08 | Emergency stop commits within 1 second while 200 workers are reserving and arming | Load test, p99 of 100 trials | M1 | Not started |
| G-09 | Pause and stop prevent new arms immediately; stop cancels workflows at the next step boundary | Integration test | M1 | Not started |
| G-10 | A development process cannot load production configuration or keys | Integration test + configuration review | M1 | Not started |
| G-11 | Per-step retry caps are enforced and every attempt appears in the ledger | Integration test | M1 | Not started |

## Vertical slice (milestone M2)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| V-01 | Every generated idea is validated against its schema; invalid outputs are retried, then recorded as failures, never stored as ideas | Recorded-response tests with malformed outputs | Not started |
| V-02 | Ideas persist with version history, and every claim has a provenance class | Integration test + 50-idea inspection | Not started |
| V-03 | Every idea gets facets and at least one theme or an unsorted flag; themes are created automatically; the taxonomy on any past timestamp reconstructs from the change log | Integration test + human audit of 50 ideas (at least 80% sensible) | Not started |
| V-04 | Duplicate detection: recall at least 90%, false merges at most 5% on a 100-pair seeded set | Evaluation script | Not started |
| V-05 | Relationship edges are created on ingest; at least 75% of 20 sampled edges judged sensible | Integration test + human audit | Not started |
| V-06 | Hybrid search on a 30-query benchmark: recall@10 at least 0.8; p95 under 1 second at 10,000 ideas | Evaluation script + load test | Not started |
| V-07 | At least 20 ideas get a basic visual concept with full lineage (brief, provider, model, seed, cost, license terms) | Live run + inspection | Not started |
| V-08 | Every paid call appears in the ledger; ledger totals equal the sum of provider-reported usage in responses, and match provider dashboards within 5% where available | Reconciliation script | Not started |
| V-09 | Metrics report shows generated versus distinct ideas, duplication rate, category audit and retrieval scores | Report reviewed by Stephan | Not started |
| V-10 | A 500-idea run completes within the authorized development budget; an emergency stop exercised mid-run produces a correct stop report and a clean resume | Live run + report | Not started |

## Phase 1 completion (milestone M3)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| F-01 | A backup restores onto plain PostgreSQL outside the hosting provider and passes integrity checks; files restore from owned storage | Restore drill | Not started |
| F-02 | Two named users sign in with two-factor authentication; roles enforced | Interface tests | Not started |
| F-03 | Every setting change (budgets, lanes, capacities, schedules, priorities) is applied on the next cycle and recorded in the audit log | Integration + interface tests | Not started |
| F-04 | Status page shows running work, spend by layer today, uncertain spend and items waiting on people | Interface test + review | Not started |
| F-05 | Pause, stop, resume and emergency stop work from the interface with the semantics of ADR 0006 | Interface + integration tests | Not started |
| F-06 | Secret scanning finds no keys in the repository history | CI check | Not started |
| F-07 | Full test suite runs in CI on every change | CI configuration | Not started |
| F-08 | Equipment becomes `current` only through a human verification record | Integration test | Not started |
| F-09 | Outsourced production cannot be authorized without a verified, unexpired supplier record | Integration test | Not started |

## Later phases
Phase 2 to 6 criteria from the approved architecture review are copied here, with IDs, when each phase is planned in detail after the M2 slice report.
