# Status matrix

Every major capability, what state it is really in, the evidence, and what is left. Written for the stabilization audit (2026-12-10 directive); kept current with each change.

Last updated: 2026-12-12 (ADR 0032 row added on branch `claude/project-thread-0h8nkc`).

**States.** *Live-tested*: implemented and exercised on the factory PC with real AI providers. *Auto-tested*: implemented and covered by automated tests (simulated providers), not yet exercised live. *Unverified*: implemented, no meaningful test. *Partial*: some of the requirement is built. *Not built*. *Blocked*: needs something outside the code (a key, a decision, an authorization).

Automated evidence: 401+ backend tests (pytest, simulated providers), 31 browser tests (Playwright), ruff, mypy strict, TypeScript, API schema drift check, secret scan, all in CI. Simulated-provider tests prove the plumbing, not the quality of real AI output.

## P0

| Capability | State | Evidence | Limits and what is left |
| --- | --- | --- | --- |
| Exclusions enforced on the run engine (Generation Control Center, presets, projects, `run-due`, project expansion, Brand Incubator develop, equipment-driven runs) | Live-tested (one run) + auto-tested | `test_creative_projects.py`, `test_api_projects.py`; live run 729963e2 (PR or Die Trying, nothing held) | Checks are keyword + model judgments; the live run had no exclusion hit to prove a hold live |
| Exclusions enforced on direct commands (`generate`, `make-art`, `create-universe`, `incubate-brand`) and app jobs that call them | Auto-tested | `test_exclusion_guard.py` (legacy `generate` keyword hold, semantic hold, no run without exclusions, late hold) | Live check on the PC still to do: add a global exclusion, run `generate` from Command Center, confirm the hold on /exclusions |
| Commands from an existing item (`adapt`, `versions`, `edit-asset`, `visualize`, `develop`) refuse held or newly excluded sources | Auto-tested | `test_exclusion_guard.py` (adapt and versions refuse held art and art matching a later exclusion) | `discover-topics` stores topic names unscreened (art from them is screened) |
| Policy for exclusions changed mid-run (tighten only) | Auto-tested | `test_exclusion_guard.py::test_mid_run_exclusion_applies_and_survives_deletion` | ADR 0023 §3. Shown in the run's recorded rules; no UI badge yet |
| Autonomous orchestration: persistent scheduling, operating hours, modes, subscription-aware allocation, recovery, queues, overlap prevention, idle explanations | Partial | Schedules and presets are stored; `run-due` and `expand-projects` exist (`test_creative_projects.py`); usage gate and headroom (E-05, E-06); factory modes | Nothing calls `run-due` on a timer yet. Scheduled dispatch, run recovery and liveness are being fixed in the parallel thread (PR 16). Operating hours, allocation across modes, queue view and idle explanations are not built. **Unattended subscription-backed execution stays off** until Stephan authorizes it (A-15, ADR 0016) |
| Semantic similarity (ideas) | Auto-tested; live on the PC | `test_semantic.py` (incl. "Both" keeps marking word-for-word copies; Settings choice via API), benchmark calibration: ranking accuracy bge 0.85 vs hashing 0.69 | bge active on the PC since 2026-12-11 (731/731 ideas). Word overlap, meaning or both can be chosen in Settings. The semantic model never marks duplicates itself (benchmark precision < 90%); benchmark pairs were written by Claude, not labelled by Stephan or Dani |
| Artwork visual similarity and duplicate candidates | Auto-tested; run on real art | `test_semantic.py`, `test_visual_flatten.py` | PC 2026-12-11: 95 artworks, 47 pairs >= 0.95, all versions of the same design (transparent art flattened onto grey). Threshold still provisional; nothing is marked |
| Sign-in before remote access | Auto-tested | `test_api_auth.py` (remote refused until a passphrase is set, lockout survives restart, reset), `test_api_security_probe.py` (every API route 401 without a session; header/origin forgery) | Phone access is off on the PC. Sign-in itself (PR 8) has not been turned on live. No two-factor (TOTP recommended before phone access returns). HawkScan blocked: no StackHawk key |
| Authorization boundaries (operator identity, private artwork, settings, production authorization, per-person notification read state) | Auto-tested | `test_api_auth.py`, `test_api_equipment.py` (authorize only compatible_verified, re-checked), `test_notifications.py` (per-person state), RLS tests (`test_tenancy.py`) | Two operators with equal rights; there are no roles beyond operator. Not reviewed by an outside tester |

