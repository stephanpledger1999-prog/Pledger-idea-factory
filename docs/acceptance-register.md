# Acceptance criteria register

Every criterion, how it is verified, and its current status. Status values: **Not started**, **In progress**, **Passing** (automated evidence linked), **Failing**, **Accepted** (Stephan signed off). Updated with each change that affects an item.

Last updated: 2026-12-09. Only the E items marked Passing have evidence; everything else is Not started.

## Guarantees (ADRs 0004, 0006, 0007, 0011)
| ID | Criterion | Verification | Milestone | Status |
| --- | --- | --- | --- | --- |
| G-01 | With 500 concurrent reservation attempts against a $1.00 budget, reserved plus settled never exceeds $1.00 | Concurrency test + property-based test | M1 | Passing: 500 attempts from 50 concurrent workers + Hypothesis property test (`test_ledger.py`) |
| G-02 | No operation reaches `armed` after an emergency stop commits; operations armed before it are listed in the stop report | Concurrency test with stop injected at random points (1,000 trials) | M1 | Passing: 25 trials per run, 12 workers, stop at random points; 1,000 trials via `FACTORY_STOP_TRIALS=1000` (nightly job not yet set up) |
| G-03 | With the database unreachable, the gateway sends no request | Fault-injection test against mock provider | M1 | Passing: `test_safety_boundaries.py`; sending requires a committed arm, so an unreachable database or a cancelled operation sends nothing |
| G-04 | A reservation released by the TTL sweeper can never be armed afterwards | Concurrency test racing sweeper and late arm | M1 | Passing: sweeper racing 4 arming workers over 200 operations |
| G-05 | After a crash between send and settle, a recovered step does not resend a `succeeded` operation, marks an `armed` one `uncertain`, and retries only with a new reservation | Fault-injection test, kill points before and after send | M1 | Passing: kill points after arm, after send, after settle (`test_dispatch_recovery.py`) |
| G-06 | Reserve and settle transactions apply exactly once across crashes and DBOS recovery | Fault-injection test on DBOS datasource transactions | M1 | Passing for reserve (kill before and after commit). Settle runs inside the at-least-once step guarded by operation state, not as a datasource transaction; covered by G-05 cases |
| G-07 | Uncertain operations stay counted at their full reservation until reconciled | Integration test | M1 | Passing: ledger test and recovery tests |
| G-08 | Emergency stop commits within 1 second while 200 workers are reserving and arming | Load test, p99 of 100 trials | M1 | Passing with 80 workers (p99 16 ms locally); 200 workers needs connection pooling, not yet tested |
| G-09 | Pause and stop prevent new arms immediately; stop cancels workflows at the next step boundary | Integration test | M1 | Passing: pause, stop and emergency block reserve and arm; workflows check controls at each step boundary. Cancelling a workflow mid-step not yet tested |
| G-10 | A development process cannot load production configuration or keys | Integration test + configuration review | M1 | Passing: a development process refuses visible `FACTORY_PROD_*` variables and refuses a database marked for the other environment. Configuration review still due before production |
| G-11 | Per-step retry caps are enforced and every attempt appears in the ledger | Integration test | M1 | Passing: the attempt cap holds across crash recovery and every attempt is its own ledger row. The cap is set per dispatch request; per-workflow defaults come with M2 routing config |

## Vertical slice (milestone M2)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| V-01 | Every generated idea is validated against its schema; invalid outputs are retried, then recorded as failures, never stored as ideas | Recorded-response tests with malformed outputs | Passing (mock backend): per-item validation, failed outputs recorded in `generation_failure`, retried as a new ledger operation, stored once across crash recovery. Live run pending |
| V-02 | Ideas persist with version history, and every claim has a provenance class | Integration test + 50-idea inspection | In progress: integration tests pass (append-only versions, five provenance classes enforced in code and database, models cannot produce verified or sourced claims). 50-idea inspection pending a live run |
| V-03 | Every idea gets facets and at least one theme or an unsorted flag; themes are created automatically; the taxonomy on any past timestamp reconstructs from the change log | Integration test + human audit of 50 ideas (at least 80% sensible) | In progress: integration tests pass (themes created from suggestions, name and alias matching, rename, merge, undo, append-only change log, taxonomy rebuilt at past timestamps, unsorted list). Embedding-based theme matching and the 50-idea human audit pending |
| V-04 | Duplicate detection: recall at least 90%, false merges at most 5% on a 100-pair seeded set | Evaluation script | In progress: near-duplicate marking works with a lexical hashing embedder (tests pass). Recall and false-merge rates need a semantic model and the 100-pair seeded set |
| V-05 | Relationship edges are created on ingest; at least 75% of 20 sampled edges judged sensible | Integration test + human audit | In progress: variant_of and similar_to edges created on ingest (tests pass); 20-edge human audit pending |
| V-06 | Hybrid search on a 30-query benchmark: recall@10 at least 0.8; p95 under 1 second at 10,000 ideas | Evaluation script + load test | In progress: latency met (10,000 synthetic ideas, p95 65 ms locally with the hashing embedder; `test_search.py`). The 30-query recall benchmark needs real ideas and a semantic model |
| V-07 | At least 20 ideas get a basic visual concept with full lineage (brief, provider, model, seed, cost, license terms) | Live run + inspection | In progress: Codex backend, asset store and lineage built; tested against a simulated CLI (V-07 needs 20 live ideas) |
| V-08 | Every paid call appears in the ledger; ledger totals equal the sum of provider-reported usage in responses, and match provider dashboards within 5% where available | Reconciliation script | Not started |
| V-09 | Metrics report shows generated versus distinct ideas, duplication rate, category audit and retrieval scores | Report reviewed by Stephan | In progress: `cli report` produces generated versus distinct, duplication, category and cost measures (tests pass). Needs a live run and Stephan's review |
| V-10 | A 500-idea run completes within the authorized development budget; an emergency stop exercised mid-run produces a correct stop report and a clean resume | Live run + report | Passing 2026-12-09 on Stephan's PC: 500 new ideas in 76 min, $0 metered ($7.27 API-equivalent subscription usage); emergency stop at 250 new ideas let the one armed call finish, started nothing new, left 0 armed/uncertain/reserved rows; resume completed the remaining 240 |

