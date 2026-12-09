# Known limitations, technical debt and unverified assumptions

Kept current with every change. Nothing here is hidden from status reports.

Last updated: 2026-12-09.

## Incomplete functionality
- Almost everything. The only application code is the subscription-backend proof of concept (`factory/src/idea_factory/adapters/claude_cli/`), tested against a simulated CLI. It is not yet connected to any workflow, database, routing or budget ledger.
- The usage gate keeps its state in memory; it must move to Postgres before more than one worker uses it (E-11).
- Windows process-group handling in the CLI runner is written but untested; tests run on Linux only.

## Unverified assumptions
| Assumption | Where | How it will be checked |
| --- | --- | --- |
| DBOS step and transaction semantics match its documentation | ADR 0004 | G-05, G-06, G-09 (M1 spike) |
| PostgreSQL row locking lets emergency stop commit quickly under heavy reservation load | ADR 0006 | G-08 |
| Worst-case cost estimates are true upper bounds for each provider | ADR 0007 | V-08 reconciliation |
| Cost estimates in the architecture review (about 10,000 raw ideas a month within $30) | Architecture review | V-10 and the M2 slice report |
| A local embedding model is good enough for duplicate detection and theme discovery | Milestone M2 | V-04, V-06 |
| Official trademark data can be searched programmatically in a permitted way for knock-out screening | ADR 0014 | Research task before BR-3 |
| Social platforms offer a permitted way to check username availability | ADR 0014 | Research task before BR-3; otherwise manual check |
| A specificity (swap) test can reliably catch generic brand statements | ADR 0014 | B-03 blind audit |
| Unattended, scheduled factory use of Claude Code on a consumer subscription is permitted | ADR 0016 | A-15: ask Anthropic; until then personal-batch mode only |
| `apiKeySource` reads `none` with `CLAUDE_CODE_OAUTH_TOKEN` (verified only for `claude auth login`) | ADR 0016 | Re-run smoke test after Stephan sets up a long-lived token |
| Per-window `resetsAt` sits under `unifiedWindows.<window>.resetsAt` (utilization location verified; reset field name not yet confirmed) | ADR 0016 | Inspect logs from the next real runs |
| `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` stops the CLI writing per-run memory folders under `~/.claude/projects` | runner.py | Check after next real run |
| Initial thresholds (distinctness 0.85 cosine, saturation rules) are sensible | docs/metrics.md | Calibration against human ratings in M2 and Phase 2 |

## Technical debt
- Each CLI call carries about 9,500 cached input tokens of Claude Code's own system prompt (measured 2026-12-09). Workflows should batch several items per call to use the subscription allowance efficiently; to be designed with the generation workflows.
- The CLI on Stephan's PC (2.1.280) is too old to report sign-in expiry dates (needs 2.1.318+); expiry alerts depend on updating it.

## Quarantined or failing tests
None.