## P1

| Capability | State | Evidence | Limits and what is left |
| --- | --- | --- | --- |
| Equipment restrictions across scopes (overlap bug) | Auto-tested | `test_equipment.py::test_overlapping_restrictions_*` (failed before the fix) | Other follow-ups from PR 13 still open: owned-only filter narrowing, acquisition counts skipping quarantined ideas, conditional material confirmation per plan |
| Stale production eligibility after ownership, safety or material changes | Partial, auto-tested | `test_api_equipment.py` (plans re-checked, `stale` flag) ; authorization re-checks at authorize time (DB trigger) | Plans have no screen yet; stale is reported by the API only |
| Manufacturer spec research, unit normalization, working-area and object-size validation, accessories, required vs optional, doc references, confidence | Partial | Specs carry evidence and confidence; `research-equipment` uses permitted web research; working area recorded per model | No unit normalization layer, no object-size check against working area in plans, accessories not modelled as required/optional. xTool O1 bundle is Planned, not owned |
| Creative Projects end-to-end with "PR or Die Trying" | Partial, live-tested once | Live run 729963e2: brand concept, 6 brand images, 2 artworks, 3 collection pieces, 4 product ideas, lineage linked (PR 12) | Not yet re-run with brand mission/vision, coordinated clothing and hats, equipment constraints and continue-from-workspace in one pass; brand name screening was MEDIUM risk, Stephan still to decide |
| Generation Control Center combinations | Auto-tested (selected cases) | `test_api_projects.py`, `test_creative_projects.py` | No systematic combination sweep; which parameters the image model honours vs which are prompt-only is not labelled in the UI |
| Notifications (counters, per-person unread, restarts, grouping, mute, retries, operational alerts) | Auto-tested; live on PC, not verified | `test_notifications.py`, `e2e/5-notifications.spec.ts` | Live checklist on the PC not done (two people, restart, mute, a retry) |
| Artwork exports for manufacturing | Partial, auto-tested | `test_adaptation.py`: master untouched, exact print size, effective dpi, colour limits, one-colour engraving, readiness verdict | Raster PNG only: no vectorizing, colour separations, embroidery digitizing or stitch files. Each file is labelled reference only / needs checks / print candidate and "not verified on a machine" |
| Backup and restore | Auto-tested; container drill passed | `test_backup.py`; drill: 90 tables, 475 rows, 192 foreign keys, 4 files, restore 0.65 s, all matched | Drill on the PC database still to run; off-machine storage (A-08) not set up; restore onto a different server needs the roles first |

## P2

| Capability | State | Evidence | Limits and what is left |
| --- | --- | --- | --- |
| Artistic intelligence: knowledge base, artistic pipeline v2, image critique without scores, preserve-aware region fixes (ADR 0032) | Auto-tested | `test_artistic_pipeline.py` (v2 end to end with a region fix, composite keeps outside pixels, vision check gates Claude, v1-vs-v2 benchmark with one judge), `test_api_art_knowledge.py` (library, provenance, edits survive reseeding, Why it works, pipeline settings) | Not yet run on real artwork. The 12-category benchmark on the PC (blind votes by Stephan and Dani) decides whether v2 stays the default. Claude image input is from the docs only until `vision-check` passes on the PC. Seed knowledge is not checked by a person |
| Commercial intelligence with sourced vs estimated vs speculative separation | Partial | Brand evaluation labels verified vs speculative (ADR 0014); equipment business ideas (PR 15, open) | No permitted external market data source connected; no sourced pricing research pipeline |
| Coverage of orchestration, equipment, exclusions, auth, notifications, provider failures, recovery, concurrency, DB integrity | Partial | Line coverage about 66% (was 63% at ae78cbd) | Windows cancellation path (E-07) still untested on Windows; provider-failure and concurrency tests exist for the ledger but not for creative runs |