## Phase 1 completion (milestone M3)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| F-01 | A backup restores onto plain PostgreSQL outside the hosting provider and passes integrity checks; files restore from owned storage | Restore drill | In progress: `backup --check` / `restore-check` built (ADR 0024, `test_backup.py`); container drill 2026-12-11 matched 90 tables, 475 rows, 192 foreign keys, 4 files. PC drill and off-machine storage (A-08) still to do |
| F-02 | Two named users sign in with two-factor authentication; roles enforced | Interface tests | Partial: per-operator passphrase sign-in (PR 8), remote requests refused until it is on, lockout persisted (ADR 0023, `test_api_auth.py`, `test_api_security_probe.py`). No two-factor yet. Earlier note: The M3 app has no accounts yet: it answers on 127.0.0.1 only, every change records a chosen operator name (Stephan, Dani), and changes need a same-machine header and origin (`test_api.py`). Not a substitute for sign-in |
| F-03 | Every setting change (budgets, lanes, capacities, schedules, priorities) is applied on the next cycle and recorded in the audit log | Integration + interface tests | Partial: budget limits, review capacity, routes (model, effort, timeout, concurrency), gates, backend enable and operators are changed through the app and audited (`test_api.py`). Lanes and schedules are not settable yet; no automated browser test |
| F-04 | Status page shows running work, spend by layer today, uncertain spend and items waiting on people | Interface test + review | Partial: Command Center shows mode, running job and calls in flight, ideas by layer and lane, review waiting, gates, 7-day creative metrics; Budgets shows 30-day spend by category and uncertain calls. Spend by layer per day is not shown; no automated browser test |
| F-05 | Pause, stop, resume and emergency stop work from the interface with the semantics of ADR 0006 | Interface + integration tests | Partial: buttons call `set_mode` (same function as the CLI), also end a job started from the app; API tests pass (`test_api.py`). No automated browser test; not yet tried against a live run from the app |
| F-06 | Secret scanning finds no keys in the repository history | CI check | Not started |
| F-07 | Full test suite runs in CI on every change | CI configuration | Partial: factory lint, types and tests, API schema drift, interface type check and build, secret scan run on every push and pull request. No browser tests yet |
| F-08 | Equipment becomes `current` only through a human verification record | Integration test | Not started |
| F-09 | Outsourced production cannot be authorized without a verified, unexpired supplier record | Integration test | Not started |

## Tenancy (milestone M1, ADR 0015)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| T-01 | Row-level security prevents a business from reading another business's private rows without a sharing grant | Integration test with two businesses | Passing (`test_tenancy.py`, applied to brands; later tables reuse `app_can_read`) |
| T-02 | A sharing grant exposes only its named data categories and is recorded with who authorized it | Integration test | Passing |
| T-03 | Moving a brand between businesses preserves all linked records, assets and history (no orphans, no copies) | Integration test | In progress: brand record and move event pass; linked collections and assets arrive with the brand engine |

## Brand Incubation Engine (ADR 0014)
| ID | Criterion | Verification | Milestone | Status |
| --- | --- | --- | --- | --- |
| B-01 | Every brand record field is stored with a provenance class; versions are append-only | Integration test + inspection of 20 brands | BR-1 | Not started |
| B-02 | Brand budget, schedule, throughput and quality settings are independent of the idea pipeline; exhausting one does not stop the other | Integration test | BR-1 | Not started |
| B-03 | Swap test: at least 80% of brands that pass the specificity gate are judged non-generic by Stephan in a blind audit of 20 | Human audit | BR-1 | Not started |
| B-04 | Industries and markets for brands are discovered and categorized automatically, with the same change log and undo as themes | Integration test + audit | BR-1 | Not started |
| B-05 | Dormant brands keep all data and are re-evaluated when a linked capability changes class or a linked signal arrives | Integration test | BR-1, BR-4 | Not started |
| B-06 | Each brand's visual directions use the brand's own profile, not Pledger Customs'; distinctness check flags identities too close to another brand | Integration test + audit | BR-2 | Not started |
| B-07 | Every trademark screening report states it is preliminary and not legal clearance; launch approval cannot be recorded without an attorney-review field | Interface and integration tests | BR-3 | Not started |
| B-08 | Domain and username results carry a timestamp and verification status; unverifiable usernames are marked for manual checking | Integration test | BR-3 | Not started |
| B-09 | No code path can register, purchase, file, publish, create accounts or contact third parties; the brand engine has no tools for these | Code review + test that the tool registry contains none | BR-1 onward | Not started |
| B-10 | Overlap detection proposes merge or differentiation for brand pairs above threshold; idea-to-brand proposals cite their source ideas | Integration test + audit | BR-4 | Not started |
| B-11 | Every brand shows its full lineage (ideas, missions, sources, decisions) | Integration test | BR-1 | Not started |
| B-12 | Graduation to an independent business keeps knowledge, assets, history and relationships (T-03) and creates separate budgets and registries | Integration test | BR-5 | Not started |

## AI execution backends (ADR 0016)
| ID | Criterion | Verification | Milestone | Status |
| --- | --- | --- | --- | --- |
| E-01 | The CLI runs with no tools, no settings, no MCP servers, no slash commands, no session persistence, in an empty working directory; the prompt goes via stdin | Contract test against simulated CLI; real CLI 2.1.340 reported only the `StructuredOutput` tool | M1 | Passing (`test_command_disables_tools_settings_and_persistence`) |
| E-02 | API keys, bearer tokens, base URLs and cloud-provider switches never reach the CLI process | Contract tests | M1 | Passing (`test_forbidden_env_*`, `test_child_process_does_not_receive_api_key`) |
| E-03 | A run whose CLI reports any credential other than subscription sign-in is stopped and the backend suspended until a person resumes it | Contract test | M1 | Passing (`test_api_key_source_stops_run_and_closes_gate`) |
| E-04 | Paid overage stops the run immediately and suspends the backend until a person resumes it | Contract test | M1 | Passing (simulated); real event confirmed `isUsingOverage: false` with overage disabled; an actual overage event not observed |
| E-05 | A rejected usage limit suspends the queue until the reported reset; unknown reset uses capped exponential backoff; work is retryable | Contract and unit tests | M1 | Passing (simulated) |
| E-06 | Configured headroom (default 60% five-hour, 50% weekly) suspends voluntarily and resumes at reset, reading per-window utilization from `unifiedWindows` | Contract and unit tests (window shape from the real run) | M1 | Passing (simulated) |
| E-07 | Timeout and cancellation stop the whole process tree (interrupt, terminate, kill) | Contract tests incl. a process ignoring interrupt | M1 | Passing on Linux; normal runs verified on Windows, Windows timeout/cancel path not yet exercised |
| E-08 | Concurrent runs never exceed the configured limit | Contract test | M1 | Passing |
| E-09 | Errors are classified (sign-in, usage limit, invalid output, crash, unparsable lines) and each run writes a persistent log without the prompt text or any credential | Contract tests incl. recorded real CLI output | M1 | Passing |
| E-10 | Real subscription smoke test: structured and plain calls succeed with `apiKeySource: none`, and usage-window events are reported | `scripts/claude_cli_smoke.py` on Stephan's machine | M1 | Passing 2026-12-09: Windows 11, CLI 2.1.280, Claude Max; structured (sonnet) and plain (haiku) calls succeeded, `apiKeySource: none`, five-hour and weekly windows reported, overage disabled on the account |
| E-11 | Gate state is shared by all workers and survives restarts (Postgres) | Integration test (`test_routing_and_gate.py`) | M1 | Passing |
| E-12 | No workflow is ever routed to a paid backend without Stephan's authorization; with no allowed backend, work waits | Integration test of routing | M1 | Passing |
| E-13 | Spending is reported by category (subscription fixed, subscription usage, metered API, image, infrastructure, development) | Integration test + status page | M3 | Partial: Budgets page lists the categories and 30-day settled spend per category; subscription usage is shown as call counts and gate state, not money |

## Creative expansion (ADR 0018)
| ID | Criterion | Verification | Status |
| --- | --- | --- | --- |
| C-01 | Every idea gets a structure label; the report shows structural repeats, genuinely distinct ideas and effective structures | Integration test + live labelling | Passing: tests; live on Stephan's PC, 576 of 576 labelled (500 genuinely distinct, 75 repeats, top structure 5%) |
| C-02 | Strategy runs lower the structural repeat rate against the baseline | Live 120-idea strategy run compared with the baseline report | In progress (run under way) |
| C-03 | Artwork is stored without an idea or product, with master, thumbnail, palette, tags, prompt, provider and IP basis | Integration test + live run | Passing (simulated); live art run pending |
| C-04 | No workflow can mark artwork cleared; fan art starts exploration_only; clearing needs a person, basis and time | Database trigger and check tests | Passing |
| C-05 | Production files are made from an unchanged master; colour-limited products stay within their colour count; engraving files are 1-bit; mockups are recorded separately | Unit and integration tests | Passing |
| C-06 | Each creative mode can be switched off or capped on its own; art-only runs art and blocks ideas | Integration test | Passing |
| C-07 | A universe keeps its cast; art showing a character sends that character's reference sheet and links the character | Integration test + live run | Passing (simulated); live consistency not yet judged |
| C-08 | A brand run produces a concept, 3 logos, 3 product designs and a collection, with market statements labelled | Integration test + live demo | Passing (simulated); live demo pending |
| C-09 | Ideas move raw → qualified → developed → human review automatically, by lane share, minimum score and weekly review capacity; no step authorizes production | Integration tests | Passing (simulated); live run pending |
| C-10 | `versions` makes black and white, one-colour, dark-tee, inverted and duotone children of an unchanged master; idempotent; children inherit IP basis and status | Unit and integration tests + live run | Passing (simulated); live run pending |
| C-11 | AI redraw sends the master to the image backend as an input image, one attempt, through the usage gate | Integration test | Passing (simulated) |
| C-12 | Topic discovery stores categorized topics, refuses repeats and ownerless fan art; topic-driven art rotates by resonance, recency and use, original route by default | Integration test + live run | Passing (simulated); live run pending |
| P-01..P-13 | Creative Projects and generation controls: projects from selected artwork, references with roles, ideas from projects, one/several/no areas, presets, auto categorization, lineage, shared assets without copies, apparel collections, restart recovery, limits and emergency stop | tests/integration/test_creative_projects.py, test_api_projects.py, e2e/4-projects-generation.spec.ts | Passing (simulated); live run pending |
| E-01..E-10 | Exclusions: open exploration respects exclusions, includes and excludes together, parents cover discovered descendants, global beats project and preset, strict violations quarantined, existing work kept, persistence, presets keep exclusions, conflicts shown, factory cannot lift a person's global exclusion | same tests | Passing (simulated); live run pending |
| B-01 | "PR or Die Trying" develops into a brand: persistent concept using the source artwork, mission, vision, goals, identity, related art, clothing and headwear collection, product ideas, workspace for more, source unchanged | tests/integration/test_creative_projects.py::test_brand_development_from_pr_or_die_trying | Passing (simulated); live run pending |
| N-01..N-14 | Notifications: artwork, idea, brand and project counters; live notifications without refresh; click opens the content; opening clears unread; bulk mark read; Stephan and Dani separate; state survives restart; large batches grouped; retries make no duplicates; mutes respected; errors and subscription limits stand out | tests/integration/test_notifications.py, e2e/5-notifications.spec.ts | Passing (simulated); live use pending |
| VS-01..VS-10 | Visual Style Studio: every requested style in the library with a beginner description; several styles blend into one plan by influence and a lead style; conflicts shown with compatible fixes; locks survive Surprise me; presets keep revisions; favourites per person; custom styles from words; styles from an uploaded image; styles reach concepts, review, image prompt and critique; restyle a whole version or a selected area with the original kept | tests/unit/test_visual_styles.py, tests/integration/test_visual_styles.py, e2e/14-visual-styles.spec.ts | Passing (simulated); sample images and real restyles pending on the PC |
| AG-01..AG-08 | Streetwear / tactical apparel graphics: standalone graphics in the aesthetic without a shirt; mockups made separately; variants in the same visual language (alternate composition, typography, typography-led, illustration-led, distressed, clean); one master reused for shirts, hoodies and hats; transparent master and black / white ink versions; layout and lettering styles with the lockup rule; Tactical Faith Streetwear starter; apparel traits for reference images | tests/unit/test_apparel_graphics.py, tests/integration/test_apparel_graphics.py | Passing (simulated); PC batch pending |

## Later phases
Phase 2 to 6 criteria from the approved architecture review are copied here, with IDs, when each phase is planned in detail after the M2 slice report.
